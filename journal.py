"""情绪花圃 + 纪念日（时间线）。

两条数据：
1. 每天一朵「情绪花」（moods 表）：开心/难过/疲惫/迷茫/平静/期待，每种有花名、花语、她的一句回应。
2. 纪念日（milestones 表）：可手动记（"记住今天"），也会自动算"第一次聊天"的整月/整百天/周年。

三个用途：
- 她回应种花：**模板直出**（0 成本、秒回），不调模型。
- 她"记得"你最近的心情：每轮对话注入"本周心情摘要"（见 weekly_summary）。
- 纪念日到点：优先于普通留言，由 proactive 触发她说一句。

设计原则
- 全部按 owner 隔离。
- 任何异常都返回"空结果"，绝不把聊天搞崩。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import config
import session_store

store = session_store.store
_logger = config.get_logger()

# 六种情绪花：key → (花名, emoji, 花语, 她的一句话)
MOODS: dict[str, dict] = {
    "happy": {
        "name": "向日葵",
        "emoji": "🌻",
        "meaning": "把阳光收进口袋",
        "reply": "今天的花是向日葵呀，那人家就把它摆在最亮的地方，替你收着这份好心情♪",
    },
    "sad": {
        "name": "蓝鸢尾",
        "emoji": "🪻",
        "meaning": "难过也是认真的情绪",
        "reply": "没关系，人家这里有很多温柔的阳光，分你一半♪ 难过的时候不用撑着，人家陪着你。",
    },
    "tired": {
        "name": "白睡莲",
        "emoji": "🪷",
        "meaning": "累了就沉下去歇一会儿",
        "reply": "累了就沉进水里歇一会儿吧，花圃里的事明天再说，人家会替你看着的。",
    },
    "lost": {
        "name": "紫风铃",
        "emoji": "🔮",
        "meaning": "迷路的时候也算在走",
        "reply": "迷路也没关系的，风会替你带路；实在找不到方向，就回头喊人家一声。",
    },
    "calm": {
        "name": "满天星",
        "emoji": "✨",
        "meaning": "平静是很好的土壤",
        "reply": "安安静静的一天也被人家记下来了，这种日子最养人♪",
    },
    "hope": {
        "name": "粉樱",
        "emoji": "🌸",
        "meaning": "期待会把日子照亮",
        "reply": "那就一起等那件事发生吧，人家已经在心里替你数着日子了♪",
    },
}

MOOD_ORDER = ["happy", "calm", "hope", "tired", "lost", "sad"]


def options() -> list[dict]:
    """给客户端的花清单（顺序固定，前端好排版）。"""
    out = []
    for key in MOOD_ORDER:
        item = MOODS[key]
        out.append({"key": key, "name": item["name"], "emoji": item["emoji"], "meaning": item["meaning"]})
    return out


def today() -> str:
    return date.today().isoformat()


# ---------------------------------------------------------------- 花圃
def plant(owner: str, mood: str, note: str | None = None, day: str | None = None) -> dict:
    """种下今天的花（重复种会覆盖）；返回她的一句话。"""
    if mood not in MOODS:
        return {"ok": False, "error": f"不认识这种花：{mood}"}
    day = day or today()
    if not store.set_mood(owner, day, mood, note):
        return {"ok": False, "error": "没种下去，等下再试试"}
    item = MOODS[mood]
    return {
        "ok": True,
        "day": day,
        "mood": mood,
        "name": item["name"],
        "emoji": item["emoji"],
        "meaning": item["meaning"],
        "reply": item["reply"],
    }


def garden(owner: str, days: int = 30) -> dict:
    """花圃近况：今天的、最近的、统计。"""
    days = max(1, int(days))
    try:
        items = store.list_moods(owner, days=days)
        counts = store.count_moods(owner, days=min(days, 7))
    except Exception as exc:
        _logger.warning("读取花圃失败：%s", exc)
        items, counts = [], {}

    decorated = []
    for row in items:
        key = str(row.get("mood") or "")
        item = MOODS.get(key) or {}
        decorated.append(
            {
                "day": row.get("day"),
                "mood": key,
                "name": item.get("name") or key,
                "emoji": item.get("emoji") or "🌱",
                "meaning": item.get("meaning") or "",
                "note": row.get("note") or "",
            }
        )

    today_row = next((x for x in decorated if x["day"] == today()), None)
    return {
        "ok": True,
        "today": today_row,
        "days": decorated,
        "week": counts,
        "total": len(decorated),
    }


def weekly_summary(owner: str, days: int = 7) -> str:
    """给 prompt 用的一句话："本周心情：开心2天、疲惫1天"。没有就不返回。"""
    try:
        counts = store.count_moods(owner, days=days)
    except Exception:
        return ""
    if not counts:
        return ""
    parts = []
    for key, count in sorted(counts.items(), key=lambda kv: -kv[1]):
        item = MOODS.get(key)
        name = item["name"] if item else key
        parts.append(f"{name}{count}天")
    return "伙伴最近几天种下的心情花：" + "、".join(parts) + "。"


# ---------------------------------------------------------------- 纪念日
DATE_FMT = "%Y-%m-%d"


def _parse(text: str | None) -> date | None:
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", DATE_FMT):
        try:
            return datetime.strptime(str(text)[:19].replace("T", " "), fmt).date()
        except Exception:
            continue
    return None


def _months_between(start: date, now: date) -> int:
    """相差几个月（不做"日子没到就减一"的修正——那件事交给 _is_same_day 用钳位处理）。

    这样 1 月 31 日 + 1 个月 = 2 月 28 日（而不是被减成 0 个月）。
    """
    return (now.year - start.year) * 12 + (now.month - start.month)


def _days_between(start: date, now: date) -> int:
    return (now - start).days


def add(owner: str, title: str, day: str | None = None, repeat: str = "none") -> dict:
    day = day or today()
    if _parse(day) is None:
        return {"ok": False, "error": "日期格式要像 2026-10-17"}
    milestone_id = store.add_milestone(owner, title, day, repeat)
    if not milestone_id:
        return {"ok": False, "error": "没存下来（标题不能为空）"}
    return {"ok": True, "id": milestone_id, "title": title.strip(), "day": day, "repeat": repeat}


def items(owner: str) -> list[dict]:
    """所有纪念日：自动的"第一次聊天" + 手动记的。"""
    out: list[dict] = []
    try:
        first = _parse(store.first_session_at(owner))
        if first:
            out.append(
                {
                    "id": 0,
                    "title": "第一次和你说话",
                    "day": first.isoformat(),
                    "repeat": "auto",
                    "days": _days_between(first, date.today()),
                    "auto": True,
                }
            )
        for row in store.list_milestones(owner):
            start = _parse(row.get("day"))
            out.append(
                {
                    "id": row.get("id"),
                    "title": row.get("title"),
                    "day": row.get("day"),
                    "repeat": row.get("repeat") or "none",
                    "days": _days_between(start, date.today()) if start else 0,
                    "auto": False,
                }
            )
    except Exception as exc:
        _logger.warning("读取纪念日失败：%s", exc)
    return out


def remove(owner: str, milestone_id: int) -> dict:
    ok = store.delete_milestone(int(milestone_id), owner)
    return {"ok": bool(ok)}


def due(owner: str, now: date | None = None) -> dict | None:
    """今天是不是某个纪念日的"正日子"。

    判定：满 1 个月 / 每满 1 年 / 每满 100 天（来自"第一次聊天"），
    以及手动记的（repeat=yearly 看周年、monthly 看满月、none 只在当天提一次）。
    命中就返回 {"title", "days", "kind"}，否则 None。
    """
    now = now or date.today()
    for item in items(owner):
        start = _parse(item.get("day"))
        if not start or start > now:
            continue
        title = str(item.get("title") or "这一天")
        days = _days_between(start, now)
        if days == 0 and not item.get("auto"):
            return {"title": title, "days": 0, "kind": "today", "milestone": item}
        repeat = str(item.get("repeat") or "none")
        if repeat in ("auto", "monthly", "yearly"):
            months = _months_between(start, now)
            if months >= 1 and _is_same_day(start, now, months_shift=months):
                return {
                    "title": title,
                    "days": days,
                    "kind": "months",
                    "months": months,
                    "milestone": item,
                }
        if days in (100, 200, 300, 365 + 36) or (days and days % 100 == 0):
            return {"title": title, "days": days, "kind": "days", "milestone": item}
    return None


def _is_same_day(start: date, now: date, months_shift: int) -> bool:
    """start 往后推 months_shift 个月，是否正好是 now（处理 1/31 这类边界）。"""
    year = start.year + (start.month - 1 + months_shift) // 12
    month = (start.month - 1 + months_shift) % 12 + 1
    day = min(start.day, _days_in_month(year, month))
    return now == date(year, month, day)


def _days_in_month(year: int, month: int) -> int:
    if month == 12:
        return 31
    return (date(year, month + 1, 1) - timedelta(days=1)).day
