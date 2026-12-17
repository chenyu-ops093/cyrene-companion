"""他没想讲的私事：不追问、不猜、不暗示，也不借玩笑劝他交底。

P1-I（2026-12-17）
    证据：他说"明晚的事我想自己留着"，她先答应、下一句又"有点心虚"；
    他说不想讲散步去哪，她又说"回来可以告诉她"；他心疼她，被猜成
    "有什么舍不得、又不敢承认的东西"。

规则
    · 只在他**明确**说不想讲时记一笔（不想说 / 想自己留着 / 保密 / 别问 / 暂时不说…）
    · 记 TTL 30 分钟；期间的提示只讲"别追问、别猜、别暗示"，
      不记录原话、不写正文（避免又变成复述的素材）
    · 拒绝细节 ≠ 拒绝聊天：可以聊别的，或说说她自己的事
    · 安全（危机）另走独立逻辑，这里不管
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

STATE = BASE / "privacy_space.json"
TTL_MINUTES = 30

_DECLINE = (
    "不想说", "不想讲", "不想告诉你", "想自己留着", "自己留着", "保密",
    "先不聊", "暂时不说", "别问", "不问这个", "不方便说", "私事", "以后再说",
    "不想提", "保留一下", "说的不是我",
)


def declines(task: str) -> bool:
    """这一句是不是在说"这件事我不想讲"。"""
    t = str(task or "")
    return bool(t) and any(w in t for w in _DECLINE)


def _load() -> dict:
    try:
        if STATE.is_file():
            d = json.loads(STATE.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
    except Exception:
        pass
    return {}


def _save(d: dict) -> None:
    try:
        STATE.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def note(owner: str, task: str) -> None:
    """他这一句明确说不想讲 → 记一笔。"""
    if not declines(task):
        return
    d = _load()
    d[str(owner or "local")] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _save(d)


def active(owner: str, now: datetime | None = None) -> bool:
    raw = str(_load().get(str(owner or "local")) or "")
    if not raw:
        return False
    try:
        at = datetime.strptime(raw[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return False
    now = now or datetime.now()
    return (now - at) <= timedelta(minutes=TTL_MINUTES)


def hint(owner: str, now: datetime | None = None) -> str:
    if not active(owner, now=now):
        return ""
    return (
        "\n\n【他没想讲的私事】他刚说过有件事想自己留着、不想讲。\n"
        "· 别追问，别绕着问，也别猜他藏着什么（不说『心虚』『舍不得』『不敢承认』）；也别拿玩笑劝他交底。\n"
        "· 拒绝细节不是拒绝聊天：可以聊别的，或说说你自己的事。他主动提起时再听。\n"
    )
