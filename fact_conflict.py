"""关于伙伴的"记忆冲突"：她说粉色，他说蓝色 —— 不覆盖，先问一句。

规则
    同一条事实（比如「喜欢的颜色」）他给了**不一样**的说法时：
      · 不直接改（改了就等于把他之前的说法当废话）
      · 记成"待确认"，下一轮提示里告诉她：你记得是 A，他刚说 B，问一句是不是变了
      · 他再确认一次（同一句再说一遍）→ 才写入
      · 他说"就是之前那个" → 清掉待确认，保留旧值

存哪
    meta: fact_conflict:<owner> = {"key","old","new","at"}
"""

from __future__ import annotations

import json
from datetime import datetime

CONFLICT_PREFIX = "fact_conflict:"


def _store():
    from session_store import store

    return store


def _key(owner: str) -> str:
    return CONFLICT_PREFIX + (owner or "local")


def get(owner: str = "local") -> dict | None:
    try:
        raw = _store().get_meta(_key(owner))
        return json.loads(raw) if raw else None
    except Exception:
        return None


def set_pending(owner: str, key: str, old: str, new: str, turn: str = "") -> dict:
    rec = {
        "key": str(key or "").strip()[:40],
        "old": str(old or "").strip()[:80],
        "new": str(new or "").strip()[:80],
        "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "turn": str(turn or "")[:32],
    }
    try:
        _store().set_meta(_key(owner), json.dumps(rec, ensure_ascii=False))
    except Exception:
        pass
    return rec


def clear(owner: str = "local") -> None:
    try:
        _store().set_meta(_key(owner), "")
    except Exception:
        pass


def is_confirmation(owner: str, key: str, new: str, turn: str = "") -> bool:
    """他是不是在确认"就是刚说的那个新说法"（同一轮不算确认）。"""
    rec = get(owner)
    if not rec:
        return False
    if turn and rec.get("turn") and rec.get("turn") == str(turn)[:32]:
        return False
    return rec.get("key") == str(key or "").strip()[:40] and rec.get("new") == str(new or "").strip()[:80]


def hint(owner: str = "local") -> str:
    """给提示词的一段：先把冲突问清楚。"""
    rec = get(owner)
    if not rec:
        return ""
    key = rec.get("key") or "这件事"
    old = rec.get("old") or ""
    new = rec.get("new") or ""
    return (
        "\n<fact_conflict>\n"
        f"【关于「{key}」，他这次的说过的话和你记得的不一样】\n"
        f"你记得的是：{old}\n"
        f"他这一回说的是：{new}\n"
        "（**这一轮先问一句**——是改了吗，还是两个都喜欢。用你自己的话，别急着说「记下啦」。\n"
        "他答了之后，下一轮才按新说法记；他说还是原来那个，就按原来的来。）\n"
        "</fact_conflict>\n"
    )
