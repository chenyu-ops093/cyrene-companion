"""上一句离现在多久 —— 只用来判断语境，不让她说出口。

为什么
    她不知道"这次隔了三天"，于是要么接着三天前的话头说（很怪），
    要么把"刚说过"的事当成旧事重提。时间感得给她，但不能变成台词
    （"啊，我们已经三小时没见了"——那不像她）。

做法
    查这个会话里上一句（他说的或她自己主动发的都算）的时间，
    算个大概的间隔，拼成一小段提示：

        【间隔】离上一句大约 4 小时（是伙伴说的）。
        别把"隔了多久"说出口；按它判断语境：
        刚才说的 → 顺着说；隔了几小时 → 可以重新开口；
        隔了一天以上 → 别接着旧话题，当新的一天。

    间隔是粗粒度（几分钟 / 半小时 / 几小时 / 昨天 / 几天前），
    不需要精确到分。
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))


def phrase(seconds: float) -> str:
    """把秒数说成人话（粗粒度）。"""
    s = max(0.0, float(seconds))
    if s < 120:
        return "刚才"
    if s < 1800:
        return "半小时内"
    if s < 7200:
        return "一小时以内"
    if s < 86400:
        return f"大约 {max(1, int(round(s / 3600)))} 小时"
    days = s / 86400
    if days < 2:
        return "一天"
    if days < 7:
        return f"{int(days)} 天"
    return f"{int(days)} 天"


def previous_rows(rows: list[dict], current_text: str, current_turn_id: str | None) -> list[dict]:
    """决策提示有附加说明，按轮次排除本轮；无 ID 的旧调用仅匹配末条用户原话。"""
    if current_turn_id and any(r.get("turn_id") == current_turn_id for r in rows):
        return [r for r in rows if r.get("turn_id") != current_turn_id]
    if rows and rows[-1].get("role") == "user" and not (current_turn_id and rows[-1].get("turn_id")):
        cur = "".join(str(current_text or "").split())
        if cur and "".join(str(rows[-1].get("content") or "").split()) == cur:
            return rows[:-1]
    return rows


def since_last(session_id: str | None, current_text: str = "", current_turn_id: str | None = None) -> dict | None:
    """上一句离现在多久。返回 {seconds, phrase, who}；没有上一句就 None。"""
    if not session_id:
        return None
    try:
        from session_store import store

        rows = store.get_messages(session_id, limit=4) or []
    except Exception:
        return None
    for row in reversed(previous_rows(rows, current_text, current_turn_id)):
        text = "".join(str((row or {}).get("content") or "").split())
        if not text:
            continue
        ts = str((row or {}).get("created_at") or "")
        try:
            at = datetime.fromisoformat(ts.replace("/", "-"))
        except Exception:
            return None
        gap = (datetime.now() - at).total_seconds()
        who = "人家主动说的" if (row.get("role") == "assistant") else "伙伴说的"
        return {"seconds": gap, "phrase": phrase(gap), "who": who}
    return None


def hint(session_id: str | None, current_text: str = "", current_turn_id: str | None = None) -> str:
    info = since_last(session_id, current_text, current_turn_id)
    if not info:
        return ""
    gap = info["seconds"]
    if gap < 120:
        mood = "就是接着刚才那句说的，顺着说就行"
    elif gap < 3600:
        mood = "隔了一小会儿，可以接着刚才那件事，也可以先问一句他这会儿怎么样"
    elif gap < 8 * 3600:
        mood = "隔了几个小时，别把刚才的话头硬接上；可以重新开口"
    elif gap < 30 * 3600:
        mood = "隔了快一天，按新的一段说话；他昨天说的事可以提，但别当下文接着讲"
    else:
        mood = "隔了一天以上，别接着旧话题往下讲；当新的一天，重新开始"
    return (
        "\n\n【间隔】离上一句" + info["phrase"] + "（" + info["who"] + "）。"
        "**别把「隔了多久」说出口**（那很怪），只用来判断语境：" + mood + "。"
    )
