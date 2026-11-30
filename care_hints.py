"""对"他"的关心：坐太久、饭点、夜里、早上出门。

为什么
    以前的关心都落在"她自己的日子"上（读了什么、吃了什么），
    对伙伴只是泛泛地"累不累"。这里改成**跟时间走的具体提醒**：
        工作时间坐久了 → 起来走走
        到饭点       → 提醒吃饭
        夜里很晚     → 提醒休息
        早上         → 天气（下雨/下雪/适不适合出去）

分寸（很重要）
    · 一轮最多一条，而且**只是给她一个由头**，合不合适由她决定；
      提示词里会写"别硬插，合适就顺口说一句"。
    · 同一类一天只提一次；久坐 90 分钟才提一次。
    · 不主动念数据，早上的天气只说人话（下不下雨、要不要添衣）。
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

STATE = BASE / "care_state.json"
SIT_GAP_MIN = 90


def _now() -> datetime:
    return datetime.now()


def _load() -> dict:
    try:
        if STATE.is_file():
            return json.loads(STATE.read_text(encoding="utf-8")) or {}
    except Exception:
        pass
    return {}


def _save(d: dict) -> None:
    try:
        STATE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _offer(key: str, owner: str, day: str, now: datetime, gap_min: int = 20, max_n: int = 3) -> bool:
    """这一类还能不能再给她一次由头。

    原来一天只给一次：第一次她说"在吗"就把午饭的额度用掉了，
    真到饭点反而没得提。现在改成同一天最多 3 次、每次间隔 20 分钟。
    """
    d = _load()
    tag = f"{owner}|{key}"
    rec = d.get(tag)
    if isinstance(rec, dict) and str(rec.get("day") or "") == day:
        if int(rec.get("n") or 0) >= max_n:
            return False
        try:
            last = datetime.strptime(str(rec.get("at") or ""), "%Y-%m-%d %H:%M")
            if (now - last).total_seconds() < gap_min * 60:
                return False
        except Exception:
            pass
        rec["n"] = int(rec.get("n") or 0) + 1
        rec["at"] = now.strftime("%Y-%m-%d %H:%M")
        d[tag] = rec
        _save(d)
        return True
    d[tag] = {"day": day, "n": 1, "at": now.strftime("%Y-%m-%d %H:%M")}
    _save(d)
    return True


def _sit_due(owner: str, now: datetime) -> bool:
    """他坐了一阵了？看最近聊天是否持续、以及上次提醒过了多久。"""
    d = _load()
    last = str(d.get(f"{owner}|sit_at") or "")
    if not last:
        d[f"{owner}|sit_at"] = now.strftime("%Y-%m-%d %H:%M")
        _save(d)
        return False
    try:
        at = datetime.strptime(last, "%Y-%m-%d %H:%M")
    except Exception:
        return False
    if (now - at).total_seconds() < SIT_GAP_MIN * 60:
        return False
    d[f"{owner}|sit_at"] = now.strftime("%Y-%m-%d %H:%M")
    _save(d)
    return True


def _morning_weather() -> str:
    """早上的天气，说人话（不念数据）。"""
    try:
        from simple_agent.agent import get_weather

        w = get_weather("北京") or {}
        if not w.get("ok"):
            return ""
        text = str(w.get("raw") or w.get("text") or w.get("desc") or "")
        if not text:
            parts = []
            for k in ("weather", "condition", "temp", "temperature"):
                if w.get(k):
                    parts.append(str(w.get(k)))
            text = " ".join(parts)
        text = text[:60]
        low = text.lower()
        if any(k in low for k in ("雨", "rain", "雪", "snow")):
            return "外面在下雨/下雪，提醒他带伞、路上慢一点"
        if any(k in low for k in ("晴", "sunny", "clear")):
            return "今天天不错，可以说一句适合出去走走"
        return "今天天气一般，提醒他出门看看天、别穿少了"
    except Exception:
        return ""


def hint(owner: str = "local", task: str = "", now: datetime | None = None) -> str:
    """挑一条（最多一条）要给他的关心；没有就返回空串。"""
    n = now or _now()
    day = n.strftime("%Y-%m-%d")
    hm = (n.hour, n.minute)
    owner = owner or "local"

    # 深夜：23:00 之后
    if n.hour >= 23 or n.hour < 5:
        if _offer("late_night", owner, day, n):
            return "（他这边已经很晚了。可以提醒他该睡了——一句话，不用哄长。）"

    # 早上：7:00–9:30，说天气
    if (7, 0) <= hm <= (9, 30):
        if _offer("morning_weather", owner, day, n):
            w = _morning_weather()
            if w:
                return f"（早上。{w}——顺口提一句就好，别念数据。）"

    # 饭点
    if (11, 30) <= hm <= (13, 0):
        if _offer("lunch", owner, day, n):
            return "（到午饭点了。可以提一句让他去吃饭，别边干活边吃。）"
    if (17, 30) <= hm <= (19, 0):
        if _offer("dinner", owner, day, n):
            return "（到晚饭点了。可以提一句让他去吃饭。）"

    # 工作时段坐久了
    if 9 <= n.hour <= 18 and _sit_due(owner, n):
        return "（他坐了挺久了。可以提一句起来走两步、接杯水，别一直坐着。）"

    return ""
