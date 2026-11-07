"""主动提起率（离线统计，零 API 调用）。

口径（跟 docs/连续性指标.md 对齐）
    她的一条回复里，出现「上次 / 之前 / 那天 / 你跟我说过 / 还记得 / 你提过」这类回指，
    就算一次"主动提起"。只统计她自己说的（assistant），不含你问"你还记得吗"。

用法
    python tools/continuity_stats.py            # 主会话
    python tools/continuity_stats.py --session 407331cab6ae
    python tools/continuity_stats.py --by-day   # 按天看趋势
    python tools/continuity_stats.py --sample   # 打出命中的原句
"""

from __future__ import annotations

import argparse
import re
import sqlite3
import sys

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")

import config  # noqa: E402

# 回指标记（她主动把旧事捞回来的说法）
MARKERS = re.compile(
    r"(上次|之前|上回|那天|那次|前几天|昨天|前些天|你跟我说过|你跟我说|你说过|你还记得|"
    r"你提过|记得你说|你上次|我们说过|我跟你说过)"
)

# 你问"你还记得吗"这类，不算她主动
ASKED = re.compile(r"(你还记得|你记得|你还记得吗|记不记得)")


def _rows(db: str, session: str | None) -> list[tuple]:
    con = sqlite3.connect(db)
    q = "SELECT session_id, role, content, created_at FROM messages"
    args: tuple = ()
    if session:
        q += " WHERE session_id = ?"
        args = (session,)
    q += " ORDER BY id"
    rows = con.execute(q, args).fetchall()
    con.close()
    return rows


def _sessions(db: str) -> list[tuple[str, int]]:
    con = sqlite3.connect(db)
    rows = con.execute(
        "SELECT session_id, COUNT(*) FROM messages GROUP BY session_id ORDER BY 2 DESC"
    ).fetchall()
    con.close()
    return rows


def stats(rows: list[tuple], sample: bool = False) -> dict:
    hers = [r for r in rows if r[1] == "assistant" and str(r[2] or "").strip()]
    hits = [r for r in hers if MARKERS.search(str(r[2]))]
    asked = [r for r in hits if ASKED.search(str(r[2]))]
    real = [r for r in hits if r not in asked]
    if sample:
        for r in real[:12]:
            print("   ▶", str(r[2])[:70].replace("\n", " "))
    n = len(hers)
    return {
        "her_messages": n,
        "hits": len(real),
        "rate": (len(real) / n * 100) if n else 0.0,
        "len": len(rows),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", default=None)
    ap.add_argument("--by-day", action="store_true")
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--db", default=str(config.SESSION_DB))
    args = ap.parse_args()

    if args.session is None and not args.by_day:
        # 默认挑消息最多的那个会话（通常是主会话）
        top = _sessions(args.db)
        if not top:
            print("库里没有消息")
            return 0
        args.session = top[0][0]
        print(f"   主会话: {args.session}（共 {top[0][1]} 条）")
        print("   其它会话:", ", ".join(f"{s}:{n}" for s, n in top[1:4]) or "无")

    if args.by_day:
        rows = _rows(args.db, args.session)
        days: dict[str, list[tuple]] = {}
        for r in rows:
            days.setdefault(str(r[3] or "")[:10], []).append(r)
        print(f"\n   {'日期':<12}{'她的句数':>8}{'回指':>6}{'比率':>8}")
        for d in sorted(days):
            s = stats(days[d])
            print(f"   {d:<12}{s['her_messages']:>8}{s['hits']:>6}{s['rate']:>7.1f}%")
        return 0

    rows = _rows(args.db, args.session)
    s = stats(rows, sample=args.sample)
    print()
    print(f"   总消息: {s['len']}  |  她说的: {s['her_messages']}")
    print(f"   主动回指: {s['hits']}  →  {s['rate']:.1f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
