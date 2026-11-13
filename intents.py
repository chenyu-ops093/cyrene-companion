"""她的承诺 / 未完成的事（intents）：到期会提醒她，也会影响她读什么、做什么。

伙伴的要求（2026-10-30）：
    "可以加她的承诺即未完成的事（到期提出来的机制）比如要弹《昔涟》，学乐理，
     这些事应该能影响她的行为，比如看书、看视频"

设计
    · 表 intents：text / due_at / status(open|done|dropped) / owner / created_at / source
    · 她的 promise 类自我记忆 → 自动进表；能从话里解析出时间（明天/下周/月底/周X）
    · 每轮注入"最近到期"的 1~3 条（去重走 inject_dedupe）
    · 影响行为：
        - curiosity 挑话题时，把 intent 里的关键词当候选（比如"乐理"）
        - 她今天的小事里，可能出现"查了会儿乐理""练了会儿琴"

对外
    add(text, due=None, owner="local", source="") -> dict | None
    due_list(owner="local", within_days=2) -> list[dict]
    render(owner="local") -> str           # 给 prompt 用
    topics(owner="local") -> list[str]     # 给 curiosity 用
    practice_line(owner="local") -> str    # 给 her_life 用
    mark_done(intent_id) / mark_dropped(intent_id)
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

import config

INIT_SQL = """
CREATE TABLE IF NOT EXISTS intents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner TEXT NOT NULL DEFAULT 'local',
    kind TEXT NOT NULL DEFAULT 'promise',
    text TEXT NOT NULL,
    due_at TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL,
    done_at TEXT,
    source TEXT,
    progress INTEGER DEFAULT 0,
    note TEXT,
    mentions INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_intents_owner ON intents(owner, status);
"""

WEEKDAYS = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}

# 能"影响行为"的方向词
PRACTICE_WORDS = {
    "乐理": "乐理",
    "琴": "琴",
    "曲": "曲子",
    "歌": "唱歌",
    "诗": "写诗",
    "画画": "画画",
    "绘本": "绘本",
}


def _migrate(con) -> None:
    """老库补列（progress / note）。"""
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(intents)")}
        if "progress" not in cols:
            con.execute("ALTER TABLE intents ADD COLUMN progress INTEGER DEFAULT 0")
        if "note" not in cols:
            con.execute("ALTER TABLE intents ADD COLUMN note TEXT")
        if "mentions" not in cols:
            con.execute("ALTER TABLE intents ADD COLUMN mentions INTEGER DEFAULT 0")
        con.commit()
    except Exception:
        pass


def _conn() -> sqlite3.Connection:
    db = Path(str(config.SESSION_DB))
    if str(db) == ":memory:":
        raise RuntimeError("内存库不支持 intents")
    con = sqlite3.connect(str(db), timeout=10)
    con.execute(INIT_SQL) if False else None
    for stmt in INIT_SQL.strip().split(";"):
        if stmt.strip():
            con.execute(stmt)
    con.commit()
    return con


def parse_due(text: str, today: date | None = None) -> str:
    """从一句话里猜截止日；猜不到就给 +7 天。"""
    t = text or ""
    base = today or date.today()

    def iso(d: date) -> str:
        return d.isoformat()

    if "今天" in t or "今晚" in t:
        return iso(base)
    if "明天" in t:
        return iso(base + timedelta(days=1))
    if "后天" in t:
        return iso(base + timedelta(days=2))
    if "大后天" in t:
        return iso(base + timedelta(days=3))

    m = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]", t)
    if m:
        try:
            return iso(date(base.year, int(m.group(1)), int(m.group(2))))
        except Exception:
            pass

    m = re.search(r"(下|这)?周([一二三四五六日天])", t)
    if m:
        target = WEEKDAYS.get(m.group(2))
        if target is not None:
            delta = (target - base.weekday()) % 7
            if m.group(1) == "下":
                delta += 7
            elif delta == 0:
                delta = 7
            return iso(base + timedelta(days=delta))

    if "月底" in t:
        nxt = (base.replace(day=28) + timedelta(days=4)).replace(day=1)
        return iso(nxt - timedelta(days=1))
    if "下周" in t:
        return iso(base + timedelta(days=7))

    return iso(base + timedelta(days=7))


# 承诺里得有"动作"，否则像"人家会等你回来"这种不算待办
_ACTION_WORDS = ("讲", "教", "弹", "读", "写", "学", "带", "唱", "画", "练", "做", "准备", "查")


def add(text: str, due: str | None = None, owner: str = "local", source: str = "", kind: str = "promise") -> dict | None:
    text = (text or "").strip()
    if len(text) < 4:
        return None
    # 只有"要做点什么"的才算未完成的事
    if not any(w in text for w in _ACTION_WORDS):
        return None
    # 去重：同一件事只留一条
    try:
        for x in all_open(owner):
            a, b = text, str(x.get("text") or "")
            if a and b and (a in b or b in a):
                return None
    except Exception:
        pass
    # 同一主题最近 7 天已经收掉过 → 不再重复立（防止"她说→记账→再提"的自循环）
    try:
        import promise_cleanup as _pc

        if _pc.closed_recently(text, owner, days=7):
            return None
    except Exception:
        pass
    # 意图键去重：换了说法但其实是同一件事，也只留一条
    try:
        import promise_dedupe as _pd

        if _pd.already_exists(text, owner):
            return None
    except Exception:
        pass
    # 同主题算同一件事：'练熟了唱给你听''手不颤了再往下唱'——都是那首歌。
    # 不合并的话，同一件事会攒成一串，读起来就是一直在拖。
    try:
        _TOPICS = (("唱", "歌", "曲"), ("讲", "故事", "说给"), ("画", "写", "做给"))
        for _x in all_open(owner):
            _old = str(_x.get("text") or "")
            for _grp in _TOPICS:
                if any(w in text for w in _grp) and any(w in _old for w in _grp):
                    return None
    except Exception:
        pass

    # 封顶：同时挂着的约定最多 3 条。
    # 不封顶就会攒成一串"等…就唱给你听"（实测攒到 7 条同义），
    # 读起来就是一直在卖关子、永远不兑现。
    try:
        _opened = all_open(owner)
        if len(_opened) >= 3:
            _oldest = sorted(_opened, key=lambda x: str(x.get("id") or 0))[: len(_opened) - 2]
            for x in _oldest:
                mark_dropped(int(x.get("id")))
            try:
                import config as _cfg

                _cfg.get_logger().info("约定封顶，收掉最早 %d 条", len(_oldest))
            except Exception:
                pass
    except Exception:
        pass

    due_at = due or parse_due(text)
    try:
        con = _conn()
        cur = con.cursor()
        cur.execute(
            "INSERT INTO intents(owner, kind, text, due_at, status, created_at, source) VALUES (?,?,?,?,?,?,?)",
            (owner or "local", kind, text[:300], due_at, "open", datetime.now().strftime("%Y-%m-%d %H:%M:%S"), source[:80]),
        )
        con.commit()
        iid = cur.lastrowid
        con.close()
        return {"id": iid, "text": text, "due_at": due_at}
    except Exception as exc:
        try:
            config.get_logger().warning("写入 intents 失败：%s", exc)
        except Exception:
            pass
        return None


def due_list(owner: str = "local", within_days: int = 2, limit: int = 3) -> list[dict]:
    """到期（或快到期）且还没做掉的；超过 3 天的自动当过期仍列出，但标记。"""
    try:
        con = _conn()
        con.row_factory = sqlite3.Row
        cur = con.cursor()
        until = (date.today() + timedelta(days=max(0, int(within_days)))).isoformat()
        cur.execute(
            "SELECT id, text, due_at, progress, note FROM intents "
            "WHERE owner = ? AND status = 'open' AND due_at IS NOT NULL AND due_at <= ? "
            "ORDER BY due_at ASC, id ASC LIMIT ?",
            (owner or "local", until, int(limit)),
        )
        rows = [dict(r) for r in cur.fetchall()]
        con.close()
        return rows
    except Exception:
        return []


def render(owner: str = "local") -> str:
    """给 prompt：到期/将到期的承诺（走每轮去重，别反复提）。"""
    rows = due_list(owner, within_days=1, limit=4)
    if not rows:
        return ""
    try:
        import inject_dedupe

        picked = set(inject_dedupe.pick([{"text": r["text"]} for r in rows]))
    except Exception:
        picked = {r["text"] for r in rows}
    rows = [r for r in rows if r["text"] in picked][:3]
    if not rows:
        return ""
    today = date.today().isoformat()
    lines = []
    for r in rows:
        due = str(r.get("due_at") or "")
        when = "今天" if due == today else ("已过期" if due < today else due)
        lines.append(f"- {r['text']}（{when}）")
    return (
        "\n<her_intents>\n"
        "【你答应过、还没做完的事】\n"
        + "\n".join(lines)
        + "\n（今天到期的可以主动提一句、并说说你打算怎么去做；没到期就别急着报账。）\n"
        "</her_intents>\n"
    )


def topics(owner: str = "local") -> list[str]:
    """把承诺里的方向词抽出来，给 curiosity 当候选话题。"""
    out: list[str] = []
    try:
        con = _conn()
        cur = con.cursor()
        cur.execute("SELECT text FROM intents WHERE owner = ? AND status = 'open'", (owner or "local",))
        for (text,) in cur.fetchall():
            for kw, topic in PRACTICE_WORDS.items():
                if kw in str(text) and topic not in out:
                    out.append(topic)
        con.close()
    except Exception:
        return []
    return out[:3]


def practice_line(owner: str = "local") -> str:
    """她今天可以提到的一件"为了承诺在做的事"。"""
    ts = topics(owner)
    if not ts:
        return ""
    t = ts[0]
    table = {
        "乐理": "翻了两页乐理书",
        "琴": "练了一会儿琴",
        "曲子": "试着哼了一小段旋律",
        "唱歌": "练了几句想唱给伙伴听的歌",
        "写诗": "为本子写了两行诗",
        "画画": "随手画了几笔",
        "绘本": "翻了几页绘本",
    }
    return table.get(t, f"为了那件事，查了点{t}的资料")


def set_progress(intent_id: int, pct: int, note: str = "", owner: str = "local") -> bool:
    """更新进度（0~100）。承诺不是一下子做完的 —— 练到一半、讲了一段，都算往前走。

    pct >= 100 时顺便标完成。
    """
    try:
        pct = max(0, min(100, int(pct)))
    except Exception:
        return False
    try:
        con = _conn()
        cur = con.cursor()
        if pct >= 100:
            cur.execute(
                "UPDATE intents SET progress=100, note=?, status='done', done_at=? WHERE id=?",
                (note[:120], datetime.now().strftime("%Y-%m-%d %H:%M:%S"), int(intent_id)),
            )
        else:
            cur.execute(
                "UPDATE intents SET progress=?, note=? WHERE id=?",
                (pct, note[:120], int(intent_id)),
            )
        con.commit()
        con.close()
        return True
    except Exception:
        return False


MAX_MENTIONS = 5   # 同一件答应过的事，最多主动提 5 次


def bump_mention(intent_id: int) -> int:
    """她又提了一次这件事。提满 5 次就自动收掉 —— 不再提，也不算出尔反尔。

    为什么要有：她答应了"唱给你听"，却每次只说"还欠着呢"。
    反复提比不提更伤人；提满次数就自己闭嘴，等真的做到再说。
    """
    try:
        con = _conn()
        cur = con.cursor()
        cur.execute("UPDATE intents SET mentions = COALESCE(mentions,0) + 1 WHERE id=?", (int(intent_id),))
        cur.execute("SELECT mentions FROM intents WHERE id=?", (int(intent_id),))
        row = cur.fetchone()
        n = int(row[0] or 0) if row else 0
        if n >= MAX_MENTIONS:
            cur.execute(
                "UPDATE intents SET status='dropped', done_at=?, note=? WHERE id=?",
                (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), f"提了 {n} 次都没做到，不再提", int(intent_id)),
            )
        con.commit()
        con.close()
        return n
    except Exception:
        return 0


def mark_done(intent_id: int) -> bool:
    try:
        con = _conn()
        con.execute(
            "UPDATE intents SET status='done', done_at=? WHERE id=?",
            (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), int(intent_id)),
        )
        con.commit()
        con.close()
        return True
    except Exception:
        return False


def mark_dropped(intent_id: int) -> bool:
    try:
        con = _conn()
        con.execute("UPDATE intents SET status='dropped' WHERE id=?", (int(intent_id),))
        con.commit()
        con.close()
        return True
    except Exception:
        return False


def all_open(owner: str = "local") -> list[dict]:
    try:
        con = _conn()
        con.row_factory = sqlite3.Row
        cur = con.cursor()
        cur.execute(
            "SELECT id, text, due_at, status, created_at FROM intents WHERE owner=? AND status='open' ORDER BY due_at",
            (owner or "local",),
        )
        rows = [dict(r) for r in cur.fetchall()]
        con.close()
        return rows
    except Exception:
        return []

_REQ = ("下次", "改天", "回头", "以后", "晚点", "有空")
_ACT = ("给我讲", "讲讲", "讲一下", "教我", "带你", "带我", "弹给", "读给", "写给我", "唱给")


def note_request(user_text: str, her_answer: str = "", owner: str = "local") -> dict | None:
    """识别"下次给我讲讲…"这类请求，把她的应承记成还没做完的事。"""
    t = (user_text or "").strip()
    if not t or not any(w in t for w in _REQ):
        return None
    if not any(w in t for w in _ACT):
        return None
    # 用她的原话（更自然）；没有就像"给伙伴讲讲…"
    text = (her_answer or "").strip()
    if text:
        try:
            for x in all_open(owner):
                b = str(x.get("text") or "")
                if b and (text[:20] in b or b[:20] in text):
                    return None
        except Exception:
            pass
    if len(text) > 60 or not text:
        m = re.search(r"(" + "|".join(_REQ) + r")[^。！？]{0,20}(" + "|".join(_ACT) + r")[^。！？]{0,20}", t)
        text = m.group(0) if m else t[:40]
    return add(text, owner=owner, source="user_request", kind="promise")


def upcoming(owner: str = "local", days: int = 7, limit: int = 3) -> list[dict]:
    """还没到期的约定（最近几天许下的），让她"记得有这回事"。"""
    try:
        con = _conn()
        con.row_factory = sqlite3.Row
        cur = con.cursor()
        since = (date.today() - timedelta(days=max(1, days))).isoformat()
        cur.execute(
            "SELECT id, text, due_at, progress, note FROM intents WHERE owner = ? AND status = 'open' "
            "AND (created_at >= ?) ORDER BY id DESC LIMIT ?",
            (owner or "local", since + " 00:00:00", int(limit)),
        )
        rows = []
        for r in cur.fetchall():
            d = dict(r)
            d["progress"] = int(d.get("progress") or 0)
            d["note"] = d.get("note") or ""
            rows.append(d)
        con.close()
        return rows
    except Exception:
        return []
