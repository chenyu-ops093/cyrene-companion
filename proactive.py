"""她的留言：隔空给你留一句话，你打开小程序才看到。

为什么是"懒生成"
- 微信不允许小程序后台随便推送（要订阅消息 + 用户授权），所以真正的"定时发送"发不到你手机上。
- 改成：**你打开小程序时**，服务端判断"现在该不该留一句话"；该留就现场生成、写进对话，
  并带上**预定时间**（比如早上那条写 07:30）。你不打开就不生成、也不花钱。

规则（一天最多一条）
- 早安：07:00–09:30 之间打开，且今天还没聊过
- 深夜：22:30 之后打开，且今天还没聊过
- 想你：超过 60 小时没聊，且现在是 10:00–22:00
- 开关关掉 → 完全不发（默认开）
- 同一个自然日只发一条（记在 meta 里）

安全性
- 任何异常都吞掉并返回 {"sent": False}，绝不让"留言"把正常聊天搞崩。
- 不写长期记忆（避免她以后"记得"自己说过的话）。
"""

from __future__ import annotations

from datetime import datetime, timedelta

import chat_service
import config
import session_store
import trace_log
from simple_agent.agent import react

store = session_store.store
_logger = config.get_logger()

MORNING_START, MORNING_END = (7, 0), (9, 30)
NIGHT_START = (22, 30)
GAP_HOURS = 60
GAP_START, GAP_END = (10, 0), (22, 0)

# 各场景"预定时间"（消息时间戳显示成这个点，读起来像她那个时间发的）
NOMINAL = {"morning": (7, 30), "night": (22, 40)}


# ---------------------------------------------------------------- 设置
def enabled(owner: str) -> bool:
    """开关（默认开）。"""
    value = store.get_meta(f"proactive:{owner}")
    return str(value or "1") != "0"


def set_enabled(owner: str, flag: bool) -> bool:
    return bool(store.set_meta(f"proactive:{owner}", "1" if flag else "0"))


def _last_sent(owner: str) -> datetime | None:
    raw = store.get_meta(f"proactive_last:{owner}")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw))
    except Exception:
        return None


def _last_activity(owner: str) -> datetime | None:
    """最近一次"有人说话"的时间（用会话的 updated_at 近似）。"""
    try:
        sessions = store.list_sessions(owner=owner, limit=1) or []
    except Exception:
        return None
    if not sessions:
        return None
    raw = sessions[0].get("updated_at") or ""
    text = str(raw).strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(text[:19], fmt)
        except Exception:
            continue
    return None


# ---------------------------------------------------------------- 判断
def decide(owner: str, now: datetime | None = None) -> dict:
    """该不该发、发哪种。返回 {"send": bool, "reason": str, ...}，永不抛异常。"""
    now = now or datetime.now()
    try:
        if not enabled(owner):
            return {"send": False, "reason": "disabled"}

        sent = _last_sent(owner)
        if sent and sent.date() == now.date():
            return {"send": False, "reason": "already_today"}

        # 纪念日优先：这一天比"早晚问候"更重要
        hit = None
        try:
            import journal

            hit = journal.due(owner, now=now.date())
        except Exception as exc:
            _logger.warning("纪念日判断失败（忽略）：%s", exc)
        if hit:
            return {"send": True, "reason": "milestone", "milestone": hit}

        last = _last_activity(owner)
        talked_today = bool(last and last.date() == now.date())

        hm = (now.hour, now.minute)
        if MORNING_START <= hm < MORNING_END and not talked_today:
            return {"send": True, "reason": "morning"}
        if hm >= NIGHT_START and not talked_today:
            return {"send": True, "reason": "night"}
        if last and (now - last) >= timedelta(hours=GAP_HOURS) and GAP_START <= hm < GAP_END:
            return {"send": True, "reason": "miss_you"}
        return {"send": False, "reason": "not_now"}
    except Exception as exc:
        _logger.warning("留言判断出错（当作不发）：%s", exc)
        return {"send": False, "reason": "error"}


# ---------------------------------------------------------------- 生成
_SCENES = {
    "morning": "现在是{clock}，天刚亮没多久，伙伴还没来找你。",
    "night": "现在是{clock}，已经很晚了，伙伴今天还没跟你说过话。",
    "miss_you": "现在是{clock}，伙伴已经两天多没来了。",
}


def _task_for(
    reason: str, now: datetime, detail: dict | None = None, want: dict | None = None
) -> str:
    if reason == "milestone" and detail:
        title = detail.get("title") or "这一天"
        days = int(detail.get("days") or 0)
        when = f"今天是「{title}」的日子，已经 {days} 天了" if days else f"今天是「{title}」"
        return (
            "【这条不是回复伙伴，而是你自己想主动对他说的】\n"
            + when
            + "。\n请以昔涟的口吻，对他说一到两句温柔的话：可以提到这个日子和这段相处，"
            "但不要堆日期数字、不要说教、不要用「纪念日快乐」这种客套话。可以带♪和表情暗号。"
        )

    scene = _SCENES.get(reason, "现在是{clock}。").format(clock=now.strftime("%H:%M"))

    # 她心里挂着的一件事：挑"最久没提过"的那件，别老说同一件
    _want_line = ""
    try:
        import her_wants as _hwp

        _w = want or _hwp.pick_for_proactive()
        if _w:
            _why = _w.get("why") or ""
            _want_line = (
                "\n【你心里挂着的一件事】"
                + str(_w.get("text"))
                + (f"（{_why}）" if _why else "")
                + "\n如果这句消息里合适，可以顺口提一句（一句话，别展开、别解释）；"
                "不合适就只关心他，不必硬塞。同一件事不要连着提。"
            )
    except Exception:
        _want_line = ""

    return (
        "【这条不是回复伙伴，而是你自己想主动给他留的一句话】\n"
        + scene
        + _want_line
        + "\n请以昔涟的口吻，给他留一条短消息：一到两句，温柔、具体、有画面感；"
        "可以关心他此刻的状态（吃饭、睡觉、累不累），但不要追问太多、不要说教、"
        "不要提「留言」「主动」「定时」这类词，也不要问他为什么不理你。"
        "句尾可以带一个♪，最后可以带一个表情暗号。"
    )


def _pick_session(owner: str) -> str:
    """尽量放进他最近用的那个会话；没有就新建一个。"""
    try:
        sessions = store.list_sessions(owner=owner, limit=1) or []
        if sessions and sessions[0].get("id"):
            return str(sessions[0]["id"])
    except Exception:
        pass
    return store.create_session(title="给你的留言", owner=owner)


def _created_at(reason: str, now: datetime) -> str:
    """消息时间戳：早安显示 07:30、深夜显示 22:40，其它用当前时间。"""
    if reason in NOMINAL:
        hour, minute = NOMINAL[reason]
        stamp = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return stamp.strftime("%Y-%m-%d %H:%M:%S")
    return now.strftime("%Y-%m-%d %H:%M:%S")


def send(owner: str, reason: str, now: datetime | None = None, detail: dict | None = None) -> dict:
    """生成并写进对话。失败也只返回 sent=False，不抛异常。"""
    now = now or datetime.now()
    turn_id = trace_log.new_turn_id()
    try:
        session_id = _pick_session(owner)
        _want = None
        try:
            import her_wants as _hw2

            _want = _hw2.pick_for_proactive()
        except Exception:
            _want = None
        result = react(
            _task_for(reason, now, detail, _want),
            session_id=session_id,
            memory_scope=config.MEMORY_SCOPE_SHARED,
            owner=owner,
            turn_id=turn_id,
        )
        text = "".join(result.get("answer_stream") or []).strip()
        if not text:
            return {"sent": False, "reason": reason, "error": "没有生成内容"}

        created_at = _created_at(reason, now)
        message_id = store.add_message(
            session_id, "assistant", text, turn_id=turn_id, created_at=created_at
        )
        store.set_meta(f"proactive_last:{owner}", now.isoformat())
        try:
            import deliberate as _dl

            _dl.mark_sent(owner, reason, now=now)
        except Exception:
            pass
        # 她自己主动说的这句也要进长期记忆 ——
        # 原来只进对话、不进记忆库，于是隔一天问她"你上次说的那句"，她真的想不起来。
        try:
            import memory_rag as _mr

            _mr.rag.add_memory("（这次是人家自己开口说的）", text, session_id=session_id, owner=owner)
        except Exception:
            pass
        # 这次真提到了她挂念的那件事 → 记一笔，隔几天才会再提
        try:
            if _want and _want.get("id") and str(_want.get("text")) in text:
                import her_wants as _hw3

                _hw3.mark_mentioned(_want["id"])
        except Exception:
            pass
        trace_log.log_event(
            {"event": "proactive_sent", "reason": reason, "owner": owner, "session_id": session_id},
            turn_id=turn_id,
        )
        return {
            "sent": True,
            "reason": reason,
            "text": text,
            "session_id": session_id,
            "message_id": message_id,
            "created_at": created_at,
        }
    except Exception as exc:
        _logger.warning("留言生成失败（忽略）：%s", exc)
        return {"sent": False, "reason": reason, "error": str(exc)[:200]}


def check(owner: str, now: datetime | None = None) -> dict:
    """给客户端用：该发的就发，然后把结果告诉它。

    判断统一交给 deliberate：桌面托盘和小程序用同一套「说/等/沉默」，
    不会再出现两套时钟各发各的。
    """
    try:
        import deliberate as _dl

        decision = _dl.decide(owner, now=now)
    except Exception as exc:
        _logger.warning("留言判断失败（忽略）：%s", exc)
        return {"sent": False, "reason": "error", "error": str(exc)[:200]}
    if decision.get("action") != "speak":
        return {
            "sent": False,
            "reason": decision.get("reason"),
            "action": decision.get("action"),
            "until": decision.get("until"),
        }
    return send(
        owner,
        decision.get("reason"),
        now=now,
        detail=decision.get("detail"),
    )


def status(owner: str, now: datetime | None = None) -> dict:
    """只看状态，不生成（调试/自检/小程序用）。判断同样走 deliberate。"""
    now = now or datetime.now()
    try:
        import deliberate as _dl

        d = _dl.status(owner, now)
        action = d.get("action")
        reason = d.get("reason")
        until = d.get("until")
        unanswered = d.get("unanswered")
    except Exception:
        action, reason, until, unanswered = "wait", "error", None, None
    last_sent = _last_sent(owner)
    last_active = _last_activity(owner)
    return {
        "enabled": enabled(owner),
        "would_send": action == "speak",
        "action": action,
        "reason": reason,
        "until": until,
        "unanswered": unanswered,
        "last_sent": last_sent.isoformat() if last_sent else None,
        "last_active": last_active.isoformat() if last_active else None,
        "now": now.isoformat(timespec="seconds"),
    }
