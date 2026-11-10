"""她说"累了"，那就要有后果。

问题
    她说累，下一句还是完整回复、照样照顾、照样发表情 —— 那"累"就是一句空话。
    人累了是会短的、会想歇的。

规则
    · 她自己标了 tired（或说了"累了/没力气"）→ 进入"倦"状态
    · 倦的时候：**一句话**、不主动起话题、不补表情、不硬撑照顾；
      可以直说"人家想歇一会儿"，也可以就此收住
    · 衰减：3 轮或 60 分钟，先到先散（不用她"恢复"）
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "tired_state.json"
MAX_TURNS = 3
COOL_MINUTES = 60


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


def mark(owner: str = "local") -> bool:
    """进入"倦"状态。**已经在倦态里就不重置**（否则她说一次累就续一次 60 分钟，
    最后变成"累 → 更累 → 又累"的自我强化）。

    另外：同一天只认一次（晚上说了累，明天再累才算新的一轮）。
    返回是否真的新进入了倦态。
    """
    own = owner or "local"
    d = _load()
    rec = d.get(own) or {}

    # ① 已经在倦态里 → 不重置计时，也不续轮次
    if rec and active(own):
        return False

    # ② 今天已经进过一次 → 不再进（避免把"累"当口头禅）
    today = datetime.now().strftime("%Y-%m-%d")
    if str(rec.get("day") or "") == today:
        return False

    d[own] = {"since": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "turns": 0, "day": today}
    _save(d)
    return True


def clear(owner: str = "local") -> None:
    d = _load()
    d.pop(owner or "local", None)
    _save(d)


def active(owner: str = "local") -> bool:
    rec = (_load() or {}).get(owner or "local")
    if not rec or not rec.get("since"):
        return False   # 只剩"今天已经累过"的标记时，不再是倦态
    try:
        age = (datetime.now() - datetime.strptime(rec["since"], "%Y-%m-%d %H:%M:%S")).total_seconds() / 60
    except Exception:
        age = 0
    if int(rec.get("turns") or 0) >= MAX_TURNS or age >= COOL_MINUTES:
        # 只清"倦"本身，保留"今天已经累过"的标记（不然同一天能反复进）
        own = owner or "local"
        d = _load()
        d[own] = {"day": datetime.now().strftime("%Y-%m-%d")}
        _save(d)
        return False
    return True


def tick(owner: str = "local") -> None:
    d = _load()
    rec = d.get(owner or "local")
    if not rec:
        return
    rec["turns"] = int(rec.get("turns") or 0) + 1
    d[owner or "local"] = rec
    _save(d)


def block(owner: str = "local") -> str:
    if not active(owner):
        return ""
    return (
        "\n\n【你刚才说了自己累】\n"
        "这一轮**一句话就好**：不打起精神照顾他、不主动起话题、也别硬撑着说漂亮话。\n"
        "可以直说「人家想歇一会儿」，也可以只应一声就没别的了——他会懂的。"
    )
