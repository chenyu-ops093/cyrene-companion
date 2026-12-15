"""上一次说话：真实的时间 + 内容。

为什么
    她不知道"上一次是什么时候、说了什么"，于是：
    · 时间说不准（3 小时说成"这些天"）；
    · 话头接不上（要么接旧话题，要么当成新的一天）。
    timegap 只给了一个粗粒度间隔（"大约 3 小时"）；这里再给：
    · 上一句的**绝对时间**（日期 + 时刻 + 星期）
    · 上一轮他说的与她自己回的（截断）
    并明确：这些是真实事实，提到"上次/刚才"就照这个说，不许改成别的说法；
    但别主动把"隔了多久"当台词念出来。
"""

from __future__ import annotations

import re
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

_WEEK = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")


def _dt(ts: str) -> datetime | None:
    try:
        return datetime.fromisoformat(str(ts).replace("/", "-"))
    except Exception:
        return None


def _when(at: datetime) -> str:
    return f"{at.strftime('%Y-%m-%d %H:%M')}（{_WEEK[at.weekday()]}）"


def _rel(seconds: float) -> str:
    try:
        import timegap as _tg

        return _tg.phrase(seconds)
    except Exception:
        return ""


def _cut(text: str, n: int = 42) -> str:
    """截断；顺手把表情暗号（[wink] 这类）翻成人话，别把代码念出来。"""
    t = " ".join(str(text or "").split())
    if re.fullmatch(r"(\[[a-z_]+\]\s*)+", t or ""):
        return "（发了个表情）"
    t = re.sub(r"\[[a-z_]+\]", "", t).strip()
    if not t:
        return "（发了个表情）"
    return t if len(t) <= n else t[:n] + "…"


def info(session_id: str | None, current_text: str = "") -> dict | None:
    """上一次说话（不含这一轮）：{at, at_text, rel, who, his, his_at, her, her_at}。"""
    if not session_id:
        return None
    try:
        from session_store import store

        rows = store.get_messages(session_id, limit=10) or []
    except Exception:
        return None

    cur = "".join(str(current_text or "").split())
    kept: list[dict] = [
        row for row in rows if str((row or {}).get("content") or "").strip()
    ]
    # 这一轮他那句已经落库了：只跳过最末一条（不能跳过更早的同文消息）
    if kept and cur and "".join(str(kept[-1].get("content") or "").split()) == cur:
        kept = kept[:-1]
    if not kept:
        return None

    last = kept[-1]
    at = _dt(last.get("created_at") or "")
    if not at:
        return None
    gap = max(0.0, (datetime.now() - at).total_seconds())

    his = next((r for r in reversed(kept) if r.get("role") == "user"), None)
    her = next((r for r in reversed(kept) if r.get("role") == "assistant"), None)

    def _t(row):
        d = _dt((row or {}).get("created_at") or "")
        return d.strftime("%H:%M") if d else ""

    return {
        "at": at,
        "at_text": _when(at),
        "rel": _rel(gap),
        "who": "人家主动说的" if last.get("role") == "assistant" else "伙伴说的",
        "his": _cut((his or {}).get("content")),
        "his_at": _t(his),
        "her": _cut((her or {}).get("content")),
        "her_at": _t(her),
    }


def hint(session_id: str | None, current_text: str = "") -> str:
    """给提示词的一段：上一次的真实时间与内容 + 使用规则。"""
    d = info(session_id, current_text)
    if not d:
        return ""
    _rel = ("，距现在" + d["rel"]) if d["rel"] else ""
    _who = "（这次是人家主动说的）" if d["who"] == "人家主动说的" else ""
    lines = [
        "",
        "",
        "【上一次说话】" + d["at_text"] + _rel + _who,
    ]
    if d.get("his"):
        lines.append("  他上次说：「" + d["his"] + "」" + ("（" + d["his_at"] + "）" if d.get("his_at") else ""))
    if d.get("her"):
        lines.append("  你上次回：「" + d["her"] + "」" + ("（" + d["her_at"] + "）" if d.get("her_at") else ""))
    lines.append(
        "  这是**真实的时间与内容**：提到「上次/刚才/昨天」照这个说，"
        "不许把时间改大或改小（不许把几小时说成\"这些天/好几天\"）；"
        "也别主动把\"隔了多久\"当台词念出来，只用来判断语境。"
    )
    return "\n".join(lines) + "\n"
