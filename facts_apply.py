"""把"关于伙伴的事实"存进库：带冲突保护。

为什么单独一层
    模型每轮不一定都标 facts（实测大约一半），所以除了 she 自己标，
    还要有"过几轮回头扫一遍"的兜底（见 fact_sweep.py）。
    两条路都往这里写，冲突规则只在一处实现。

规则
    · 新事实 → 直接存
    · 同一条事实说法不一样 → **不覆盖**，记成待确认（下一轮她会问一句）
    · 他确认（同一说法再出现一次）→ 覆盖
    · 之前的待确认不是这件事 → 清掉
"""

from __future__ import annotations

from datetime import datetime

MAX_KEYS = 3


def _store():
    from session_store import store

    return store


def _existing(owner: str) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        for it in _store().list_facts(owner or "local") or []:
            k = str(it.get("key") or "")
            k = k.split("::", 1)[-1] if "::" in k else k
            out[k] = str(it.get("value") or "")
    except Exception:
        pass
    return out


def apply(owner: str, facts: dict, turn_id: str | None = None) -> dict:
    """返回 {"saved": {...}, "conflicts": {...}}。"""
    import fact_conflict

    owner = owner or "local"
    saved: dict[str, str] = {}
    conflicts: dict[str, tuple[str, str]] = {}
    if not isinstance(facts, dict):
        return {"saved": saved, "conflicts": conflicts}

    cur = _existing(owner)
    for i, (k, v) in enumerate(list(facts.items())[:MAX_KEYS]):
        key = str(k or "").strip()[:20]
        val = str(v or "").strip()[:80]
        if not key or not val:
            continue
        old = cur.get(key, "")
        if old and old != val:
            _pend = fact_conflict.get(owner) or {}
            # 已经问过他一次了，他还坚持这个说法 → 当成确认，直接改
            if (
                _pend.get("key") == key
                and _pend.get("new") == val
                and int(_pend.get("asked") or 0) >= 1
            ):
                fact_conflict.clear(owner)
            elif fact_conflict.is_confirmation(owner, key, val, turn_id or ""):
                fact_conflict.clear(owner)
            else:
                fact_conflict.set_pending(owner, key, old, val, turn_id or "")
                conflicts[key] = (old, val)
                continue
        elif val == (fact_conflict.get(owner) or {}).get("new"):
            # 他在重申新说法（且不是同一轮）→ 算确认
            fact_conflict.clear(owner)
        elif old and val == old:
            # 他说还是原来那个 → 清掉待确认，保留旧值
            fact_conflict.clear(owner)
        try:
            if _store().upsert_fact(owner, key, val, source_turn=turn_id):
                saved[key] = val
        except Exception:
            pass
    return {"saved": saved, "conflicts": conflicts}


def pending_hint(owner: str) -> str:
    import fact_conflict

    return fact_conflict.hint(owner or "local")


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    import sqlite3

    import config

    con = sqlite3.connect(str(config.SESSION_DB))
    con.execute("DELETE FROM facts WHERE owner='fa'")
    con.commit()
    con.close()
    import fact_conflict

    fact_conflict.clear("fa")

    print("① 存粉色:", apply("fa", {"喜欢的颜色": "粉色"}))
    print("② 改口蓝色:", apply("fa", {"喜欢的颜色": "蓝色"}))
    print("③ 再确认蓝色:", apply("fa", {"喜欢的颜色": "蓝色"}))
