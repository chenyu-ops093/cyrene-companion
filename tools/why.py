"""看某一轮到底发生了什么：输入 → 原话 → 8 道改写 → 终稿。

为什么要有它
    一次"她今天说话怪怪的"，其实有三个完全不同的原因：
      ① 她被改坏了（原话好，终稿怪）→ 改阈值，别动语气卡
      ② 她没看到该看的东西（检索没中 / 块是空的）→ 查注入
      ③ 真是她的问题（输入齐全，原话就错）→ 这才该改 style.md
    分不清这三件事时，人总会往 ③ 上归因，然后越改越糟。这个工具就是拿来分的。

用法
    python tools/why.py --last                 # 最近一轮
    python tools/why.py --turn 20261105-234012-a1b2c3
    python tools/why.py --session d45e3f334e80 --n 3
    python tools/why.py --last --full          # 连原话/终稿全文一起打
    python tools/why.py --list                 # 最近落盘了哪几轮

看什么
    · 检索那几行是 0 → 问题在注入，不在文风
    · output_pipeline 里某一道 hit=true 且前后字数差很大 → 问题在管道
    · 只有 trace 没有 dump（"这一轮没落盘"）→ 抽样没命中，XILIAN_TURN_DUMP=2 再跑一次

纯标准库，不联网、不调模型、不改任何文件。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
while _ROOT != _ROOT.parent and not (_ROOT / "config.py").exists():
    _ROOT = _ROOT.parent

_TRACE = Path(os.getenv("XILIAN_TRACE") or (_ROOT / "trace.jsonl"))
_TURNS = Path(os.getenv("XILIAN_TURNS") or (_ROOT / "logs" / "turns"))


def _read_events(limit: int = 4000) -> list[dict]:
    if not _TRACE.is_file():
        return []
    try:
        size = _TRACE.stat().st_size
        with open(_TRACE, "rb") as f:
            if size > 4 * 1024 * 1024:
                f.seek(size - 4 * 1024 * 1024)
                f.readline()
            raw = f.read().decode("utf-8", "replace")
    except Exception:
        return []
    out = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out[-limit:]


def _turns(events: list[dict]) -> list[str]:
    seen: list[str] = []
    for e in events:
        tid = e.get("turn_id")
        if tid and tid not in seen:
            seen.append(tid)
    return seen


def _of_turn(events: list[dict], turn_id: str) -> list[dict]:
    return [e for e in events if e.get("turn_id") == turn_id]


def _dump(turn_id: str) -> dict | None:
    path = _TURNS / f"{turn_id}.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _preview(text: str, n: int = 120) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[:n] + "…"


def _show(turn_id: str, events: list[dict], full: bool) -> None:
    rows = _of_turn(events, turn_id)
    print("=" * 72)
    print(f"轮次 {turn_id}")
    print("=" * 72)

    start = next((e for e in rows if e.get("event") == "turn_start"), {})
    if start:
        print(f"  时间    {start.get('timestamp')}")
        print(f"  模型    {start.get('model')}   历史 {start.get('history_len')} 条")
        print(f"  她听到的「{_preview(start.get('task'), 100)}」")

    ret = next((e for e in rows if e.get("event") == "retrieval"), {})
    if ret:
        keys = (
            "memory_hits", "lore_hits", "recollection_hits", "opinion_hits",
            "lines_hits", "principle_hits", "reading_hits", "book_hits",
        )
        hits = {k: ret.get(k) for k in keys if ret.get(k) is not None}
        print("\n  ── 检索（她这轮想起了多少）──")
        if hits:
            print("    " + "  ".join(f"{k.replace('_hits', '')}={v}" for k, v in hits.items()))
        if ret.get("heavy"):
            print(f"    heavy={ret['heavy']}")
        if not any(v for k, v in hits.items() if k != "heavy"):
            print("    ⚠ 全是 0 —— 问题在注入/检索，不在文风")

    mode = next((e for e in rows if e.get("event") == "output_mode"), {})
    if mode:
        print(f"\n  ── 走了哪条路 ──\n    {mode.get('mode')}")

    tools = sorted({str(t) for e in rows if e.get("event") == "tool" for t in [e.get("tool")] if t})
    if tools:
        print(f"\n  ── 用过的工具 ──\n    {', '.join(tools)}")

    pipe = next((e for e in rows if e.get("event") == "output_pipeline"), {})
    print("\n  ── 出口 8 道改写（模型之后）──")
    if not pipe:
        print("    （这一轮没走缓冲路径：没有改写，终稿≈原话）")
    else:
        print(f"    原话 {pipe.get('original_chars')} 字 → 终稿 {pipe.get('final_chars')} 字"
              f"    动过手的：{', '.join(pipe.get('hits') or []) or '无'}")
        for s in pipe.get("stages") or []:
            if s.get("skip"):
                mark, extra = "·", "跳过"
            elif s.get("hit"):
                mark, extra = "✓", f"{s.get('before')}→{s.get('after')} 字"
            else:
                mark, extra = "·", "无变化"
            print(f"    {mark} {s.get('s', '?'):<14} {extra:<14} {s.get('why') or ''}")

    bad = [e for e in rows if e.get("event") in ("parse_failed", "parse_failed_final", "turn_error", "polish_failed")]
    if bad:
        print("\n  ── 出错事件 ──")
        for e in bad[:6]:
            print(f"    ! {e.get('event')}  {_preview(e.get('error') or '', 80)}")

    d = _dump(turn_id)
    print("\n  ── 三段对照（落盘）──")
    if not d:
        print("    这一轮没落盘（1% 抽样没命中）。想固定看这一轮：")
        print("      set XILIAN_TURN_DUMP=2   然后重跑同一句")
        return
    pd = d.get("prompt_digest") or {}
    print(f"    输入    {pd.get('chars')} 字，{len(pd.get('blocks') or [])} 个块；空的块："
          f"{', '.join(pd.get('empty') or []) or '无'}")
    if pd.get("blocks"):
        print("            " + "  ".join(f"<{b['name']}>={b['chars']}" for b in pd["blocks"][:12]))
    print(f"    原话    {d.get('draft_chars')} 字")
    if d.get("polished_chars"):
        print(f"    润色稿  {d.get('polished_chars')} 字")
    print(f"    终稿    {d.get('final_chars')} 字")
    if full:
        print("\n  ── 原话全文 ──\n    " + str(d.get("draft") or "").replace("\n", "\n    "))
        print("\n  ── 终稿全文 ──\n    " + str(d.get("final") or "").replace("\n", "\n    "))
    else:
        print("\n    原话开头：" + _preview(d.get("draft"), 90))
        print("    终稿开头：" + _preview(d.get("final"), 90))
    if (d.get("draft") or "") != (d.get("final") or "") and not full:
        print("    （原话 ≠ 终稿：加 --full 看全文）")


def main(argv: list[str]) -> int:
    full = "--full" in argv
    args = [a for a in argv if not a.startswith("--")]
    want = argv[argv.index("--n") + 1] if "--n" in argv and argv.index("--n") + 1 < len(argv) else "1"

    if "--help" in argv or "-h" in argv:
        print(__doc__)
        return 0

    if "--list" in argv:
        if not _TURNS.is_dir():
            print("还没有任何落盘（logs/turns/ 不存在）")
            return 0
        files = sorted(_TURNS.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for p in files[:20]:
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            print(f"  {d.get('turn_id')}  {d.get('timestamp')}  强制={d.get('forced')}  "
                  f"{d.get('draft_chars')}→{d.get('final_chars')} 字")
        return 0

    events = _read_events()
    if not events:
        print(f"读不到 trace：{_TRACE}")
        return 1

    if "--turn" in argv and args:
        target = [args[0]]
        # --turn 后面那个 id 是参数，不是会话
        if len(args) > 1 and args[0] in _turns(events):
            target = [args[0]]
    elif "--session" in argv and args:
        sid = args[0]
        ids = [t for t in _turns(events) if any(
            e.get("session_id") == sid and e.get("turn_id") == t for e in events
        )]
        target = ids[-max(1, int(want or 1)):]
        if not target:
            print(f"这个会话没有轮次：{sid}")
            return 1
    else:
        target = _turns(events)[-max(1, int(want or 1)):]

    for tid in target:
        _show(tid, events, full)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
