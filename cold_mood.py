"""被冒犯之后的"余冷"：别一秒复原。

为什么要有这个
    她刚说完「这句话，人家不接」，下一轮被问「你是不是生气了」，她立刻回
    「没有生气」「那就好，人家信你」—— 两样全犯：
        · 否认情绪（明明在意，说"没生气"）
        · 收回立场（上一秒是骨头，下一秒成了"没想好怎么接"）
    而且他稍微软一点，她立刻也软 —— 太快，不像人。

规则
    · 被凶/被冒犯之后，余冷留 2 轮
    · 这 2 轮里：不否认自己在意；不主动说"没事了"；不把刚才的硬气解释成词穷
    · 他道歉 → 可以松一点，但**这一轮别全恢复**（下一轮才回暖）
    · 存法照抄 spine：只存一句原话 + 剩余轮数
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import json_store

BASE = Path(__file__).resolve().parent
STATE = BASE / "cold_state.json"
COOL_TURNS = 2          # 被冒犯那一轮之后，还冷两轮
COOL_HOURS = 1.5        # 时间上限：隔一个半小时也淡了（不数轮）


def _default() -> dict:
    return {}


def set_cold(owner: str = "local", quote: str = "") -> dict:
    rec = {
        "quote": (quote or "").strip()[:120],
        "since": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "turns": 0,
    }
    json_store.update(STATE, lambda d: {**d, owner or "local": rec}, _default())
    return rec


def get(owner: str = "local") -> dict | None:
    try:
        return (json_store.load(STATE, _default()) or {}).get(owner or "local")
    except Exception:
        return None


def clear(owner: str = "local") -> None:
    json_store.update(STATE, lambda d: {k: v for k, v in d.items() if k != (owner or "local")}, _default())


def tick(owner: str = "local") -> dict | None:
    """每轮走一次；走满就自己散（不用她"消气"）。"""
    rec = get(owner)
    if not rec:
        return None
    rec = dict(rec)
    rec["turns"] = int(rec.get("turns") or 0) + 1
    if rec["turns"] > COOL_TURNS:
        clear(owner)
        return None
    json_store.update(STATE, lambda d: {**d, owner or "local": rec}, _default())
    return rec


def block(owner: str = "local", task: str = "") -> str:
    """这一轮要不要提醒她'还在意'。"""
    rec = get(owner)
    if not rec:
        return ""
    # 隔太久了就自己淡（人不会数轮）
    try:
        from datetime import datetime as _dt2

        since = str(rec.get("since") or "")
        if since:
            age = (_dt2.now() - _dt2.strptime(since, "%Y-%m-%d %H:%M:%S")).total_seconds() / 3600
            if age >= COOL_HOURS:
                clear(owner)
                return ""
    except Exception:
        pass
    left = max(0, COOL_TURNS - int(rec.get("turns") or 0))
    said = str(task or "")
    apologizing = any(w in said for w in ("对不起", "抱歉", "我错了", "别生气", "不该那样说", "我收回"))
    asking = any(w in said for w in ("生气", "还气", "是不是不", "刚才"))

    lines = ["\n<still_cold>\n", f"【刚才他那样说过（原话）】：{rec.get('quote') or '（没记）'}\n"]
    lines.append("- 你现在还在意，这是成立的：**不要否认**（别说「人家没生气」「怎么会」）。\n")
    lines.append("- **也不要收回**刚才的态度，更不要把刚才那句话解释成「人家还没想好怎么接」\n")
    lines.append("  —— 那不是没想好，那是你当时就想那么说。\n")
    if apologizing:
        lines.append("- 他在道歉/缓和：**可以稍微松一点**，但这一轮别立刻全恢复；\n")
        lines.append("  可以说「嗯，人家听到了」，别一下子「没事啦，人家信你」。\n")
    elif asking:
        lines.append("- 他在问你是不是不高兴：**承认**（「有点在意」「刚才那句话人家确实没接」），\n")
        lines.append("  但不用解释太多，也不用马上笑。\n")
    else:
        lines.append(f"- 还能冷 {left} 轮。别主动提，也别刻意热回来；语气比平时淡一点就好。\n")
    lines.append("</still_cold>\n")
    return "".join(lines)
