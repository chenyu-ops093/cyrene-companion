"""看 trace：把最近几轮的执行轨迹按人能读的样子打出来。

用法
    python trace_view.py            # 最近 1 轮
    python trace_view.py 3          # 最近 3 轮
    python trace_view.py --last     # 只列最近的 turn_id
    python trace_view.py 20261027-172001-0ee8d5   # 指定某轮
"""

from __future__ import annotations

# ===== 目录调整补丁（2026-11 整理）：本文件原在项目根，现移入子目录 =====
# 作用：找到项目根（有 config.py 的那一层），保证 import 本地模块、以及所有
# "相对项目根"的路径照样能用。跟本文件在几层目录里无关——别再改成写死的 parents[N]。
import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
del _sys, _pathlib, _p
# ===== 补丁结束 =====

import json
import sys
from pathlib import Path

TRACE = Path(__file__).resolve().parents[1] / "trace.jsonl"

# 每个事件里最值得看的字段
FIELDS = (
    "task",
    "tool",
    "args",
    "ok",
    "elapsed_ms",
    "memory_hits",
    "lore_hits",
    "rules_in_play",
    "reading_hits",
    "book_hits",
    "self_think",
    "think",
    "why",
    "text",
    "kind",
    "saved",
    "status",
    "steps",
    "tools_called",
    "error",
    "level",
    "mode",
)


def load() -> list[dict]:
    if not TRACE.is_file():
        return []
    rows = []
    for line in TRACE.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    return rows


def turns(rows: list[dict]) -> list[str]:
    out = []
    for r in rows:
        tid = r.get("turn_id")
        if tid and (not out or out[-1] != tid):
            out.append(tid)
    return out


def show(rows: list[dict], tid: str) -> None:
    events = [r for r in rows if r.get("turn_id") == tid]
    if not events:
        print(f"   （没有 {tid} 的记录）")
        return
    task = next((e.get("task") for e in events if e.get("event") == "turn_start"), "")
    print(f"\n=== {tid}" + (f"  「{task}」" if task else ""))
    for e in events:
        name = str(e.get("event") or "?")
        parts = []
        for f in FIELDS:
            if f in e and e[f] not in (None, "", [], {}):
                v = e[f]
                s = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
                parts.append(f"{f}={s[:80]}")
        ts = str(e.get("timestamp") or "")[-8:]
        print(f"   {ts}  {name:18} {' · '.join(parts)[:150]}")


def main() -> int:
    rows = load()
    if not rows:
        print("   还没有 trace（说一句话就会有）")
        return 0
    ids = turns(rows)

    args = sys.argv[1:]
    if args and args[0] == "--last":
        for t in ids[-5:]:
            print("   ", t)
        return 0

    if args and args[0].startswith("20"):
        show(rows, args[0])
        return 0

    n = int(args[0]) if args and args[0].isdigit() else 1
    for tid in ids[-n:]:
        show(rows, tid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
