"""旧事的"动态"：提过一次、他答了，就该结掉。

伙伴的原话：
    "可以给旧事加一个状态。她提起旧事的时候，要根据我的回答，把旧事修改一下
     加上最新的动态，这样就不会一直担心啦。而且旧事不要提得太频繁，
     尤其是同一件，偶尔问一下就好。"

所以规则是两条：
    ① 同一件旧事，最多主动提 2 次；提满就 status='settled'，以后不主动提（他问起还能说）
    ② 他答了"好多了/不做了/没有了"这类，就把那条事实改成带最新动态的版本

和 fact_settle.py 的分工：
    fact_settle  负责"他这句话能不能结掉某条事实"（内容层）
    fact_touch   负责"她这轮提了哪条、提了几次"（频率层）
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

MAX_MENTIONS = 2          # 同一件旧事，最多主动提 2 次
RESOLVED_WORDS = (
    "好多了", "好些了", "安稳了", "不做了", "没有了", "没了", "没事了",
    "好了", "改善", "不太做了", "很少了",
)


def _tokens(text: str) -> set[str]:
    """粗略取词：2 字片段 + 关键词。够用来判断"她这句在说哪条旧事"。"""
    s = "".join(str(text or "").split())
    return {s[i : i + 2] for i in range(len(s) - 1)}


def _conn():
    import sqlite3

    import config

    return sqlite3.connect(str(config.SESSION_DB), timeout=10)


def touch(owner: str, her_text: str) -> list[str]:
    """她这轮提到的旧事 +1；提满 2 次就结掉。返回被结掉的事实名。"""
    hers = _tokens(her_text)
    if not hers:
        return []
    settled = []
    try:
        con = _conn()
        rows = con.execute(
            "SELECT key, value, COALESCE(status,'open'), COALESCE(mentions,0) FROM facts WHERE owner=?",
            (owner or "local",),
        ).fetchall()
        for key, value, status, mentions in rows:
            if status != "open":
                continue
            name = str(key).split("::")[-1]
            fact_tokens = _tokens(name + str(value))
            overlap = len(hers & fact_tokens)
            if overlap < 3:          # 至少 3 个二字片段重合，才算"她提了这件"
                continue
            n = int(mentions or 0) + 1
            if n >= MAX_MENTIONS:
                con.execute(
                    "UPDATE facts SET mentions=?, status='settled', last_mentioned=? WHERE key=?",
                    (n, date.today().isoformat(), key),
                )
                settled.append(name)
            else:
                con.execute(
                    "UPDATE facts SET mentions=?, last_mentioned=? WHERE key=?",
                    (n, date.today().isoformat(), key),
                )
        con.commit()
        con.close()
    except Exception:
        return []
    return settled


def settle_by_answer(owner: str, his_text: str) -> list[str]:
    """他这句里有"好了/不做了" → 给相关事实补上最新动态。"""
    t = str(his_text or "")
    if not any(w in t for w in RESOLVED_WORDS):
        return []
    updated = []
    try:
        con = _conn()
        rows = con.execute(
            "SELECT key, value FROM facts WHERE owner=? AND COALESCE(status,'open')='open'",
            (owner or "local",),
        ).fetchall()
        today = date.today().isoformat()
        for key, value in rows:
            val = str(value or "")
            if "→" in val and today in val:
                continue
            new_val = f"{val}（{today} 他说「{t[:24]}」）"[:200]
            con.execute(
                "UPDATE facts SET value=?, status='settled', last_mentioned=? WHERE key=?",
                (new_val, today, key),
            )
            updated.append(str(key).split("::")[-1])
        con.commit()
        con.close()
    except Exception:
        return []
    return updated
