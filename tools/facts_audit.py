"""事实归属审计：fact 是不是「伙伴说的」？

背景
    facts 表里混进了她自己的设定（喜欢的颜色=粉色、翁帕罗斯编号…），
    而这块注入时写的是「关于伙伴的事实，不许否认」——她于是把"你喜欢粉色"当真。

判据（成本低、可解释）
    每条 fact 都有 source_turn；翻出那一轮的**用户原话**，
    如果 key / value 里的关键词在用户原话里一个都没出现 → 判定"不是伙伴说的"。

用法
    python facts_audit.py            # 只看，不改
    python facts_audit.py --apply    # 把可疑的搬走（备份到 facts_removed.json）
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
import re
import sqlite3
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

import config

BASE = Path(__file__).resolve().parents[1]
BACKUP = BASE / "facts_removed.json"

# 这些词一出现，基本就是"她自己"，不是伙伴
STOP = {"喜欢", "颜色", "伙伴", "人家", "自己", "记得", "什么", "一个", "可以"}

HER_MARKERS = ("人家", "昔涟", "她", "PhiLia", "翁法罗斯", "德谬歌", "无漏净子", "093")


def _tokens(text: str) -> set[str]:
    """粗切：中文按 2~4 字滑窗 + 英文/数字词。"""
    t = str(text or "")
    out: set[str] = set()
    for w in re.findall(r"[A-Za-z0-9_]+", t):
        if len(w) >= 2:
            out.add(w.lower())
    zh = re.sub(r"[^\u4e00-\u9fff]", "", t)
    for n in (2, 3, 4):
        for i in range(0, max(0, len(zh) - n + 1)):
            out.add(zh[i : i + n])
    return out


def _user_text_for_turn(con: sqlite3.Connection, turn_id: str) -> str:
    if not turn_id:
        return ""
    cur = con.cursor()
    cur.execute(
        "SELECT content FROM messages WHERE turn_id=? AND role='user' ORDER BY id LIMIT 1",
        (turn_id,),
    )
    row = cur.fetchone()
    return str(row[0]) if row else ""


def audit() -> list[dict]:
    con = sqlite3.connect(str(config.SESSION_DB))
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    cur.execute("SELECT key, value, source_turn, updated_at FROM facts WHERE owner='local'")
    rows = [dict(r) for r in cur.fetchall()]
    out = []
    for r in rows:
        key = str(r.get("key") or "").replace("local::", "")
        val = str(r.get("value") or "")
        turn = str(r.get("source_turn") or "")
        user = _user_text_for_turn(con, turn)
        # 只看「值」能不能在伙伴原话里找到 —— 键里常有「喜欢/颜色」这种泛词，会误判
        val_tokens = {w for w in _tokens(val) if len(w) >= 2 and w not in STOP}
        user_tokens = _tokens(user)
        overlap = val_tokens & user_tokens
        verdict = "ok"
        why = "值能在伙伴原话里找到"
        if not turn:
            verdict, why = "suspect", "没有来源轮次"
        elif not user:
            verdict, why = "suspect", "找不到那一轮的用户原话"
        elif not overlap:
            verdict, why = "suspect", "值在伙伴原话里找不到（多半是她自己的话）"
        elif any(m in key or m in val for m in HER_MARKERS) and len(overlap) <= 2:
            verdict, why = "suspect", "疑似她自己的设定"
        out.append(
            {
                "key": key,
                "value": val,
                "turn": turn,
                "source": user[:60],
                "verdict": verdict,
                "why": why,
                "overlap": "、".join(sorted(overlap)[:4]),
            }
        )
    con.close()
    return out


def apply(rows: list[dict]) -> int:
    bad = [r for r in rows if r["verdict"] == "suspect"]
    if not bad:
        print("   没有可疑项")
        return 0
    # 备份
    old = []
    if BACKUP.is_file():
        try:
            old = json.loads(BACKUP.read_text(encoding="utf-8")) or []
        except Exception:
            old = []
    BACKUP.write_text(
        json.dumps(old + bad, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    con = sqlite3.connect(str(config.SESSION_DB))
    cur = con.cursor()
    n = 0
    for r in bad:
        cur.execute("DELETE FROM facts WHERE owner='local' AND key=?", (f"local::{r['key']}",))
        if cur.rowcount == 0:
            cur.execute("DELETE FROM facts WHERE owner='local' AND key=?", (r["key"],))
        n += cur.rowcount
    con.commit()
    con.close()
    return n


def main() -> int:
    rows = audit()
    print(f"   共 {len(rows)} 条事实")
    print()
    for r in sorted(rows, key=lambda x: (x["verdict"] != "suspect", x["key"])):
        mark = "❌" if r["verdict"] == "suspect" else "✅"
        print(f"   {mark} {r['key']} = {r['value'][:34]}")
        print(f"        {r['why']} ｜ 关键词: {r['overlap'] or '(无)'}")
        if r["source"]:
            print(f"        那一轮他说: {r['source']}")
    print()
    if "--apply" in sys.argv:
        n = apply(rows)
        print(f"   已移除 {n} 条（备份 facts_removed.json）")
    else:
        bad = sum(1 for r in rows if r["verdict"] == "suspect")
        print(f"   可疑 {bad} 条；加 --apply 才会删除")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
