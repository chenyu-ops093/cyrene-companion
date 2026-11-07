"""危机"念头"之后的待确认状态：他说了"不想活"，下一轮确认"一个人"就升级。

只存一件事：上一轮他提过念头。下一轮他确认（一个人/是/嗯）→ 升级成硬拦截。
两轮内没下文就自己散 —— 不能一直挂着，否则一周后一句"嗯"都会触发。
"""

from __future__ import annotations

import json
from datetime import datetime

import json_store
from pathlib import Path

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
        if age > TTL_MINUTES:
            clear(owner)
            return False
        return True
    except Exception:
        return False


def clear(owner: str = "local") -> None:
    json_store.update(STATE, lambda d: {k: v for k, v in d.items() if k != (owner or "local")}, _default())
