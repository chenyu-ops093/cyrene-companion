"""轻量专注（番茄钟）：她陪你安静 25 分钟。

为什么做"轻量版"
- 微信不允许小程序后台弹通知，所以"到点震你一下"做不到；
  能做到的是：开始时有她的仪式感、结束（或你回到小程序）时她夸你、并且**她记得**。

两条入口
1. 聊天里说"陪我专注 25 分钟" → 她调用工具 start_focus → 回复里带流程
2. 聊天页的 ⏱ 按钮 → 直接调接口（不花模型调用，用固定语气）

数据放在 meta 里（不新建表，避免迁移风险）
- focus:<owner>       当前进行中的那一次 {started_at, minutes, task, ends_at}
- focus_stats:<owner> 每天的次数与分钟数 {"2026-10-17": {"count": 2, "minutes": 50}}
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import config
import session_store

store = session_store.store
_logger = config.get_logger()

ALLOWED_MINUTES = (10, 15, 25, 45, 60)
DEFAULT_MINUTES = 25


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def _current(owner: str) -> dict | None:
    raw = store.get_meta(f"focus:{owner}")
    if not raw:
        return None
    try:
        data = json.loads(str(raw))
        if not isinstance(data, dict):
            return None
        datetime.fromisoformat(str(data.get("ends_at")))
        return data
    except Exception:
        return None


def _stats(owner: str) -> dict:
    raw = store.get_meta(f"focus_stats:{owner}")
    if not raw:
        return {}
    try:
        data = json.loads(str(raw))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def today_summary(owner: str, now: datetime | None = None) -> str:
    """今天专注了几次、多少分钟（给"她记得"用）。没有就空字符串。"""
    now = now or datetime.now()
    day = now.date().isoformat()
    entry = _stats(owner).get(day) or {}
    count = int(entry.get("count") or 0)
    minutes = int(entry.get("minutes") or 0)
    if not count:
        return ""
    return f"今天已经专注 {count} 次、共 {minutes} 分钟"


# ---------------------------------------------------------------- 开始
def start(owner: str, minutes: int = DEFAULT_MINUTES, task: str = "", now: datetime | None = None) -> dict:
    now = now or datetime.now()
    owner = owner or "local"
    try:
        minutes = int(minutes)
    except Exception:
        minutes = DEFAULT_MINUTES
    if minutes <= 0 or minutes > 240:
        minutes = DEFAULT_MINUTES
    task = (task or "").strip()[:80]

    ends_at = now + timedelta(minutes=minutes)
    record = {
        "started_at": _iso(now),
        "minutes": minutes,
        "task": task,
        "ends_at": _iso(ends_at),
    }
    if not store.set_meta(f"focus:{owner}", json.dumps(record, ensure_ascii=False)):
        return {"ok": False, "error": "没记下来（存储不可写？）"}

    line = f"好，人家就在这儿安静陪着你～{minutes} 分钟后我喊你"
    if task:
        line += f"，先把「{task}」这段做完♪"
    else:
        line += "♪"
    return {
        "ok": True,
        "minutes": minutes,
        "task": task,
        "started_at": record["started_at"],
        "ends_at": record["ends_at"],
        # 客户端据此算倒计时：比解析 ISO 字符串稳（iOS 的 JS 引擎不认带 T 的格式）
        "remaining_sec": minutes * 60,
        "line": line,
    }


# ---------------------------------------------------------------- 结束
def finish(owner: str, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    owner = owner or "local"
    current = _current(owner)
    if not current:
        return {"ok": False, "error": "现在没有进行中的专注"}

    try:
        started = datetime.fromisoformat(str(current["started_at"]))
        ends = datetime.fromisoformat(str(current["ends_at"]))
    except Exception:
        store.set_meta(f"focus:{owner}", "")
        return {"ok": False, "error": "这条专注记录坏了，已清掉"}

    minutes = int(current.get("minutes") or DEFAULT_MINUTES)
    task = str(current.get("task") or "")
    elapsed = max(0, int((min(now, ends) - started).total_seconds() // 60))
    completed = now >= ends

    # 记进当天的统计
    stats = _stats(owner)
    day = started.date().isoformat()
    entry = stats.get(day) or {"count": 0, "minutes": 0}
    entry["count"] = int(entry.get("count") or 0) + 1
    entry["minutes"] = int(entry.get("minutes") or 0) + max(elapsed, 1)
    stats[day] = entry
    # 只保留最近 60 天，别让 meta 无限长
    if len(stats) > 60:
        for key in sorted(stats)[:-60]:
            stats.pop(key, None)
    store.set_meta(f"focus_stats:{owner}", json.dumps(stats, ensure_ascii=False))
    store.set_meta(f"focus:{owner}", "")

    if completed:
        line = f"{minutes} 分钟到啦，你做到了呀♪ 今天已经陪你专注 {entry['count']} 次了，先喝口水？"
    else:
        line = f"提前收工也没关系，刚才那 {max(elapsed, 1)} 分钟也算数♪ 要不要歇一会儿？"

    return {
        "ok": True,
        "minutes": minutes,
        "elapsed_minutes": max(elapsed, 1),
        "task": task,
        "completed": completed,
        "count_today": entry["count"],
        "minutes_today": entry["minutes"],
        "line": line,
    }


# ---------------------------------------------------------------- 查询
def status(owner: str, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    owner = owner or "local"
    current = _current(owner)
    if not current:
        return {"ok": True, "active": False, "summary": today_summary(owner, now=now)}
    try:
        ends = datetime.fromisoformat(str(current["ends_at"]))
    except Exception:
        return {"ok": True, "active": False, "summary": today_summary(owner, now=now)}
    remaining = int((ends - now).total_seconds())
    return {
        "ok": True,
        "active": remaining > 0,
        "overdue": remaining <= 0,
        "minutes": int(current.get("minutes") or DEFAULT_MINUTES),
        "task": str(current.get("task") or ""),
        "started_at": current.get("started_at"),
        "ends_at": current.get("ends_at"),
        "remaining_sec": max(0, remaining),
        "summary": today_summary(owner, now=now),
    }


def cancel(owner: str) -> dict:
    store.set_meta(f"focus:{owner or 'local'}", "")
    return {"ok": True}
