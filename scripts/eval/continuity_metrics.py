"""连续性指标（离线，不调模型）：重复率 / 主动提起率 / 长度分布。

用法
    python continuity_metrics.py            # 打印 + 写 docs/连续性指标.md
    python continuity_metrics.py --days 7   # 只看最近 7 天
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
import statistics
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

OUT = Path(__file__).resolve().parents[2] / "docs" / "连续性指标.md"
STICKER = re.compile(r"\[[a-zA-Z_]{2,20}\]")

# "她主动提起过去"的信号词
CALLBACK = ("上次", "之前", "那天", "你跟我说过", "你答应过", "我们说过", "还记得",
            "前几天", "昨天说", "上次说", "以前说", "说好")


def clean(t: str) -> str:
    return STICKER.sub("", t or "").strip()


def load(days: int | None = None) -> list[dict]:
    import session_store

    store = session_store.store
    rows: list[dict] = []
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d") if days else ""
    for s in store.list_sessions("local", limit=60):
        sid = str(s.get("id") or "")
        for m in store.get_messages(sid, limit=600):
            at = str(m.get("created_at") or "")
            if since and at[:10] < since:
                continue
            text = clean(m.get("content") or "")
            if not text:
                continue
            rows.append({"sid": sid, "role": m.get("role"), "text": text, "at": at})
    rows.sort(key=lambda r: r["at"])
    return rows


def ngrams(text: str, n: int = 4) -> set[str]:
    s = re.sub(r"[^\u4e00-\u9fff]", "", text)
    return {s[i : i + n] for i in range(max(0, len(s) - n + 1))}


def overlap(a: str, b: str, n: int = 4) -> float:
    ga, gb = ngrams(a, n), ngrams(b, n)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


def repeat_pairs(her: list[str], top: int = 10) -> list[tuple[float, str, str]]:
    """她自己的话两两比（同一会话内相邻的不算，隔了才叫重复）。"""
    out: list[tuple[float, str, str]] = []
    n = len(her)
    step = max(1, n // 300)  # 太多就抽样
    idx = list(range(0, n, step))
    for i in range(len(idx)):
        for j in range(i + 1, len(idx)):
            a, b = her[idx[i]], her[idx[j]]
            if abs(len(a) - len(b)) > 40:
                continue
            s = overlap(a, b)
            if s >= 0.35:
                out.append((s, a, b))
    out.sort(key=lambda x: -x[0])
    return out[:top]


def callback_rate(rows: list[dict], window: int = 10) -> dict:
    her = [r for r in rows if r["role"] == "assistant"]
    hits = [r for r in her if any(w in r["text"] for w in CALLBACK)]
    per_window = []
    for i in range(0, len(her), window):
        chunk = her[i : i + window]
        if not chunk:
            continue
        h = sum(1 for r in chunk if any(w in r["text"] for w in CALLBACK))
        per_window.append((i // window + 1, len(chunk), h))
    return {
        "她的话": len(her),
        "含回指": len(hits),
        "整体%": round(100 * len(hits) / max(1, len(her)), 1),
        "每10轮": per_window,
        "例子": [r["text"][:46] for r in hits[-5:]],
    }


def length_stats(rows: list[dict]) -> dict:
    her = [len(r["text"]) for r in rows if r["role"] == "assistant"]
    if not her:
        return {}
    her.sort()
    p = lambda q: her[min(len(her) - 1, int(q * len(her)))]  # noqa: E731
    return {
        "条数": len(her),
        "中位(p50)": p(0.5),
        "p90": p(0.9),
        "均值": round(statistics.mean(her), 1),
        "超50字%": round(100 * sum(1 for x in her if x > 50) / len(her), 1),
        "超80字%": round(100 * sum(1 for x in her if x > 80) / len(her), 1),
        "超120字%": round(100 * sum(1 for x in her if x > 120) / len(her), 1),
    }


def main() -> int:
    days = None
    if "--days" in sys.argv:
        try:
            days = int(sys.argv[sys.argv.index("--days") + 1])
        except Exception:
            days = None
    rows = load(days)
    if not rows:
        print("   没有数据")
        return 1
    her_texts = [r["text"] for r in rows if r["role"] == "assistant"]

    pairs = repeat_pairs(her_texts)
    cb = callback_rate(rows)
    ln = length_stats(rows)

    print(f"   数据：{len(rows)} 条（她 {len(her_texts)} 条）")
    print(f"\n   ① 重复率：最高 {pairs[0][0]:.2f}" if pairs else "\n   ① 重复率：没有 ≥0.35 的重复对")
    for s, a, b in pairs[:3]:
        print(f"      {s:.2f} | {a[:26]} ‖ {b[:26]}")
    print(f"\n   ② 主动提起：{cb['含回指']}/{cb['她的话']} = {cb['整体%']}%")
    for win, n, h in cb["每10轮"][-3:]:
        print(f"      第 {win} 段（{n} 条）：{h} 条含回指")
    print(f"\n   ③ 长度：p50={ln['中位(p50)']} p90={ln['p90']} 均值={ln['均值']}")
    print(f"      超 50 字 {ln['超50字%']}% · 超 80 字 {ln['超80字%']}% · 超 120 字 {ln['超120字%']}%")

    md = [
        "# 连续性指标（离线，不调模型）",
        "",
        f"> {datetime.now().strftime('%Y-%m-%d %H:%M')} · {len(rows)} 条消息（她 {len(her_texts)} 条）",
        "",
        "## ① 重复率（她自己两两比，4-gram Jaccard）",
        "",
        "| 相似度 | 句子 A | 句子 B |",
        "|---|---|---|",
    ]
    for s, a, b in pairs:
        md.append(f"| {s:.2f} | {a[:34]} | {b[:34]} |")
    if not pairs:
        md.append("| — | 没有 ≥0.35 的重复 | — |")

    md += ["", "## ② 主动提起率（含「上次/之前/那天/你跟我说过/还记得…」）", ""]
    md.append(f"- 整体：**{cb['含回指']} / {cb['她的话']} = {cb['整体%']}%**")
    md += ["", "| 第几段（每 10 条） | 条数 | 含回指 |", "|---|---|---|"]
    for win, n, h in cb["每10轮"]:
        md.append(f"| {win} | {n} | {h} |")
    if cb["例子"]:
        md += ["", "最近的例子："]
        md += [f"- {x}" for x in cb["例子"]]

    md += ["", "## ③ 长度分布", "", "| 指标 | 值 |", "|---|---|"]
    for k, v in ln.items():
        md.append(f"| {k} | {v} |")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\n   已写入 {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
