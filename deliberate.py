"""她要不要开口：说 / 等 / 沉默。

为什么不是又一个定时器
    以前的活跃判断是「时间窗 + 配额」：到点、没超次数，就发。
    这不等于「她想说」——她累了、他三天没回、他刚说想安静，都该能让她**选择不说**。
    所以这里把决定做成三态，并且把「沉默」也记下来，能观测、能解释。

判定顺序
    1. 开关关掉 → silence
    2. 手动静音（今晚不打扰）→ silence，到点自动解除
    3. 不在 6:00~24:00 → silence，到明早
    4. 今天是纪念日 → speak（优先于配额）
    5. 今天已经说满 3 次 → wait
    6. 上一条主动还没被回：
         1 条没回 → 3 小时后再看
         2 条没回 → 12 小时
         3 条以上 → 72 小时
    7. 她自己累/冷 → wait（不是「不想理你」，是没力气）
    8. 23 点后 & 今天没聊 → speak 晚安
    9. 7~9 点 & 今天没聊 → speak 早安
    10. 超过 180 分钟没说话 → speak
    11. 其余 → wait

状态存在 companion_state.json：unanswered / last_any_at / mute_until。
每次判定写一行 logs/deliberation.jsonl，事后能回答「她那天为什么没说话」。
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from pathlib import Path

import config

BASE = Path(config.BASE_DIR)
LOG = BASE / "logs" / "deliberation.jsonl"
MAX_LOG_BYTES = 2 * 1024 * 1024


def _now(now: datetime | None = None) -> datetime:
    return now or datetime.now()


def _c():
    import companion

    return companion


def _state() -> dict:
    try:
        return _c().load_state() or {}
    except Exception:
        return {}


def _update(fn) -> dict:
    try:
        return _c().bump_state(fn) or {}
    except Exception:
        return {}


def _parse(value) -> datetime | None:
    s = str(value or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(s[:19], fmt)
        except Exception:
            continue
    return None


def _fmt(dt: datetime | None) -> str | None:
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else None


def _last_user(owner: str) -> datetime | None:
    try:
        c = _c()
        sid = c.latest_session_id(owner)
        return c.last_user_message_at(sid) if sid else None
    except Exception:
        return None


def _her_tired(owner: str) -> bool:
    try:
        import tired

        return bool(tired.active(owner))
    except Exception:
        return False


def _her_cold(owner: str) -> bool:
    try:
        import cold_mood

        return bool(cold_mood.get(owner))
    except Exception:
        return False


def _quiet_until(now: datetime, start_hour: int) -> datetime:
    start = datetime.combine(now.date(), time(hour=max(0, min(23, int(start_hour)))))
    if now < start:
        return start
    return start + timedelta(days=1)


def _tomorrow_start(now: datetime, start_hour: int) -> datetime:
    return datetime.combine(now.date() + timedelta(days=1), time(hour=max(0, min(23, int(start_hour)))))


def _reset_unanswered(owner: str) -> None:
    _update(lambda s: {**s, "unanswered": 0})


def _log(rec: dict) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > MAX_LOG_BYTES:
            try:
                LOG.replace(LOG.with_name(LOG.name + ".1"))
            except Exception:
                pass
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def decide(owner: str = "local", now: datetime | None = None, log: bool = True) -> dict:
    """三态决定：{"action": "speak|wait|silence", "reason", "until", ...}。永不抛异常。"""
    owner = owner or "local"
    now = _now(now)
    try:
        c = _c()
        pol = c.policy()
        state = _state()
        last_user = _last_user(owner)
        last_any = _parse(state.get("last_any_at")) or _parse(state.get("last_care_at"))
        unanswered = int(state.get("unanswered") or 0)
        if last_user and last_any and last_user > last_any and unanswered:
            unanswered = 0
            _reset_unanswered(owner)

        info = {
            "now": now.strftime("%Y-%m-%d %H:%M"),
            "last_user": _fmt(last_user),
            "last_any": _fmt(last_any),
            "unanswered": unanswered,
            "today_count": max(
                int(state.get(f"count_{now.date().isoformat()}", 0)),
                int(state.get(f"shared_count_{now.date().isoformat()}", 0)),
            ),
        }

        def out(action: str, reason: str, until: datetime | None = None, **extra) -> dict:
            rec = {
                "action": action,
                "reason": reason,
                "until": _fmt(until),
                "owner": owner,
                **info,
                **extra,
            }
            if log:
                _log(rec)
            return rec

        if not c.enabled():
            return out("silence", "disabled")

        mute_until = _parse(state.get("mute_until"))
        if mute_until and now < mute_until:
            return out("silence", "muted", mute_until)

        start_hour = int(pol["start_hour"])
        end_hour = int(pol["end_hour"])
        if not (start_hour <= now.hour < end_hour):
            return out("silence", "quiet", _quiet_until(now, start_hour))

        hit = None
        try:
            import journal

            hit = journal.due(owner, now=now.date())
        except Exception:
            hit = None
        if hit:
            today = now.date().isoformat()
            if not state.get(f"milestone_{today}"):
                return out("speak", "milestone", detail=hit)

        max_per_day = int(pol["max_per_day"])
        if info["today_count"] >= max_per_day:
            return out("wait", "quota", _tomorrow_start(now, start_hour))

        if unanswered and last_any:
            hours = 3 if unanswered == 1 else (12 if unanswered == 2 else 72)
            until = last_any + timedelta(hours=hours)
            if now < until:
                return out("wait", "backoff", until)

        if _her_tired(owner):
            return out("wait", "her_tired")
        if _her_cold(owner):
            return out("wait", "her_cold")

        today = now.date().isoformat()
        talked_today = bool(last_user and last_user.date() == now.date())
        if now.hour >= int(pol["night_hour"]) and not state.get(f"night_{today}") and not talked_today:
            return out("speak", "night")
        morning = int(pol["morning_hour"])
        if morning <= now.hour < morning + 2 and not state.get(f"morning_{today}") and not talked_today:
            return out("speak", "morning")
        if last_user:
            idle_min = (now - last_user).total_seconds() / 60
            if idle_min >= float(pol["idle_minutes"]):
                return out("speak", "missing")
        return out("wait", "not_now")
    except Exception as exc:
        rec = {"action": "silence", "reason": "error", "error": str(exc)[:120], "owner": owner}
        _log(rec)
        return rec


def mark_sent(owner: str, reason: str, now: datetime | None = None) -> dict:
    """她真的发出去了：记一次「没被回」的账，并把两套时钟对齐。"""
    owner = owner or "local"
    now = _now(now)

    def _f(state: dict) -> dict:
        state = dict(state or {})
        today = now.date().isoformat()
        state["unanswered"] = int(state.get("unanswered") or 0) + 1
        state["last_any_at"] = now.strftime("%Y-%m-%d %H:%M:%S")
        state["last_reason"] = str(reason or "")
        state[f"shared_count_{today}"] = int(state.get(f"shared_count_{today}") or 0) + 1
        if reason:
            state[f"{reason}_{today}"] = True
        return state

    return _update(_f)


def mute(owner: str = "local", hours: float = 10, now: datetime | None = None) -> dict:
    """今晚不打扰：到点自动解除，不用记得回来关。"""
    owner = owner or "local"
    now = _now(now)
    until = now + timedelta(hours=max(0.5, float(hours or 10)))
    _update(lambda s: {**s, "mute_until": until.strftime("%Y-%m-%d %H:%M:%S")})
    return {"ok": True, "mute_until": until.strftime("%Y-%m-%d %H:%M:%S")}


def unmute(owner: str = "local") -> dict:
    owner = owner or "local"

    def _f(state: dict) -> dict:
        state = dict(state or {})
        state.pop("mute_until", None)
        return state

    _update(_f)
    return {"ok": True, "mute_until": None}


def status(owner: str = "local", now: datetime | None = None) -> dict:
    now = _now(now)
    state = _state()
    decision = decide(owner, now, log=False)
    return {
        **decision,
        "enabled": _c().enabled(),
        "mute_until": state.get("mute_until"),
        "unanswered": int(state.get("unanswered") or 0),
    }
