"""「被那句话绊住」的余温账本。

她只记一类事：**他有没有把人家当成一个具体的人**。
被踩到之后，那口气会留两轮；两轮过去自己散，不需要她"消气"。

设计取舍
    · 只存他那句原话 + 轮数，不存任何分类（分类是她自己的事，代码不做判断）
    · 余温按**轮数**衰减（每说一句话 tick 一次），不按"被提几次" ——
      否则话题没提起时，它会一直挂着
    · 他道歉 / 收回那句话 → 立刻清掉（不记仇）
    · 只存一份，不做历史（他问"你还在气吗"，她答的是"现在"，不是账本）
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import json_store

BASE = Path(__file__).resolve().parent
STATE = BASE / "spine_state.json"
MAX_TURNS = 3          # 轮数上限
COOL_HOURS = 2.0       # 时间上限：隔两小时自己也淡了（人不会数轮）          # 被记的那一轮不算，之后还留两轮


def _default() -> dict:
    return {}


def set_sting(owner: str = "local", quote: str = "") -> dict:
    """记下"他说的那句原话"。"""
    q = (quote or "").strip()[:120]
    if not q:
        return {}
    rec = {
        "quote": q,
        "since": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "turns": 0,
    }
    json_store.update(STATE, lambda d: {**d, owner or "local": rec}, _default())
    return rec


def _stale(rec: dict | None) -> bool:
    """放太久了就自己散（按时间，不只按轮数）。"""
    if not rec:
        return False
    try:
        from datetime import datetime as _dt

        since = str(rec.get("since") or "")
        if not since:
            return False
        age = (_dt.now() - _dt.strptime(since, "%Y-%m-%d %H:%M:%S")).total_seconds() / 3600
        return age >= COOL_HOURS
    except Exception:
        return False


def peek(owner: str = "local") -> dict | None:
    """还有没有余温：有就返回 {quote, since, turns}。"""
    d = json_store.load(STATE, _default()) or {}
    rec = d.get(owner or "local")
    if not isinstance(rec, dict):
        return None
    if int(rec.get("turns") or 0) >= MAX_TURNS:
        return None
    # 时间也会让它淡：隔两小时，再深的余温也散了
    if _stale(rec):
        clear(owner)
        return None
    return rec if rec.get("quote") else None


def tick(owner: str = "local") -> None:
    """每说一句话调一次：把余温推老一轮，到点就散。"""
    def _bump(d: dict) -> dict:
        rec = d.get(owner or "local")
        if not isinstance(rec, dict):
            return d
        rec = dict(rec)
        rec["turns"] = int(rec.get("turns") or 0) + 1
        d = dict(d)
        if rec["turns"] >= MAX_TURNS:
            d.pop(owner or "local", None)
        else:
            d[owner or "local"] = rec
        return d

    try:
        json_store.update(STATE, _bump, _default())
    except Exception:
        pass


def clear(owner: str = "local") -> None:
    """他道歉 / 收回那句话 → 清掉。"""
    def _drop(d: dict) -> dict:
        d = dict(d)
        d.pop(owner or "local", None)
        return d

    try:
        json_store.update(STATE, _drop, _default())
    except Exception:
        pass


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    clear("t")
    print("初始:", peek("t"))
    set_sting("t", "你只是她的影子吧")
    print("记下:", peek("t"))
    tick("t")
    print("过一轮:", peek("t"))
    tick("t")
    print("过两轮:", peek("t"))
