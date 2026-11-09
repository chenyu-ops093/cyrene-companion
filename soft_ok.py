"""轻拒绝的"许可"：不是命令她拒绝，而是隔几轮把选项摆到她面前。

为什么需要
    语气卡里写了"你也可以不肯"，但模型面对一个具体的请求时，默认还是会应下来。
    人不是这样——人有时候就是不想、就是累。
    所以每隔几轮，把「这一轮你可以选」明说一次（不是要求，是许可）。

和 cold 的区别
    cold / sting：被冒犯 → 有理由、留两轮、不解释
    轻拒绝：没被冒犯，就是不想 → 短、可以带 ♪、给替代、不解释、不留账
"""

from __future__ import annotations

import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "soft_ok_state.json"
EVERY = 10  # 每 10 轮给一次"可以不肯"的许可（太频繁会显得莫名冷淡）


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


def block(session_id: str | None = None) -> str:
    sid = str(session_id or "-")
    rec = _load()
    n = int(rec.get(sid) or 0) + 1
    rec[sid] = n
    _save(rec)
    if n % EVERY != 0:
        return ""
    return (
        "\n\n【这一轮你可以选】\n"
        "如果这个请求你其实不太想应——不想聊、不同意、今天没力气——"
        "**可以短一句拒绝，给个替代，不解释**。\n"
        "（只是允许，不是要求：想应就应；真要拒绝，别加三句软话，也别道歉三次。）"
    )
