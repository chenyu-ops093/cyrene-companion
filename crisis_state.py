"""短期安全跟进。只保存时间，普通续谈不延长有效期，私聊与各群隔离。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import crisis
import json_store

BASE = Path(__file__).resolve().parent
STATE = BASE / "crisis_state.json"
TTL_MINUTES = 30


def _default() -> dict:
    return {}


def set_pending(owner: str = "local") -> None:
    rec = {"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    json_store.update(STATE, lambda d: {**d, owner or "local": rec}, _default())


def pending(owner: str = "local") -> bool:
    try:
        rec = (json_store.load(STATE, _default()) or {}).get(owner or "local") or {}
        at = rec.get("at") or ""
        if not at:
            return False
        age = (datetime.now() - datetime.strptime(at, "%Y-%m-%d %H:%M:%S")).total_seconds() / 60
        if age >= TTL_MINUTES:
            clear(owner)
            return False
        return True
    except Exception:
        return False


def clear(owner: str = "local") -> None:
    json_store.update(STATE, lambda d: {k: v for k, v in d.items() if k != (owner or "local")}, _default())


def begin_turn(owner: str, text: str) -> str:
    """返回本轮安全处理级别。新风险优先，不能用模型的 calm 代替用户确认。"""
    level = crisis.classify(text)
    if level == "risk" and crisis.denies_immediate_action(text) and pending(owner):
        # 回答了上一轮的问题，不重启整套初次询问，也不直接解除关注。
        return "followup"
    if level:
        set_pending(owner)
        return level
    if not pending(owner):
        return ""
    if crisis.UNSAFE_REPLY.fullmatch(text.strip()):
        return "urgent"
    if crisis.confirms_safety(text):
        clear(owner)
        return ""
    return "followup"
