"""小得意：她也会有"很开心"的时刻。

怎么判断"被夸"
    不用词表 —— 她听得出来。这里只负责**定期把许可摆出来**：
    每 6 轮给一次「如果他在夸你，你可以认下并小得意一句」。
    是不是夸，由她自己判断；不适用就当我没说。

和其他状态的区别
    proud    被夸/办成一件事 → 认下、往身上拐、收短（不是傲娇，不连着来）
    cold     被冒犯 → 淡
    tired    累了 → 短
    soft     允许拒绝

频率
    每 6 轮一次；冷/倦的时候不给。
"""

from __future__ import annotations

import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "proud_state.json"
EVERY = 6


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
    sid = str(session_id or "-")
    d = _load()
    d[sid] = int(d.get(sid) or 0) + 1
    _save(d)
    return d[sid]


def block(session_id: str | None, task: str = "", mood: str = "") -> str:
    """每隔几轮，把"可以小得意"的许可摆一次（**不判断任务内容**）。"""
    if mood:
        return ""
    n = int((_load().get(str(session_id or "-")) or 0))
    if n == 0 or n % EVERY != 0:
        return ""
    return (
        "\n\n【这一轮你可以小得意一下 · 视情况】\n"
        "如果这一轮**他在夸你**、或者你刚把一件事办成了：\n"
        "**认下**（用你自己的说法，别用套话）→ 往自己身上拐一句 → 收住，**就一句**。\n"
        "（不是傲娇：不顶嘴、不赌气、不解释；不适用就当我没说，别硬套。）"
    )
