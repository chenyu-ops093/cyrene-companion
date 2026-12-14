"""天气别当口头禅。

问题
    给她加了"她那边今天下雪"之后，12 句里 5 句都在说雪。新玩具效应。

做法
    · 每轮回复记一笔：这条有没有提天气
    · 24 小时内提过 2 次以上 → 提示词里加一句"别再提天气"
    · 提到 4 次以上 → 更硬：这一轮不许主动提天气
    · 状态存 weather_mute.json（7 天自动过期）

对外
    note(owner, reply) -> None
    hint(owner) -> str
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import config

STATE = config.BASE_DIR / "weather_mute.json"
KEEP_DAYS = 7

# 算"提了天气"的词（只认明显的，别把"冷"这种日常词算进去）
_WORDS = ("下雪", "雪", "下雨", "雨", "晴天", "晴", "风大", "大风", "雾",
          "天气", "外面白", "积了", "屋檐", "太阳", "阳光")


def _load() -> dict[str, list[float]]:
    try:
        if STATE.is_file():
            d = json.loads(STATE.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return {str(k): [float(x) for x in v if isinstance(x, (int, float))]
                        for k, v in d.items() if isinstance(v, list)}
    except Exception:
        pass
    return {}


def _save(d: dict[str, list[float]]) -> None:
    try:
        cutoff = time.time() - KEEP_DAYS * 86400
        out = {k: [x for x in v if x >= cutoff] for k, v in d.items()}
        STATE.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


TURN_STATE = config.BASE_DIR / "weather_mute_turn.json"


def _last_turn(owner: str) -> str:
    try:
        if TURN_STATE.is_file():
            d = json.loads(TURN_STATE.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return str(d.get(str(owner or "local")) or "")
    except Exception:
        pass
    return ""


def _set_last_turn(owner: str, turn_id: str) -> None:
    try:
        d = {}
        if TURN_STATE.is_file():
            raw = json.loads(TURN_STATE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                d = {str(k): str(v) for k, v in raw.items()}
        d[str(owner or "local")] = str(turn_id)
        TURN_STATE.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def note(owner: str, reply: str, turn_id: str | None = None) -> None:
    t = str(reply or "")
    if not t:
        return
    if not any(w in t for w in _WORDS):
        return
    key = str(owner or "local")
    # 同一轮重跑只计一次（2026-12-14）
    if turn_id and _last_turn(key) == str(turn_id):
        return
    d = _load()
    d.setdefault(key, []).append(time.time())
    _save(d)
    if turn_id:
        _set_last_turn(key, str(turn_id))


def count_recent(owner: str, hours: int = 24) -> int:
    d = _load()
    cutoff = time.time() - hours * 3600
    return len([x for x in d.get(str(owner or "local"), []) if x >= cutoff])


def hint(owner: str) -> str:
    n = count_recent(owner)
    if n < 2:
        return ""
    if n >= 4:
        return (
            "\n<weather_mute>\n"
            f"【天气】这两天你已经提过 {n} 次天气了。这一轮**不要主动提天气**——"
            "他问起才答，答一句就够。\n"
            "</weather_mute>\n"
        )
    return (
        "\n<weather_mute>\n"
        f"【天气】昨天到今天你已经提过 {n} 次天气。别把它当话题，"
        "除非他问起，或正聊到这个。\n"
        "</weather_mute>\n"
    )
