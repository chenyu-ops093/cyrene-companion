"""读完后想问他一句（需求 C）：不推送，只在她本来要说话的那轮顺带提。

四条闸门（全都要满足）
    ① 开关  XILIAN_BOOK_ASK（默认开）
    ② 冷却  距上次提问 ≥ 48 小时，且当天最多 1 次
    ③ 前提  今天她读到过新章节，并且今天你说过话
    ④ 去重  同一本书同一章只问一次

语境（我们刚建立的规矩）
    · 情绪难受 / 危险语境 → 不问
    · 群聊 → 不问
    · 你们正在聊别的 → 话头接得上才问（由提示词里的措辞把握）
"""

from __future__ import annotations

import json
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "book_ask.json"
COOLDOWN_H = 48
BOOK_WORDS = (
    "读", "书", "章", "小王子", "苏菲", "那本", "看了",
    "故事", "情节", "主角", "结局", "作者",
)
MAX_PER_DAY = 1


def _load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"pending": [], "asked": {}, "asks": []}


def _save(d: dict) -> None:
    try:
        FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def _enabled() -> bool:
    try:
        import config

        return (config.env("XILIAN_BOOK_ASK") or "1").strip() not in ("0", "false", "off")
    except Exception:
        return True


def queue(book: str, chapter: str, view: str) -> None:
    """读完一章、生成看法之后调用：记一条"想问他"的素材。"""
    d = _load()
    key = f"{book}|{chapter}"
    if key in (d.get("asked") or {}):
        return
    pend = d.setdefault("pending", [])
    if any(p.get("key") == key for p in pend):
        return
    pend.append(
        {
            "key": key,
            "book": book[:60],
            "chapter": chapter[:40],
            "view": (view or "")[:160],
            "at": date.today().isoformat(),
        }
    )
    d["pending"] = pend[-12:]
    _save(d)


def _asked_recently(d: dict) -> bool:
    asks = d.get("asks") or []
    if not asks:
        return False
    try:
        last = datetime.fromisoformat(str(asks[-1]))
    except Exception:
        return False
    if datetime.now() - last < timedelta(hours=COOLDOWN_H):
        return True
    today = date.today().isoformat()
    return sum(1 for a in asks if str(a)[:10] == today) >= MAX_PER_DAY


def _new_chapter_today() -> bool:
    """她今天有没有读到新章节。"""
    try:
        data = json.loads((BASE / "books_index.json").read_text(encoding="utf-8"))
    except Exception:
        return False
    today = date.today().isoformat()
    for meta in (data.get("books") or {}).values():
        for c in meta.get("chapters") or []:
            if str(c.get("read_at") or "")[:10] == today and c.get("read"):
                return True
    return False


def _user_talked_today() -> bool:
    try:
        import config
        import sqlite3

        con = sqlite3.connect(str(config.SESSION_DB))
        cur = con.cursor()
        _col = "created_at" if _has_col(con, "created_at") else (
            "timestamp" if _has_col(con, "timestamp") else ""
        )
        if _col:
            cur.execute(
                f"SELECT COUNT(*) FROM messages WHERE role='user' "
                f"AND date({_col}) = date('now','localtime')"
            )
        else:
            cur.execute("SELECT COUNT(*) FROM messages WHERE role='user'")
        n = int(cur.fetchone()[0])
        con.close()
        return n > 0
    except Exception:
        return False


def _has_col(con, name: str) -> bool:
    try:
        cur = con.cursor()
        cur.execute("PRAGMA table_info(messages)")
        cols = {r[1] for r in cur.fetchall()}
        return name in cols
    except Exception:
        return False


def due(task: str, group: bool = False, emo: bool = False) -> dict | None:
    """这一轮能不能顺带问一句。返回 pending 项或 None。"""
    if not _enabled() or group or emo:
        return None
    if not task or len(task) > 60:
        return None
    # 话题得沾到读书，别硬拐
    if not any(w in task for w in BOOK_WORDS):
        return None
    try:
        import promise_limit as _pl

        if not _pl.nudge_ok(task):
            return None
    except Exception:
        pass
    d = _load()
    if _asked_recently(d):
        return None
    if not _new_chapter_today() or not _user_talked_today():
        return None
    pend = d.get("pending") or []
    for p in reversed(pend):
        if p.get("key") not in (d.get("asked") or {}):
            return p
    return None


def confirm(item: dict) -> None:
    """确认已经问出去了（之后 48h 不再问）。"""
    if not item:
        return
    d = _load()
    key = item.get("key") or ""
    d.setdefault("asked", {})[key] = date.today().isoformat()
    d["pending"] = [p for p in (d.get("pending") or []) if p.get("key") != key]
    d.setdefault("asks", []).append(datetime.now().isoformat(timespec="seconds"))
    d["asks"] = d["asks"][-30:]
    _save(d)


def hint_text(item: dict) -> str:
    """给提示词用的一句：不是考题，是想听他的看法。"""
    return (
        "\n\n【提示】你刚读完一章，心里还留着一点东西，可以**顺带**问他一句"
        f"（《{item.get('book')}》{item.get('chapter')}）："
        f"「{item.get('view')[:60]}」"
        "\n问法要求：是「想听你的看法」，不是考他；一句话就够，别长篇；"
        "用「你觉得……吗？」这种问法，禁止「想听听你的看法吗」这种别扭说法；"
        "如果他现在说的是别的书，就先不提这句；"
        "如果他先说了别的事，就先接他的，不硬拐。"
    )


if __name__ == "__main__":
    print("enabled:", _enabled())
    print("new chapter today:", _new_chapter_today())
    print("user talked today:", _user_talked_today())
    print("pending:", _load().get("pending"))
    print("due:", bool(due("今天过得怎么样")))


# ---- 本轮暂存（提示词和出口可能不在同一作用域，用线程本地传递）----
_LOCAL = threading.local()


def stash(item: dict | None) -> None:
    _LOCAL.item = item


def stash_pop() -> dict | None:
    item = getattr(_LOCAL, "item", None)
    _LOCAL.item = None
    return item
