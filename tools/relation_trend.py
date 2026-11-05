"""关系趋势：按时间看"你们俩"的对话有没有变亲。

指标（都按"每千字"或比例，避免条数影响）
    伙伴/千字、你/千字、亲密词/千字、问句%、♪%、平均字数、每天的条数

用法
    python relation_trend.py            # 打印 + 写 docs/我们的关系趋势.md
    python relation_trend.py --weeks    # 按周分桶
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

import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "docs" / "我们的关系趋势.md"

STICKER = re.compile(r"\[[a-zA-Z_]{2,20}\]")
SENTS = re.compile(r"[。！？…~～♪\n]+")

INTIMATE = ("喜欢", "抱", "亲", "想你", "想你", "陪我", "陪着你", "在你身边",
            "宝贝", "小涟", "牵手", "撒娇", "心动", "心疼", "舍不得", "想见你")
WARM = ("辛苦", "累", "休息", "早点睡", "晚安", "记得吃", "别硬撑", "慢慢来")


def clean(t: str) -> str:
    return STICKER.sub("", t or "").strip()


def load() -> list[dict]:
    import session_store

    store = session_store.store
    rows: list[dict] = []
    for s in store.list_sessions("local", limit=40):
        for m in store.get_messages(s["id"], limit=600):
            t = clean(m.get("content") or "")
            at = str(m.get("created_at") or "")
            if not t or len(at) < 10:
                continue
            rows.append({"date": at[:10], "time": at[11:16], "role": m.get("role"), "text": t})
    rows.sort(key=lambda r: r["date"] + r.get("time", ""))
    return rows


def per_k(texts: list[str], words: tuple[str, ...] | list[str]) -> float:
    joined = "\n".join(texts)
    n = sum(joined.count(w) for w in words)
    return round(1000 * n / max(1, len(joined)), 1)


def metrics(rows: list[dict]) -> dict:
    her = [r["text"] for r in rows if r["role"] == "assistant"]
    him = [r["text"] for r in rows if r["role"] == "user"]
    hj = "\n".join(her)
    tails = Counter()
    for t in her:
        for s in re.split(r"(?<=[。！？…～♪])", t):
            s = s.strip()
            if s:
                tails[s[-1] if s[-1] in "。！？…～♪" else "无"] += 1
    total_tail = max(1, sum(tails.values()))
    return {
        "天数": len({r["date"] for r in rows}),
        "条数": len(rows),
        "她": len(her),
        "你": len(him),
        "她平均字数": round(sum(len(x) for x in her) / max(1, len(her)), 1),
        "你平均字数": round(sum(len(x) for x in him) / max(1, len(him)), 1),
        "伙伴/千字": round(1000 * hj.count("伙伴") / max(1, len(hj)), 1),
        "亲密词/千字": per_k(her, INTIMATE),
        "关心词/千字": per_k(her, WARM),
        "问句%": round(100 * tails.get("？", 0) / total_tail, 1),
        "♪%": round(100 * tails.get("♪", 0) / total_tail, 1),
        "贴纸%": round(100 * sum(1 for x in her if STICKER.search(x)) / max(1, len(her)), 1),
        "你主动%": round(100 * len(him) / max(1, len(rows)), 1),
    }


def bucket(rows: list[dict], mode: str = "week") -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        d = datetime.strptime(r["date"], "%Y-%m-%d")
        if mode == "week":
            key = f"{d.isocalendar().year}-W{d.isocalendar().week:02d}"
        else:
            key = r["date"]
        out[key].append(r)
    return dict(sorted(out.items()))


def render(allm: dict, groups: dict[str, dict], mode: str) -> str:
    keys = list(groups)
    first, last = groups[keys[0]], groups[keys[-1]]

    def delta(k: str) -> str:
        a, b = first.get(k, 0), last.get(k, 0)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            d = b - a
            arrow = "↑" if d > 0 else ("↓" if d < 0 else "→")
            return f"{a} → {b} {arrow}{abs(round(d, 1))}"
        return f"{a} → {b}"

    lines = [
        "# 我们的关系趋势",
        "",
        f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}　·　"
        f"数据：{allm['天数']} 天 / {allm['条数']} 条消息（她 {allm['她']}，你 {allm['你']}）",
        "",
        "## 一、整体",
        "",
        "| 指标 | 值 |",
        "|---|---|",
    ]
    for k, v in allm.items():
        lines.append(f"| {k} | {v} |")

    lines += ["", f"## 二、按{'周' if mode == 'week' else '天'}看", "", "| 时间 | 条数 | 她平均字数 | 伙伴/千字 | 亲密词/千字 | 问句% | ♪% | 你主动% |"]
    lines.append("|---|---|---|---|---|---|---|---|")
    for k, m in groups.items():
        lines.append(
            f"| {k} | {m['条数']} | {m['她平均字数']} | {m['伙伴/千字']} | {m['亲密词/千字']} | {m['问句%']} | {m['♪%']} | {m['你主动%']} |"
        )

    lines += ["", "## 三、首尾对比", "", "| 指标 | 最早 | 最近 | 变化 |", "|---|---|---|---|"]
    for k in ("条数", "她平均字数", "伙伴/千字", "亲密词/千字", "关心词/千字", "问句%", "♪%", "贴纸%", "你主动%"):
        lines.append(f"| {k} | {first.get(k)} | {last.get(k)} | {delta(k)} |")

    lines += ["", "## 四、怎么看这张表", ""]
    tips = []
    if last.get("亲密词/千字", 0) > first.get("亲密词/千字", 0) * 1.2:
        tips.append("亲密词密度上升 → 她的话更“近”了")
    elif last.get("亲密词/千字", 0) < first.get("亲密词/千字", 0) * 0.8:
        tips.append("亲密词密度下降 → 最近的对话更偏事务/信息")
    if last.get("问句%", 0) > first.get("问句%", 0) + 2:
        tips.append("问句变多 → 她更常把话递回给你")
    if last.get("她平均字数", 0) > first.get("她平均字数", 0) + 3:
        tips.append("她说得更长了 → 更愿意展开")
    if last.get("你主动%", 0) > first.get("你主动%", 0) + 3:
        tips.append("你主动的比例变高 → 最近你更常先开口")
    if not tips:
        tips.append("首尾差别不大，关系是稳定的")
    lines += [f"- {t}" for t in tips]
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    mode = "week" if "--weeks" in sys.argv else "day"
    rows = load()
    if not rows:
        print("   没有数据")
        return 1
    groups = {k: metrics(v) for k, v in bucket(rows, mode).items()}
    allm = metrics(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(allm, groups, mode), encoding="utf-8")
    print(f"   数据：{allm['天数']} 天 / {allm['条数']} 条")
    print(f"   分桶：{len(groups)} 个（{'周' if mode == 'week' else '天'}）")
    keys = list(groups)
    f, l = groups[keys[0]], groups[keys[-1]]
    print(f"   亲密词/千字: {f['亲密词/千字']} → {l['亲密词/千字']}")
    print(f"   伙伴/千字:   {f['伙伴/千字']} → {l['伙伴/千字']}")
    print(f"   问句%:       {f['问句%']} → {l['问句%']}")
    print(f"   她平均字数:  {f['她平均字数']} → {l['她平均字数']}")
    print(f"   已写入 {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
