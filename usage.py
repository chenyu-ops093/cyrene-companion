"""她陪你多久了：一个很轻的使用时长账本。

为什么要有
    原来的「关心」只看钟点（饭点、深夜），不知道你们已经连着聊了一个多小时。
    陪伴类产品最容易出的问题不是冷，是**不让人走**。
    这里只做三件事：记一坐多久、到 90 分钟给一次软提示、给侧边栏一个数字。
    不弹窗、不锁屏、不强制结束；提示只是给她一个由头，说不说仍由她。

存 usage_state.json（按 owner）：
    day / first_at / last_at / count / hinted_at
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import config
import json_store

BASE = Path(config.BASE_DIR)
STATE = BASE / "usage_state.json"

CONTINUOUS_MIN = 90       # 连续聊多久算「坐久了」
GAP_RESET_MIN = 60        # 中间空了这么久，算新的一坐
HINT_COOLDOWN_MIN = 90    # 同一条提示至少隔这么久


def _now(now: datetime | None = None) -> datetime:
    return now or datetime.now()


def _parse(value) -> datetime | None:
    s = str(value or "").strip()
    if not s:
        return None
    try:
        return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def _fmt(dt: datetime | None) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else ""


def _load() -> dict:
    d = json_store.load(STATE, {})
    return d if isinstance(d, dict) else {}


def _save(d: dict) -> None:
    json_store.save(STATE, d)


def note(owner: str = "local", now: datetime | None = None) -> dict:
    """他真的说了一句：记下这一坐的起点、终点和条数。"""
    owner = owner or "local"
    now = _now(now)
    day = now.date().isoformat()
    d = _load()
    rec = d.get(owner)
    if not isinstance(rec, dict) or rec.get("day") != day:
        rec = {"day": day, "first_at": _fmt(now), "last_at": _fmt(now), "count": 0, "hinted_at": ""}
    last = _parse(rec.get("last_at"))
    if last and (now - last).total_seconds() > GAP_RESET_MIN * 60:
        rec["first_at"] = _fmt(now)
        rec["hinted_at"] = ""
    rec["last_at"] = _fmt(now)
    rec["count"] = int(rec.get("count") or 0) + 1
    d[owner] = rec
    _save(d)
    return rec


def minutes(owner: str = "local", now: datetime | None = None) -> int:
    now = _now(now)
    rec = _load().get(owner or "local")
    if not isinstance(rec, dict) or rec.get("day") != now.date().isoformat():
        return 0
    first = _parse(rec.get("first_at"))
    last = _parse(rec.get("last_at")) or now
    if not first:
        return 0
    return max(0, int((last - first).total_seconds() // 60))


def hint(owner: str = "local", now: datetime | None = None) -> str:
    """到 90 分钟给一次软提示；返回的是给她的由头，不是给用户的弹窗。"""
    owner = owner or "local"
    now = _now(now)
    if minutes(owner, now) < CONTINUOUS_MIN:
        return ""
    d = _load()
    rec = d.get(owner)
    if not isinstance(rec, dict):
        return ""
    hinted = _parse(rec.get("hinted_at"))
    if hinted and (now - hinted).total_seconds() < HINT_COOLDOWN_MIN * 60:
        return ""
    rec["hinted_at"] = _fmt(now)
    d[owner] = rec
    _save(d)
    try:
        first = _parse(rec.get("first_at"))
        since = first.strftime("%H:%M") if first else "刚才"
    except Exception:
        since = "刚才"
    return (
        "\n<usage_hint>\n"
        f"（你们从 {since} 聊到现在，已经一个多小时了。"
        "可以提一句让他起来走走、喝口水，或者去做自己的事；"
        "不是赶他走，也不用挽留。一句话就够，别让他觉得被计时。）\n"
        "</usage_hint>\n"
    )


def status(owner: str = "local", now: datetime | None = None) -> dict:
    owner = owner or "local"
    now = _now(now)
    rec = _load().get(owner) or {}
    return {
        "day": rec.get("day"),
        "first_at": rec.get("first_at"),
        "last_at": rec.get("last_at"),
        "count": int(rec.get("count") or 0),
        "minutes": minutes(owner, now),
        "hinted_at": rec.get("hinted_at") or "",
    }
