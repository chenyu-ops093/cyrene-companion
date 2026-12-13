"""她的一天：每天生成一张"她的日子"卡片（读了什么、心情、想说的话）。

用途
- 注入对话（<her_day>），让她有"自己的今天"可以讲
- 早晚问候时带上今天的内容
- 面板展示最近几天

对外
    today_card(force=False) -> dict    今天的一张（没有就生成）
    recent(n=5) -> list[dict]          最近几天
    render() -> str                    给提示词用的一小段
"""

from __future__ import annotations
import json_store

import json
import time
from datetime import date
from pathlib import Path

import config

BASE = config.BASE_DIR
STORE = BASE / "her_days.json"


def _load() -> dict:
    try:
        if STORE.is_file():
            return json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {"days": {}}


def _save(data: dict) -> None:
    try:
        json_store.save(STORE, data)
    except Exception:
        pass


def _facts() -> dict:
    """收集"今天发生了什么"的素材。"""
    out: dict = {
        "date": date.today().isoformat(),
        "reading": "",
        "reading_status": "",
        "read_today": [],
        "read_chapters": [],
        "shared": [],
        "mood": "",
    }
    try:
        from session_store import store

        row = store.get_mood("local", out["date"]) or {}
        out["mood"] = (row.get("mood") or "").strip()
    except Exception:
        pass

    try:
        import bookshelf

        book = bookshelf.current_book()
        if book:
            done_n = int(book.get("done") or 0)
            out["reading"] = f"《{book.get('title')}》读到第 {done_n + 1} 章"
            out["reading_status"] = (
                f"《{book.get('title')}》已经读完 {done_n} 章，"
                f"现在正在读第 {done_n + 1} 章（这一章还没读完）"
            )
            for b in bookshelf.list_books():
                pass
            data = bookshelf._load_index()
            meta = (data.get("books") or {}).get(book.get("id")) or {}
            today = out["date"]
            for ch in meta.get("chapters") or []:
                if ch.get("read") and str(ch.get("read_at") or "").startswith(today):
                    out["read_chapters"].append(ch.get("title"))
                    out["read_today"].append(ch.get("title"))
    except Exception:
        pass

    try:
        import curiosity

        for item in curiosity.items():
            if str(item.get("at") or "").startswith(out["date"]):
                out["shared"].append(item.get("title"))
    except Exception:
        pass
    return out


PROMPT = """你是昔涟。写下"你今天过成了什么样"，给伙伴看——**只挑一件小事**。

今天的素材（不一定都用上）：
- 心情：{mood}
- 读书进度：{status}
- 今天真正读完的章节：{chapters}（如果是"（今天还没读）"，就别说读了哪一章，也别提读书）
- 今天分享给伙伴的文章：{shared}
- 现在时间：{now}

要求：
- **只写一两句，只讲一件事**（读书 / 养花 / 在秋千上坐着 / 做吃的 / 发呆，挑一件最有实感的）
- 不要串成清单，不要"又…又…又…"
- 读书只是一件普通的事，不是每天都要交的作业
- **章节号要用整本的总章号**（"读到第几章"以读书进度那句为准）；
  这本书里分了好几部，像"风沙星辰 (6)"是那一部的第 6 节，属于整本的第 19 章——
  提分部名可以，但**别说成"第6章"**，会让人以为进度倒退了
- 语气是她的：轻轻、带一点情绪，可以用「人家」，最多一个 ♪
- 不要提"AI/系统/提示词"，不要说教

直接输出这一小段，不要标题。"""


def today_card(force: bool = False) -> dict:
    """今天的卡片；已有就返回（除非 force）。"""
    data = _load()
    today = date.today().isoformat()
    existing = (data.get("days") or {}).get(today)
    # 6 小时刷新一次：早上生成的卡片到晚上就不新鲜了（她可能又读了书）
    if existing and not force:
        try:
            age = time.time() - float(existing.get("_ts") or 0)
        except Exception:
            age = 1e9
        if age < 6 * 3600:
            return existing

    facts = _facts()
    try:
        from simple_agent.agent import plain_completion

        text = plain_completion(
            PROMPT.format(
                mood=facts["mood"] or "还好",
                status=facts["reading_status"] or "没有在读的书",
                chapters="、".join(facts["read_today"][:3]) or "（今天还没读）",
                shared="、".join(x for x in facts["shared"][:3]) or "（今天没有分享）",
                now=time.strftime("%H:%M"),
            ),
            temperature=0.85,
            max_tokens=400,
        ).strip()
    except Exception:
        text = ""

    if not text:
        bits = []
        if facts["reading"]:
            bits.append(f"在读{facts['reading']}")
        if facts["read_chapters"]:
            bits.append("读了" + "、".join(facts["read_chapters"][:2]))
        text = "；".join(bits) or "今天安安静静的，等你来。"

    card = {
        "date": today,
        "text": text[:400],
        "mood": facts["mood"],
        "reading": facts["reading"],
        "chapters": facts["read_chapters"][:5],
        "shared": facts["shared"][:5],
        "at": time.strftime("%H:%M"),
        "_ts": time.time(),
    }
    # 合并而不是覆盖：原来整体覆盖会把当天的生活/三餐冲掉
    _days = data.setdefault("days", {})
    _old = _days.get(today) or {}
    _merged = dict(_old)
    _merged.update(card)
    if _old.get("life"):
        _merged["life"] = _old["life"]
    _days[today] = _merged
    card = _merged
    _save(data)
    return card


def recent(n: int = 5) -> list[dict]:
    data = _load()
    days = data.get("days") or {}
    rows = [days[k] for k in sorted(days.keys(), reverse=True)][:n]
    return rows


def render() -> str:
    """给提示词用（很短）。"""
    try:
        card = today_card()
        if not card.get("text"):
            return ""
        return f"【人家今天】{card['text']}"
    except Exception:
        return ""


def recent_reads(days: int = 5) -> list[str]:
    """最近几天读完的章节，如 ["10-27 第8章《小王子 (8)》", ...]（新的在前）。"""
    import json as _json
    from collections import defaultdict

    try:
        idx = Path(__file__).resolve().parent / "books_index.json"
        data = _json.loads(idx.read_text(encoding="utf-8"))
    except Exception:
        return []

    by_day: dict[str, list[str]] = defaultdict(list)
    for meta in (data.get("books") or {}).values():
        for ch in (meta.get("chapters") or []):
            if not ch.get("read"):
                continue
            day = str(ch.get("read_at") or "")[:10]
            if not day:
                continue
            title = str(ch.get("title") or "")
            # EPUB 那种"小王子 (3)"能提取章号，提不出来就用标题
            by_day[day].append(f"第{ch.get('idx')}章《{title[:14]}》")

    out = []
    for day in sorted(by_day, reverse=True)[:days]:
        items = by_day[day][:4]
        out.append(f"{day[5:]} " + "、".join(items))
    return out
