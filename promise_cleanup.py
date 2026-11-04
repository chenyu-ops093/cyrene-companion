"""清理「还没做完的事」：去重、过期、提够次数就收掉。

伙伴的吐槽
    「小时候的事怎么一直在讲哈哈哈。有些目的可以在完成后就删掉呀。
      她说要弹《昔涟》却一次没提。」

现状问题
    intents 表里有 7 条 open，其中 3 条都是「讲小时候的事」、3 条都是「学《昔涟》」——
    重复条目让随机挑选永远挑到同一句；而《昔涟》那条被冷落。

做法
    1. 去重：同一主题（小时候 / 昔涟 / 学 / 讲 / 故事）只留一条最新的
    2. 过期：due_at 过了 1 天还没做 → 关掉（视为错过，不再反复提）
    3. 提够就收：同一条被提 2 次 → 自动关掉
    4. 挑选：按「被提次数少 → 创建时间早」排序，保证雨露均沾
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent
USAGE = BASE / "promise_usage.json"

TOPICS = {
    "小时候": ("小时候", "童年", "讲我小时候"),
    "学昔涟": ("学《昔涟》", "学昔涟", "练《昔涟》", "弹《昔涟》", "练成"),
    "讲过去": ("以前的事", "过去的事", "来历"),
}


def _usage() -> dict:
    try:
        return json.loads(USAGE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_usage(d: dict) -> None:
    try:
        USAGE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def topic_of(text: str) -> str:
    t = text or ""
    for name, words in TOPICS.items():
        if any(w in t for w in words):
            return name
    return ""


def cleanup(owner: str = "local") -> dict:
    """去重 + 过期。返回 {"merged": n, "expired": n}。"""
    merged = expired = 0
    try:
        import intents as _it0

        rows = _it0.all_open(owner)
    except Exception:
        rows = []

    # 去重：同主题只留最新一条，其余关掉
    seen: dict[str, dict] = {}
    for r in rows:
        tp = topic_of(str(r.get("text") or ""))
        if not tp:
            continue
        if tp in seen:
            _close(int(r.get("id")), "merged_duplicate")
            merged += 1
        else:
            seen[tp] = r

    # 过期：due_at 早于昨天 → 关
    cutoff = date.today() - timedelta(days=1)
    for r in rows:
        due = str(r.get("due_at") or "")[:10]
        if not due:
            continue
        try:
            d = datetime.strptime(due, "%Y-%m-%d").date()
        except Exception:
            continue
        if d < cutoff:
            _close(int(r.get("id")), "expired")
            expired += 1
    return {"merged": merged, "expired": expired}


def _close(intent_id: int, reason: str) -> None:
    try:
        from session_store import store

        if hasattr(store, "close_intent"):
            store.close_intent(intent_id, reason=reason)
        else:
            import config
            import sqlite3

            con = sqlite3.connect(str(config.SESSION_DB))
            cur = con.cursor()
            cur.execute(
                "UPDATE intents SET status='done', done_at=? WHERE id=?",
                (datetime.now().isoformat(timespec="seconds"), intent_id),
            )
            con.commit()
            con.close()
    except Exception:
        pass


def bump(intent_id: int, text: str = "") -> None:
    """她提了一次。两次就收掉。"""
    if not intent_id:
        return
    u = _usage()
    key = str(intent_id)
    rec = u.get(key) or {"n": 0}
    rec["n"] = int(rec.get("n") or 0) + 1
    rec["last"] = datetime.now().isoformat(timespec="seconds")
    rec["text"] = (text or "")[:60]
    u[key] = rec
    _save_usage(u)
    if rec["n"] >= 2:
        _close(int(intent_id), "mentioned_twice")


def bump_by_text(answer: str, owner: str = "local") -> int:
    """从她的回答里判断她提了哪条，并计数。返回被计数的 intent id（没提则 0）。"""
    a = answer or ""
    if not a:
        return 0
    try:
        import intents as _it3

        rows = _it3.all_open(owner)
    except Exception:
        rows = []
    for r in rows:
        tp = topic_of(str(r.get("text") or ""))
        if not tp:
            continue
        words = TOPICS.get(tp) or ()
        if any(w in a for w in words):
            # 真的唱出来了 → 直接算兑现
            if any(k in a for k in ("曾许下心愿", "褪色的秋千", "童话还没有兑现")):
                _close(int(r.get("id")), "fulfilled")
                return int(r.get("id"))
            # 真的讲了一件小时候的小事 → 也算兑现
            if tp == "小时候" and len(a) >= 50 and any(
                k in a for k in ("那年", "有一次", "我记得", "那时候", "小时候", "院子")
            ):
                _close(int(r.get("id")), "fulfilled")
                return int(r.get("id"))
            bump(int(r.get("id")), str(r.get("text")))
            try:
                import promise_dedupe as _pd2

                _pd2.note_remind(r)
                if _pd2.should_close(r):
                    _close(int(r.get("id")), "mentioned_enough")
            except Exception:
                pass
            return int(r.get("id"))
    return 0


def ranked(rows: list[dict]) -> list[dict]:
    """被提次数少的、创建早的排前面。"""
    u = _usage()
    def key(r: dict):
        n = int(((u.get(str(r.get("id"))) or {}).get("n")) or 0)
        return (n, str(r.get("created_at") or ""))
    try:
        return sorted(rows, key=key)
    except Exception:
        return rows


if __name__ == "__main__":
    print("cleanup:", cleanup())


def closed_recently(text: str, owner: str = "local", days: int = 7) -> bool:
    """这个主题最近是不是刚被收掉过（防止同一件事反复立、反复提）。"""
    tp = topic_of(text)
    if not tp:
        return False
    try:
        import sqlite3 as _sq
        from datetime import datetime as _dt, timedelta as _td

        import config as _cfg

        con = _sq.connect(str(_cfg.SESSION_DB))
        cur = con.cursor()
        cur.execute(
            "SELECT text, status, done_at FROM intents WHERE owner=? AND status!='open'",
            (owner or "local",),
        )
        rows = cur.fetchall()
        con.close()
        for txt, status, done in rows:
            if topic_of(str(txt or "")) != tp:
                continue
            d = str(done or "")[:10]
            if not d:
                return True
            try:
                if _dt.now() - _dt.strptime(d, "%Y-%m-%d") <= _td(days=days):
                    return True
            except Exception:
                return True
    except Exception:
        return False
    return False
