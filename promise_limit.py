"""承诺的"自动提起"限频：每天最多 2 次；明确问起时不受限（幂等）。

伙伴的要求（2026-10-31）
    "未完成的事提出有些频繁了，可不可以每天最多自动提起两次，
     如果出现明显提示词，就可以继续说。"

规则
    · 自动提起（开放问题、闲聊时顺口带）→ 每天最多 2 次
    · 明显提示词（你答应过我什么 / 上次说要给我讲什么 / 还记得答应…）→ 不计数、不限次
    · 计数字段存 promise_mentions.json：{"date": "YYYY-MM-DD", "count": n}
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import json_store

BASE = Path(__file__).resolve().parent
STATE = BASE / "promise_mentions.json"
LIMIT = 2

# 明显提示词：命中就走"正常回答"，不占自动提起额度
EXPLICIT_WORDS = (
    "答应过我", "答应过什么", "你答应", "上次说", "上次讲", "欠我",
    "说好要", "不是说要", "你之前说", "你不是说", "还记得答应",
)


def _state() -> dict:
    st = json_store.load(STATE, {}) or {}
    today = date.today().isoformat()
    if str(st.get("date")) != today:
        return {"date": today, "count": 0}
    return {"date": today, "count": int(st.get("count") or 0)}


def daily_count() -> int:
    return _state()["count"]


def is_explicit(task: str) -> bool:
    return any(w in (task or "") for w in EXPLICIT_WORDS)


def may_mention() -> bool:
    return daily_count() < LIMIT


def record_mention() -> None:
    st = _state()
    st["count"] = int(st["count"]) + 1
    json_store.save(STATE, st)


def reset() -> None:
    json_store.save(STATE, {"date": date.today().isoformat(), "count": 0})

CUE = ("答应过", "答应学", "答应要", "答应你的", "欠你", "说好要", "约定",
       "小时候的事", "小时候的故事", "小时候", "上次说")


def trim_mentions(text: str) -> str:
    """额度用满时，把这轮里"主动提约定"的句子删掉（明确问起时不要调它）。"""
    import re

    t = str(text or "")
    if not t:
        return t
    sents = [s for s in re.split(r"(?<=[。！？…~♪\\n])", t) if s.strip()]
    kept = [s for s in sents if not any(c in s for c in CUE)]
    if not kept:
        return ""
    return "".join(kept).strip()

# 这些语境里不要主动提"未做完的事/小时候"
_NO_NUDGE_CTX = (
    "http", "www.", "bilibili", "b23.tv", "视频", "听听", "链接",
    "读书", "读了", "读到", "书评", "这本书", "分享",
    "怎么看", "看法", "感悟", "意义", "为什么", "如何", "怎么想", "你觉得",
    "难过", "难受", "累", "撑不住", "压力", "焦虑", "失败", "哭",
    "几点", "时间", "天气", "气温", "吃了什么", "吃了吗", "吃什么",
)


def nudge_ok(task: str) -> bool:
    """这一轮适不适合顺口提一句未完成的事。"""
    t = (task or "").strip()
    if not t or len(t) > 60:
        return False
    low = t.lower()
    if any(w in low for w in ("http", "www.", "bilibili", "b23.tv")):
        return False
    if any(w in t for w in _NO_NUDGE_CTX):
        return False
    return True
