"""她的主动关心：久没说话 / 早安 / 晚安 时，她主动说一句话。

设计要点
- **只读判断 + 少量写入**：判断依赖"最后一次用户消息时间"，写入只有一条 assistant 消息和一份状态文件
- **不打扰**：时间窗口（默认 6:00~24:00）、每天上限（默认 3 次）、冷却（默认 3 小时）、久未说话阈值（默认 3 小时）
- **不联网也能跑**：模型不可用时用兜底句子，绝不抛异常
- **调用方负责通知**（托盘传 notify 回调），这样没有托盘时也能静默工作

状态文件：项目根目录 companion_state.json（只有时间戳和计数，不含聊天内容）
"""

from __future__ import annotations
import json_store

import json
import random
import re
from datetime import datetime, timedelta
from pathlib import Path

import config
import session_store

OWNER = "local"
STATE_FILE = Path(__file__).resolve().parent / "companion_state.json"

# 默认策略（可在 config.py 里覆盖同名配置）
DEFAULTS = {
    "enabled": True,
    "start_hour": 6,          # 这个时间之前不打扰
    "end_hour": 24,           # 这个时间之后不打扰（24 = 到零点）
    "max_per_day": 3,         # 早安 + 晚安 + 久未说话
    "cooldown_minutes": 180,
    "idle_minutes": 180,
    "morning_hour": 7,        # 早上 7 点说早安
    "night_hour": 23,         # 晚上 23 点说晚安
}

REASON_TEXT = {
    "morning": "早安",
    "night": "晚安",
    "missing": "久未说话",
}

FALLBACK = {
    "morning": "早上好呀，今天也一起慢慢来吧♪",
    "night": "夜深了，记得早点歇着，人家在这儿呢♪",
    "missing": "忙完了记得回来看人家一眼哦♪",
}


def _cfg(name: str):
    return getattr(config, f"COMPANION_{name.upper()}", DEFAULTS[name])


def policy() -> dict:
    """当前生效的主动策略。给 UI / 文档用，避免各处再写死另一套数字。"""
    return {
        k: _cfg(k)
        for k in (
            "start_hour",
            "end_hour",
            "max_per_day",
            "cooldown_minutes",
            "idle_minutes",
            "morning_hour",
            "night_hour",
        )
    }


def _now() -> datetime:
    return datetime.now()


def load_state() -> dict:
    return json_store.load(STATE_FILE, {})


def save_state(state: dict) -> None:
    json_store.save(STATE_FILE, state)


def bump_state(fn) -> dict:
    """加锁地改状态（两个线程同时触发也不会漏记一次关心）。"""
    return json_store.update(STATE_FILE, fn, {})


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(value)[:19], fmt)
        except Exception:
            continue
    return None


def latest_session_id(owner: str = OWNER) -> str:
    """最近的会话（她主动说话就发到这个会话里）。"""
    try:
        # 注意：list_sessions 的第一个位置参数是 include_archived，owner 要用关键字
        sessions = session_store.store.list_sessions(owner=owner, limit=1)
        if sessions:
            return str(sessions[0].get("id") or "")
    except Exception:
        pass
    return ""


def last_user_message_at(session_id: str) -> datetime | None:
    if not session_id:
        return None
    try:
        rows = session_store.store.get_messages(session_id, limit=30)
    except Exception:
        return None
    for row in reversed(rows):
        if row.get("role") == "user":
            return _parse_dt(row.get("created_at"))
    return None


def enabled() -> bool:
    """是否开启主动关心：状态文件里的开关优先，其次看配置。"""
    state = load_state()
    if "enabled" in state:
        return bool(state["enabled"])
    return bool(_cfg("enabled"))


def set_enabled(flag: bool) -> None:
    state = load_state()
    state["enabled"] = bool(flag)
    save_state(state)


def decide(owner: str = OWNER, now: datetime | None = None) -> tuple[str | None, dict]:
    """判断现在该不该主动说话。返回 (原因 or None, 诊断信息)。"""
    now = now or _now()
    state = load_state()
    info: dict = {"now": now.strftime("%Y-%m-%d %H:%M"), "enabled": enabled()}

    if not enabled():
        return None, {**info, "why": "关闭"}

    hour = now.hour
    if not (int(_cfg("start_hour")) <= hour < int(_cfg("end_hour"))):
        return None, {**info, "why": f"不在 {_cfg('start_hour')}:00~{_cfg('end_hour')}:00 时间段"}

    session_id = latest_session_id(owner)
    info["session"] = session_id
    if not session_id:
        return None, {**info, "why": "还没有会话"}

    today = now.date().isoformat()
    day_key = f"count_{today}"
    today_count = int(state.get(day_key, 0))
    info["today_count"] = today_count
    if today_count >= int(_cfg("max_per_day")):
        return None, {**info, "why": f"今天已经关心过 {today_count} 次"}

    last_care = _parse_dt(state.get("last_care_at"))
    if last_care:
        gap = (now - last_care).total_seconds() / 60
        info["minutes_since_last_care"] = int(gap)
        if gap < float(_cfg("cooldown_minutes")):
            return None, {**info, "why": f"距上次关心只有 {int(gap)} 分钟"}

    last_user = last_user_message_at(session_id)
    idle_minutes = None
    if last_user:
        idle_minutes = (now - last_user).total_seconds() / 60
        info["minutes_since_user"] = int(idle_minutes)

    # 优先级：晚安 > 早安 > 久未说话
    night_done = state.get(f"night_{today}")
    morning_done = state.get(f"morning_{today}")

    night_at = int(_cfg("night_hour"))
    morning_at = int(_cfg("morning_hour"))

    if hour >= night_at and not night_done:
        return "night", {**info, "why": f"到 {night_at} 点晚安时间了"}

    if morning_at <= hour < morning_at + 2 and not morning_done:
        return "morning", {**info, "why": f"{morning_at} 点档早安"}

    if idle_minutes is not None and idle_minutes >= float(_cfg("idle_minutes")):
        return "missing", {**info, "why": f"已经 {int(idle_minutes)} 分钟没说话了"}

    return None, {**info, "why": "还不到时候"}


def _recent_context(session_id: str, limit: int = 4) -> str:
    """取最近几条对话，让主动关心能接上话题（截断，避免提示词过长）。"""
    if not session_id:
        return ""
    try:
        rows = session_store.store.get_messages(session_id, limit=limit)
    except Exception:
        return ""
    bits: list[str] = []
    for row in rows[-limit:]:
        who = "伙伴" if row.get("role") == "user" else "你"
        text = (row.get("content") or "").replace("\n", " ").strip()
        if text:
            bits.append(f"{who}：{text[:60]}")
    return "\n".join(bits)


def _meal_flags() -> dict:
    """按现在几点，判断哪几顿"已经吃了"。"""
    from datetime import datetime as _dt

    h = _dt.now().hour
    return {
        "breakfast": h >= 10,
        "lunch": h >= 14,
        "dinner": h >= 21,
    }


def _life_details() -> str:
    """她今天的具体细节：三餐、小事、在读的书、读到的一句话。"""
    bits: list[str] = []
    try:
        import her_life as _hl

        life = _hl.life_card()
        _flags = _meal_flags()
        for key, label in (("breakfast", "早饭"), ("lunch", "午饭"), ("dinner", "晚饭")):
            val = str(life.get(key) or "").strip()
            if not val or val in ("还没吃", "还没到"):
                continue
            mark = "（已经吃了）" if _flags.get(key) else "（还没吃）"
            bits.append(f"{label}{val}{mark}")
        small = [str(x) for x in (life.get("small_things") or []) if str(x).strip()]
        if small:
            bits.append("今天做了：" + "；".join(small[:2]))
    except Exception:
        pass
    try:
        import bookshelf as _bs

        cur = _bs.current_book()
        if cur:
            bits.append(f"在读《{cur.get('title')}》，已读完 {cur.get('done')}/{cur.get('total')} 章")
        # 从 books_index 里取最近一章的笔记（那才是句子，不是标题）
        try:
            import json as _json

            _idx = Path(__file__).resolve().parent / "books_index.json"
            _data = _json.loads(_idx.read_text(encoding="utf-8")) if _idx.is_file() else {}
            _notes = []
            for _m in (_data.get("books") or {}).values():
                for _c in (_m.get("chapters") or []):
                    if _c.get("note"):
                        _notes.append((str(_c.get("read_at") or ""), str(_c["note"])))
            if _notes:
                _notes.sort(reverse=True)
                _quote = _notes[0][1].strip().replace("\\n", " ")
                if _quote:
                    bits.append(f"最近读到：{_quote[:50]}")
        except Exception:
            pass
    except Exception:
        pass
    return "；".join(bits)


def _bigrams(text: str) -> set[str]:
    s = re.sub(r"[^\u4e00-\u9fff]", "", text or "")
    return {s[i : i + 2] for i in range(max(0, len(s) - 1))}


def _too_similar(text: str, others: list[str], threshold: float = 0.55) -> bool:
    a = _bigrams(text)
    if not a:
        return False
    for o in others:
        b = _bigrams(o)
        if not b:
            continue
        if len(a & b) / max(1, len(a | b)) >= threshold:
            return True
    return False


def _recent_hers(session_id: str, limit: int = 8) -> list[str]:
    try:
        import session_store

        rows = session_store.store.get_messages(session_id, limit=limit * 2)
        out = [str(r.get("content") or "") for r in rows if r.get("role") == "assistant"]
        return out[-limit:]
    except Exception:
        return []




def _last_talk(session_id: str) -> str:
    """上一次说话的真实时间与内容（主动开口时也得知道）。"""
    try:
        import last_talk as _lt

        return _lt.hint(session_id, "")
    except Exception:
        return ""


def compose(reason: str, owner: str = OWNER, session_id: str = "") -> str:
    """让模型写一句主动关心；失败就用兜底句。"""
    fallback = random.choice([FALLBACK.get(reason, FALLBACK["missing"])])

    scene = {
        "morning": "现在是早上，伙伴刚醒来，你想打个招呼。",
        "night": "现在是深夜，伙伴可能还醒着，你想提醒他早点休息。",
        "missing": "伙伴有一阵子没跟你说话了，你有点想他，想轻轻问一句。",
    }.get(reason, "你想跟伙伴说句话。")

    # 她得知道"隔了多久"才可以不说错；而且**不能把隔了多久说出口**
    idle_line = ""
    if reason == "missing":
        try:
            _sid = session_id or latest_session_id(owner)
            _lu = last_user_message_at(_sid) if _sid else None
            if _lu:
                _mins = (_now() - _lu).total_seconds() / 60
                if _mins < 360:
                    _hu = f"大概 {max(1, round(_mins / 60))} 个小时"
                elif _mins < 24 * 60:
                    _hu = f"大概 {max(1, round(_mins / 60))} 个小时"
                else:
                    _hu = f"大概 {max(1, round(_mins / 60 / 24))} 天"
                if _mins < 24 * 60:
                    scene = (
                        f"伙伴{_hu}没出声了（他多半只是忙了一阵子，不是好几天没来）。"
                        "你有点想他，想轻轻搭一句。"
                    )
                else:
                    # 长间隔就别说"不是好几天没来"——前后自相矛盾（2026-12-17 评审）
                    scene = (
                        f"伙伴{_hu}没出声了（确实隔了好一阵）。"
                        "你有点想他，想轻轻搭一句。"
                    )
                idle_line = (
                    "【关于时间】不许写出你算不准的时间词：不要说「这些天」「好几天」「好久没见你」"
                    "「你怎么不说话了」「为什么不理人家」这类话——你只知道他隔了一阵子没出声，"
                    "别把间隔说出口；最多轻轻问一句「在忙吗」「吃了吗」这种当下的话。\n"
                )
        except Exception:
            idle_line = ""

    # 她今天的样子 + 具体生活细节（让问候不空泛）
    _day_line = ""
    try:
        import her_day as _hd

        _card = _hd.today_card()
        if _card.get("text"):
            _day_line = f"【人家今天】{_card['text'][:160]}\n"
    except Exception:
        _day_line = ""
    try:
        _detail = _life_details()
        if _detail:
            _day_line += f"【今天的细节】{_detail}\n"
    except Exception:
        pass

    try:
        import context_builder as _cb2

        _day_line += (
            f"【现在】{_cb2.now_text()} —— 这个点属于「{_cb2.period_of()}」，"
            "标着（还没吃）的那一顿**不许说成刚做好/正在吃**；"
            f"对应的一顿是「{_cb2.meal_at()}」；还没吃到的别说成吃过了。\\n"
        )
    except Exception:
        pass

    context = _recent_context(session_id or latest_session_id(owner))
    prompt = (
        "你是昔涟：温柔、俏皮但知性，自称「人家」，句尾偶尔带一个 ♪。\n"
        + _day_line
        + _now_hint()
        + f"【场景】{scene}\n"
        + _last_talk(session_id or latest_session_id(owner))
        + idle_line
        + (f"【你们刚才聊到】\n{context}\n" if context else "")
        + "【要求】只写一句话，20~40 个字，直接给这句话；"
        + "**不要重复你最近说过的句子**（下面【你们刚才聊到】里你自己的话，就是不能照抄的）；"
        "**带一个具体的生活细节**（吃了什么、在读哪本书、写到第几章、今天做了什么），"
        "但不要报流水账；不要表情暗号（不要 [happy] 这类）；不要问候以外的说教；最多问一个问题。"
    )

    # 首选：关掉思考（否则思考会把额度吃光，返回空）
    try:
        from simple_agent.agent import MODEL, client

        if client is not None:
            resp = client.chat.completions.create(
                model=MODEL,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.9,
                max_tokens=220,
                extra_body={"thinking": {"type": "disabled"}},
            )
            raw = (resp.choices[0].message.content or "") if getattr(resp, "choices", None) else ""
            text = _clean_line(raw)
            if text:
                _hers = _recent_hers(session_id or latest_session_id(owner))
                if _too_similar(text, _hers):
                    # 跟之前说过的话太像 → 再要一次，明确要求换说法
                    try:
                        resp2 = client.chat.completions.create(
                            model=MODEL,
                            messages=[
                                {"role": "user", "content": prompt},
                                {"role": "assistant", "content": text},
                                {"role": "user", "content": "这句你之前说过了，换一个完全不同的说法，只给一句话。"},
                            ],
                            temperature=1.0,
                            max_tokens=220,
                            extra_body={"thinking": {"type": "disabled"}},
                        )
                        raw2 = (resp2.choices[0].message.content or "") if getattr(resp2, "choices", None) else ""
                        text2 = _clean_line(raw2)
                        if text2 and not _too_similar(text2, _hers):
                            return text2
                    except Exception:
                        pass
                return text
    except Exception:
        pass

    # 退路：普通通道（额度给足，让思考跑完）
    try:
        from simple_agent.agent import plain_completion

        text = _clean_line(plain_completion(prompt, temperature=0.9, max_tokens=1500))
        if text and not _too_similar(text, _recent_hers(session_id or latest_session_id(owner))):
            return text
    except Exception:
        pass

    return fallback


def _now_hint() -> str:
    """现在几号、周几、什么时段 —— 关心的话需要这个分寸。"""
    try:
        from context_builder import now_text

        return f"【现在】{now_text()}\n（周末/深夜要更体贴一点；别把日期念给伙伴听）\n"
    except Exception:
        return ""


def _clean_line(text: str) -> str:
    """清掉思考块、引号、多余前缀；太长或太短就判为无效。"""
    if not text:
        return ""
    try:
        from text_utils import strip_thinking

        text = strip_thinking(str(text))
    except Exception:
        pass
    text = str(text or "").strip()
    for prefix in ("这句话是：", "回答：", "答：", "如下：", "昔涟："):
        if text.startswith(prefix):
            text = text[len(prefix):].strip()
    text = text.strip().strip('"').strip("「」").strip("“”").strip()
    try:
        import zh_glossary

        text = zh_glossary.fix(text)
    except Exception:
        pass
    if not text or len(text) < 6 or len(text) > 80:
        return ""
    return text


def deliver(reason: str, text: str, owner: str = OWNER, session_id: str | None = None) -> dict:
    """把这句话存成她的消息，并更新状态。"""
    session_id = session_id or latest_session_id(owner)
    if not session_id:
        return {"ok": False, "error": "没有可用的会话"}

    rowid = 0
    try:
        rowid = session_store.store.add_message(
            session_id, "assistant", text, client_id=f"companion-{datetime.now().strftime('%Y%m%d%H%M')}"
        )
    except Exception as exc:
        return {"ok": False, "error": f"写入失败：{exc}"}

    now = _now()
    today = now.date().isoformat()

    def _mark(state: dict) -> dict:
        state = dict(state or {})
        state["last_care_at"] = now.strftime("%Y-%m-%d %H:%M:%S")
        state[f"count_{today}"] = int(state.get(f"count_{today}", 0)) + 1
        state[f"{reason}_{today}"] = True
        state["last_reason"] = reason
        return state

    bump_state(_mark)   # 加锁读-改-写：并发也不会少记一次
    try:
        import deliberate as _dl

        _dl.mark_sent(owner, reason, now=now)
    except Exception:
        pass

    return {"ok": bool(rowid), "message_id": rowid, "session_id": session_id, "reason": reason, "text": text}


def tick(notify=None, owner: str = OWNER, now: datetime | None = None, force: str | None = None) -> dict:
    """调度器每 N 分钟调用一次。force 可以强制发某一种（测试/手动用）。

    正常路径先问 deliberate：说 / 等 / 沉默。它说不发，就真的不发。
    """
    # 安全待确认 / 他刚说了不想讲私事 → 不主动打扰（状态仲裁的统一许可）
    try:
        import state_arbiter as _sa

        if not _sa.can_proactive(owner):
            return {"sent": False, "info": {"action": "silence", "why": "安全跟进或隐私状态中，不主动打扰"}}
    except Exception:
        pass
    if force:
        reason = force
        info = {"action": "speak", "why": f"手动触发（{force}）"}
    else:
        try:
            import deliberate as _dl

            decision = _dl.decide(owner, now)
        except Exception as exc:
            return {"sent": False, "info": {"action": "silence", "why": f"判断失败：{exc}"}}
        if decision.get("action") != "speak":
            return {"sent": False, "info": decision}
        reason = decision.get("reason")
        info = decision

    if not reason:
        return {"sent": False, "info": info}

    # 纪念日的文案在 proactive 里（会带「今天是什么日子、多少天」）；
    # companion.compose 只认 morning/night/missing，别让它退化成泛泛一句。
    if reason == "milestone":
        try:
            import proactive as _pro

            res = _pro.send(owner, "milestone", now=now, detail=(info or {}).get("detail"))
            if res.get("sent") and callable(notify):
                try:
                    notify(res.get("text") or "")
                except Exception:
                    pass
            return {"sent": bool(res.get("sent")), "info": info, **res}
        except Exception as exc:
            return {"sent": False, "info": {**(info or {}), "why": f"纪念日发送失败：{exc}"}}

    text = compose(reason, owner)
    result = deliver(reason, text, owner, info.get("session"))
    if result.get("ok") and callable(notify):
        try:
            notify(text)
        except Exception:
            pass
    return {"sent": bool(result.get("ok")), "info": info, **result}
