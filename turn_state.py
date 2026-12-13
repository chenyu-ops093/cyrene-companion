"""每轮一行 JSONL：她这轮看到了什么、做了什么、有没有被拦。

为什么
    出问题的时候，现在要翻 trace、状态文件、日志三处。
    这里只记「一轮的骨架」：状态、工具数、耗时、冷/倦、一致性拦截。
    不记正文（正文在 sessions.db），所以体积小、可以长期留着。

轮转
    超过 5MB 就改名 .1，只留一份旧的。
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

import config

BASE = Path(config.BASE_DIR)
PATH = Path(os.getenv("XILIAN_TURN_STATE") or (BASE / "logs" / "turn_state.jsonl"))
MAX_BYTES = 5 * 1024 * 1024


def record(
    owner: str = "local",
    session_id: str = "",
    turn_id: str = "",
    **fields,
) -> bool:
    try:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        if PATH.exists() and PATH.stat().st_size > MAX_BYTES:
            try:
                PATH.replace(PATH.with_name(PATH.name + ".1"))
            except Exception:
                pass
        rec = {
            "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "owner": owner or "local",
            "session": session_id or "",
            "turn": turn_id or "",
        }
        for key, value in fields.items():
            if value is None or value == "" or value == [] or value == {}:
                continue
            rec[key] = value
        with PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return True
    except Exception:
        return False


def tail(n: int = 20) -> list[dict]:
    """最近 n 行（调试/以后做界面用）。"""
    try:
        if not PATH.is_file():
            return []
        lines = PATH.read_text(encoding="utf-8").splitlines()[-max(1, int(n)):]
    except Exception:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out
