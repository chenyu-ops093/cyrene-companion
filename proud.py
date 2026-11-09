"""小得意：她也会有"很开心"的时刻。

和其他状态的区别
    proud    被夸、自己办成一件事、把他从低落里拽出来 → **认下、往身上拐、收短**
             不是傲娇，不顶嘴，不赌气；也不连着来（否则变营业式俏皮）
    cold     被冒犯 → 淡
    tired    累了 → 短
    soft     允许拒绝

频率
    同一个会话里，至少隔 8 轮才可能再出现一次；冷/倦的时候不给。
"""

from __future__ import annotations

import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "proud_state.json"
COOLDOWN_TURNS = 8

# 被夸 / 被逗 / 有人替她高兴
PRAISE = (
    "厉害",
    "好棒",
    "真棒",
    "好可爱",
    "可爱",
    "了不起",
    "你真好",
    "谢谢你",
    "崇拜",
    "喜欢",
    "牛",
    "强",
    "厉害呀",
)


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


def tick(session_id: str | None = None) -> int:
    """每轮走一格，返回距上次得意过了几轮。"""
    sid = str(session_id or "-")
    d = _load()
    rec = d.get(sid) or {"turn": 0, "last": -999}
    rec["turn"] = int(rec.get("turn") or 0) + 1
    d[sid] = rec
    _save(d)
    return rec["turn"] - int(rec.get("last") or -999)


def mark(session_id: str | None = None) -> None:
    sid = str(session_id or "-")
    d = _load()
    rec = d.get(sid) or {"turn": 0, "last": 0}
    rec["last"] = int(rec.get("turn") or 0)
    d[sid] = rec
    _save(d)


def block(session_id: str | None, task: str, mood: str = "") -> str:
    """该不该把"可以得意一下"摆到她面前。"""
    if mood in ("cold", "tired"):
        return ""
    if not any(w in str(task or "") for w in PRAISE):
        return ""
    # 不再在这里 tick（外面每轮统一走一格；这里自己再走会造成"两格一轮"）
    sid = str(session_id or "-")
    rec = (_load().get(sid) or {})
    since = int(rec.get("turn") or 0) - int(rec.get("last") or -999)
    if since < COOLDOWN_TURNS:
        return ""
    # 给过就算（不然她得意了但没说"那当然"这类词，冷却永远不生效）
    mark(session_id)
    return (
        "\n\n【这一轮你可以小得意一下】\n"
        "被人这样夸，你可以**认下**（用你自己的说法，别用套话），"
        "再往自己身上拐一句，然后收住——**就一句**。\n"
        "（不是傲娇：不顶嘴、不赌气、也不解释；说完就过，别接着自夸。）"
    )
