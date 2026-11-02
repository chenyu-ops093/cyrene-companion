"""她的成长年表：把日记、里程碑、事实汇总成一条可回看的时间线。

设计原则：
- 只读，不改任何数据（日记/事实/里程碑的原存储逻辑一概不动）
- 纯数据层，不依赖 Streamlit（方便测试和复用）
- 隐私友好：默认只读当前 owner 的记录，不联网
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import session_store

OWNER_FALLBACK = "local"

KIND_LABELS = {
    "weekly": "周记",
    "daily": "日记",
    "fact": "记得的事",
    "milestone": "纪念日",
}

KIND_ICONS = {
    "weekly": "📖",
    "daily": "📔",
    "fact": "🗂",
    "milestone": "🎈",
}


@dataclass
class Event:
    """年表上的一条记录。"""

    day: str                 # YYYY-MM-DD
    kind: str                # weekly / daily / fact / milestone
    title: str
    detail: str = ""
    ref_id: str = ""         # 原始记录 id（日记用）
    extra: dict = field(default_factory=dict)

    @property
    def sort_key(self) -> tuple[str, int]:
        order = {"milestone": 0, "weekly": 1, "daily": 2, "fact": 3}
        return (self.day, order.get(self.kind, 9))

    @property
    def icon(self) -> str:
        return KIND_ICONS.get(self.kind, "•")

    @property
    def label(self) -> str:
        return KIND_LABELS.get(self.kind, self.kind)


def _parse_day(value: str | None) -> str:
    """把各种时间格式统一成 YYYY-MM-DD。"""
    if not value:
        return ""
    text = str(value).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y/%m/%d", "%Y%m%d"):
        try:
            return datetime.strptime(text[: len(fmt) + 2], fmt).date().isoformat()
        except Exception:
            continue
    return text[:10]


def collect(
    owner: str = OWNER_FALLBACK,
    include_diary: bool = True,
    include_facts: bool = True,
    include_milestones: bool = True,
    diary_limit: int = 200,
    fact_limit: int = 200,
) -> list[Event]:
    """汇总所有事件，按日期升序（同一天：纪念日 → 周记 → 日记 → 事实）。"""
    store = session_store.store
    events: list[Event] = []

    if include_diary:
        try:
            for row in store.list_diary(owner, limit=diary_limit):
                body = (row.get("body") or "").strip()
                events.append(
                    Event(
                        day=_parse_day(row.get("day")),
                        kind="weekly" if row.get("kind") == "weekly" else "daily",
                        title=(row.get("title") or "无题").strip(),
                        detail=body,
                        ref_id=str(row.get("id") or ""),
                    )
                )
        except Exception:
            pass

    if include_milestones:
        try:
            for row in store.list_milestones(owner):
                events.append(
                    Event(
                        day=_parse_day(row.get("day")),
                        kind="milestone",
                        title=(row.get("title") or "纪念日").strip(),
                        detail=f"重复：{row.get('repeat') or 'none'}",
                        ref_id=str(row.get("id") or ""),
                    )
                )
        except Exception:
            pass

    if include_facts:
        try:
            for row in store.list_facts(owner, limit=fact_limit):
                key = (row.get("key") or "").strip()
                value = (row.get("value") or "").strip()
                day = _parse_day(row.get("updated_at") or row.get("created_at"))
                events.append(
                    Event(
                        day=day,
                        kind="fact",
                        title=key or "（未命名）",
                        detail=value,
                    )
                )
        except Exception:
            pass

    events = [e for e in events if e.day]
    events.sort(key=lambda e: e.sort_key)
    return events


def group_by_month(events: list[Event]) -> list[tuple[str, list[Event]]]:
    """按月份分组，返回 [(2026-10, [...])]，月份从新到旧。"""
    buckets: dict[str, list[Event]] = {}
    for event in events:
        buckets.setdefault(event.day[:7], []).append(event)
    months = sorted(buckets.keys(), reverse=True)
    return [(m, buckets[m]) for m in months]


def group_by_day(events: list[Event]) -> list[tuple[str, list[Event]]]:
    """同一个月内按天分组，天从新到旧。"""
    buckets: dict[str, list[Event]] = {}
    for event in events:
        buckets.setdefault(event.day, []).append(event)
    days = sorted(buckets.keys(), reverse=True)
    return [(d, buckets[d]) for d in days]


def stats(events: list[Event]) -> dict:
    """概览：起止日、总天数、各类条数。"""
    if not events:
        return {"count": 0, "first": "", "last": "", "span_days": 0, "kinds": {}}
    days = sorted({e.day for e in events})
    first, last = days[0], days[-1]
    try:
        span = (date.fromisoformat(last) - date.fromisoformat(first)).days + 1
    except Exception:
        span = len(days)
    kinds: dict[str, int] = {}
    for event in events:
        kinds[event.kind] = kinds.get(event.kind, 0) + 1
    return {"count": len(events), "first": first, "last": last, "span_days": span, "kinds": kinds}


def month_label(month: str) -> str:
    """2026-10 → 2026 年 10 月"""
    try:
        y, m = month.split("-")
        return f"{int(y)} 年 {int(m)} 月"
    except Exception:
        return month


def day_label(day: str) -> str:
    """2026-10-19 → 10 月 19 日 周日"""
    try:
        d = date.fromisoformat(day)
    except Exception:
        return day
    weekday = "一二三四五六日"[d.weekday()]
    return f"{d.month} 月 {d.day} 日 周{weekday}"


def relative(day: str, today: date | None = None) -> str:
    """距今多久：今天 / 昨天 / 3 天前 / 2 个月前"""
    try:
        d = date.fromisoformat(day)
    except Exception:
        return ""
    today = today or date.today()
    delta = (today - d).days
    if delta <= 0:
        return "今天"
    if delta == 1:
        return "昨天"
    if delta < 7:
        return f"{delta} 天前"
    if delta < 30:
        return f"{delta // 7} 周前"
    if delta < 365:
        return f"{delta // 30} 个月前"
    return f"{delta // 365} 年前"


def in_range(events: list[Event], days: int | None) -> list[Event]:
    """只保留最近 N 天（None = 全部）。"""
    if not days:
        return events
    cutoff = (date.today() - timedelta(days=days)).isoformat()
    return [e for e in events if e.day >= cutoff]
