"""关于伙伴的"记忆冲突"：她说粉色，他说蓝色 —— 不覆盖，先问一句。

规则
    同一条事实（比如「喜欢的颜色」）他给了**不一样**的说法时：
      · 不直接改（改了就等于把他之前的说法当废话）
      · 记成"待确认"，下一轮提示里告诉她：你记得是 A，他刚说 B，问一句是不是变了
      · 他再确认一次（同一句再说一遍）→ 才写入
      · 他说"就是之前那个" → 清掉待确认，保留旧值

    11-18 起，"算不算冲突"不再由代码判：写入时先合并、不问，
    由 fact_judge 在后台让模型判成 change / both / same，
    只有 change（明确改口）才走到这里挂一条"问一句"。
    并存、同义一律静默合并——她不该为了"两个说法都成立"去审问人。

    **同一个话题只问一次**（11-17 的教训）：
      · 「称呼」这类话题压根不追问：说法不同就合并（见 fact_topic）
      · 其他话题：这个话题最近问过了（ask_once 的账本，7 天内）→ 不再问，直接采纳
      · 问的时候就记账，所以"换个键名再来一次"也拦得住

存哪
    meta: fact_conflict:<owner> = {"key","old","new","at"}
"""

from __future__ import annotations

import json
from datetime import datetime

CONFLICT_PREFIX = "fact_conflict:"
ASK_GAP_DAYS = 7          # 同一个话题，7 天内只问一次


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
    prev = get(owner) or {}
    rec = {
        "key": str(key or "").strip()[:40],
        "old": str(old or "").strip()[:80],
        "new": str(new or "").strip()[:80],
        "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "turn": str(turn or "")[:32],
        # 同一个冲突反复出现时，别把"已经问过"重置掉（否则每轮都追问）
        "asked": int(prev.get("asked") or 0) if (prev.get("key") == str(key or "").strip()[:40] and prev.get("new") == str(new or "").strip()[:80]) else 0,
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

def take_hint(owner: str = "local") -> str:
    """取出"要不要问一句"，**每 5 轮最多问一次**，最多问两次。

    之前的两个坑：
        · 每轮都问 → 气氛很怪
        · 问过就再也不提 → 等于没实现
    现在的规则：第一次立刻问；之后每满 5 轮才允许再问一次；
    问过两次还没答 → 按他后来的说法记下，不再纠缠。

    11-17 又补了一条（称呼问了很多次）：**按话题记账**。
    同一个话题 7 天内问过一次，就不再问，直接按他后来的说法记。
    称呼这类话题（fact_topic.never_ask）压根不追问。
    """
    rec = get(owner)
    if not rec:
        return ""
    asked = int(rec.get("asked") or 0)
    tick = int(rec.get("tick") or 0) + 1
    rec["tick"] = tick

    _topic = _topic_of(rec)
    if _topic and (
        _never_ask(_topic) or _asked_recently(owner, _topic)
    ):
        _adopt(owner, rec)
        return ""

    if asked >= 2:
        _adopt(owner, rec)
        return ""

    last = int(rec.get("last_tick") or 0)
    first_time = asked == 0
    if not first_time and (tick - last) < 5:
        _save(owner, rec)
        return ""

    rec["asked"] = asked + 1
    rec["last_tick"] = tick
    _save(owner, rec)
    _note_asked(owner, rec)
    key = rec.get("key") or "这件事"
    old_v = rec.get("old") or ""
    new_v = rec.get("new") or ""
    return (
        "\n<fact_conflict>\n"
        f"【关于「{key}」，他这次说过的和你记得的不一样】\n"
        f"你记得的是：{old_v}\n"
        f"他这一回说的是：{new_v}\n"
        "（**这一轮问一句就好**——是改了吗，还是两个都喜欢？用你自己的话，别急着说「记下啦」。\n"
        "偏好、习惯常常是并存的，不是二选一：能同时成立，就别逼他挑一个。\n"
        "问完就放下，别在下一轮又提；他要是绕过去了，就当没这回事。）\n"
        "</fact_conflict>\n"
    )


def _topic_of(rec: dict) -> str:
    try:
        import fact_topic

        return fact_topic.topic_of(
            rec.get("key") or "",
            f"{rec.get('old') or ''}{rec.get('new') or ''}",
        ) or ""
    except Exception:
        return ""


def _never_ask(topic: str) -> bool:
    try:
        import fact_topic

        return fact_topic.never_ask(topic)
    except Exception:
        return False


def _asked_recently(owner: str, topic: str) -> bool:
    try:
        import ask_once

        return ask_once.asked_recently(owner, topic, days=ASK_GAP_DAYS)
    except Exception:
        return False


def _note_asked(owner: str, rec: dict) -> None:
    """记一笔"这个话题问过了"—— 换个键名再来也不会重复问。"""
    try:
        import ask_once

        ask_once.note_asked(
            owner,
            f"{rec.get('key') or ''} {rec.get('old') or ''} {rec.get('new') or ''}",
        )
    except Exception:
        pass


def _save(owner: str, rec: dict) -> None:
    try:
        _store().set_meta(_key(owner), json.dumps(rec, ensure_ascii=False))
    except Exception:
        pass


def _adopt(owner: str, rec: dict) -> None:
    """问了两次都没答 / 这个话题已经问过 → 按他后来的说法记下，免得一直悬着。"""
    key = str(rec.get("key") or "")
    new = str(rec.get("new") or "")
    try:
        import fact_topic

        topic = fact_topic.topic_of(key, new)
        if topic:
            # 同一个话题写进正名，别再造一个新键
            prev = fact_topic.find(owner or "local", topic)
            merged = fact_topic.merge(prev[1] if prev else "", new, topic)
            fact_topic.remember(
                owner or "local",
                fact_topic.canonical_key(topic),
                merged,
                settled=fact_topic.never_ask(topic),
            )
        else:
            _store().upsert_fact(
                owner or "local",
                key,
                new,
                source_turn=str(rec.get("turn") or ""),
            )
    except Exception:
        pass
    clear(owner)
