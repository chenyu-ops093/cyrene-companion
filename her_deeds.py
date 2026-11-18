"""她为他做过的事：一本小账本。

为什么
    她答应过的事有账（intents），但"她真做过什么"没有账。
    于是问"你为我做过什么"，她只能靠检索碰运气，常常想不起来；
    而她答应要做的事，也没有东西可以对照。

记什么
    只记**她为他做的事**：唱了歌、讲了来历、说了那句一生一次的话、兑现了约定……
    不记他说过什么，也不记日常闲聊。

怎么用
    提示词里给最近几条（她可以提，但不许邀功）；
    他问"你为我做过什么"时，这就是她的依据。
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))


def _conn():
    import config

    con = sqlite3.connect(str(config.SESSION_DB), timeout=10)
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS deeds (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            owner      TEXT NOT NULL DEFAULT 'local',
            kind       TEXT NOT NULL DEFAULT '',
            text       TEXT NOT NULL,
            at         TEXT NOT NULL,
            session_id TEXT
        )
        """
    )
    con.execute("CREATE INDEX IF NOT EXISTS idx_deeds_owner ON deeds(owner, id)")
    con.commit()
    return con


def add(kind: str, text: str, owner: str = "local", session_id: str | None = None) -> bool:
    """记一件她做过的事（同一句 3 天内不重复记）。"""
    text = (text or "").strip()[:120]
    if not text:
        return False
    try:
        con = _conn()
        dup = con.execute(
            "SELECT 1 FROM deeds WHERE owner=? AND text=? AND at >= date('now','-3 day') LIMIT 1",
            (owner or "local", text),
        ).fetchone()
        if dup:
            con.close()
            return False
        con.execute(
            "INSERT INTO deeds(owner, kind, text, at, session_id) VALUES(?,?,?,?,?)",
            (owner or "local", (kind or "")[:12], text,
             datetime.now().strftime("%Y-%m-%d %H:%M:%S"), session_id),
        )
        con.commit()
        con.close()
        return True
    except Exception:
        return False


def recent(owner: str = "local", n: int = 6) -> list[dict]:
    try:
        con = _conn()
        rows = con.execute(
            "SELECT kind, text, at FROM deeds WHERE owner=? ORDER BY id DESC LIMIT ?",
            (owner or "local", max(1, int(n))),
        ).fetchall()
        con.close()
        return [{"kind": r[0], "text": r[1], "at": r[2]} for r in rows]
    except Exception:
        return []


def render(owner: str = "local", n: int = 5) -> str:
    """给提示词的一小段（没有就返回空串）。"""
    rows = recent(owner, n)
    if not rows:
        return ""
    lines = [f"- {r['text']}（{str(r['at'])[5:10]}）" for r in rows]
    return (
        "\n<her_deeds>\n"
        "【你为他做过的事】（这是你自己的账，被问起时按这里说；别主动邀功）\n"
        + "\n".join(lines)
        + "\n</her_deeds>\n"
    )
