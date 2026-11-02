"""记忆回溯：从旧对话里挑一句，让她自然地"想起来"。

不做模型调用 —— 只是把旧消息原样放进提示词，让她有机会提一句。

对外
    hint()      -> str   一行提示（没有就空）
    state()     -> dict
"""

from __future__ import annotations
import json_store

import json
import random
import time
from datetime import date, timedelta
from pathlib import Path

import config

BASE = config.BASE_DIR if hasattr(config, "BASE_DIR") else Path(__file__).resolve().parent
STATE_FILE = Path(BASE) / "callback_state.json"

MIN_AGE_DAYS = 3
MAX_AGE_DAYS = 120
COOLDOWN_HOURS = 5        # 两次"想起来"至少隔这么久
MIN_CHARS, MAX_CHARS = 10, 60


def _load() -> dict:
    try:
        if STATE_FILE.is_file():
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _save(data: dict) -> None:
    try:
        json_store.save(STATE_FILE, data)
    except Exception:
        pass


def _candidates() -> list[dict]:
    """3~120 天前、他说的、长度合适的几句。"""
    try:
        from session_store import store

        since = (date.today() - timedelta(days=MAX_AGE_DAYS)).isoformat()
        until = (date.today() - timedelta(days=MIN_AGE_DAYS)).isoformat()
        rows = store._rows(
            "SELECT content, created_at FROM messages "
            "WHERE role = 'user' AND date(created_at) BETWEEN ? AND ?",
            (since, until),
        )
    except Exception:
        return []

    out = []
    for row in rows or []:
        text = (row.get("content") or "").strip()
        if not (MIN_CHARS <= len(text) <= MAX_CHARS):
            continue
        if text.startswith("（") or text.startswith("（我"):
            continue
        out.append({"text": text, "at": str(row.get("created_at") or "")[:10]})
    return out


def hint() -> str:
    """返回一行"想起来"的提示；有冷却，不唠叨。"""
    data = _load()
    now = time.time()
    if now - float(data.get("last_at") or 0) < COOLDOWN_HOURS * 3600:
        return ""

    rows = _candidates()
    if not rows:
        return ""

    # 避开最近提过的
    used = set(data.get("used") or [])
    fresh = [r for r in rows if r["text"] not in used] or rows
    pick = random.choice(fresh)

    try:
        days = (date.today() - date.fromisoformat(pick["at"])).days
    except Exception:
        days = 0

    data["last_at"] = now
    data["used"] = (list(used) + [pick["text"]])[-30:]
    _save(data)

    when = "今天早些时候" if days <= 1 else f"{days} 天前"
    # 一半的机会"主动提"，一半只作背景（避免每轮都翻旧账，也别一直不提）
    strong = random.random() < 0.5
    tail = (
        "（这次请**尽量提一句**：用「上次你说……」这种轻的方式，一句就够；"
        "除非他在说正事、或心情很差，那就先不提。）"
        if strong
        else "（如果这轮聊得松、或正好相关，可以自然提一句；别硬塞。）"
    )
    return (
        f"【你想起一件事】{when}，伙伴说过：「{pick['text']}」\n" + tail
    )
