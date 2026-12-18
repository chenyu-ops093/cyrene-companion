"""承诺台账 v2：区分"欠着的事"和"要等条件的事"，并且会过期。

v1 的问题（实测）
    她说「记得呀，人家答应过你——等人家读完了，再慢慢讲给你听♪」
    → 整句被当成一条承诺存下来，每轮都进 <promises>，标着"提过 4 次"；
    → 但"读完书"这个条件永远不满足，于是永远欠着、永远提。
    这不是"提醒不够"，是**承诺没有生命周期**。

v2 规则
    · kind=once        普通承诺：说了就该做，7 天没做 → 提示"要么讲要么算了"，14 天自动作废
    · kind=conditional 有条件的（等读完/等有空/等下次…）：**不算欠账**，
                       不进每轮的 <promises>，最多每 3 天提一次；
                       条件达成（读完了）才变成"可以讲了"
    · 存文本时先剥掉"记得呀、人家答应过你"这种应答外壳，只留"要做什么"
"""

from __future__ import annotations

import re
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path

import config

DB = Path(config.SESSION_DB)
THRESHOLD = 0.87
MAX_OPEN = 6
ONCE_STALE_DAYS = 7
ONCE_EXPIRE_DAYS = 14
COND_SHOW_DAYS = 3

_PROMISE_RE = re.compile(r"(答应(过)?(给)?你|欠你|等会儿|等会|下次|回头|待会儿|改天)")
_TOPIC_RE = re.compile(r"(讲|说|聊|告诉)[^，。！？]{0,12}?(事|故事|那个|什么)")
# 带条件的：等…再…
_COND_RE = re.compile(r"(等|等到)[^，。！？]{0,14}(再|才)")
_COND_WORDS = ("读完", "看完", "忙完", "有空", "有空了", "学会", "练好", "想好", "找到")

# 应答外壳 / 语气尾巴
_SHELL_RE = re.compile(
    r"^(记得呀|记得|嗯|好呀|好|当然|当然呀)[，,、]?\s*"
    r"(人家)?(答应过你|答应你|答应过)?[—\-–~～♪，,。 ]*"
)
_TAIL_RE = re.compile(r"[♪~～ ]+$")

_LEAD_RE = re.compile(r"(等会儿|等会|待会儿|改天|下次|回头|答应(过)?(你)?|欠你|给你|人家|我)")
_VERB_RE = re.compile(r"(讲讲|讲|说说|说|聊聊|聊|告诉你|告诉)")
_TAIL2_RE = re.compile(r"呀|呢|吧|哦|啦|嘛|[。！？，、,.!?~～♪ ]")

# 结账句：这些是“收尾/还清”，不是新承诺（2026-12-14 加的，防止“讲完了”被记成新账）
_SETTLE_WORDS = ("讲完了", "不算欠", "还清了", "这就还上", "讲好啦", "清了账")

# 「欠你一件事 / 有件事要讲 / 慢慢讲给你听」——没有具体宾语，是空头支票。
# 2026-12-14：她凭空说了句「人家还欠你一件事呢」，被记成 #833，之后就一直欠着。
_CONCRETE = ("小时候", "童年", "神谕", "牌", "书", "故事", "歌", "琴", "海", "秋千",
             "梦", "旅行", "那回", "那次", "第几章", "哀丽秘榭", "德谬歌", "白厄")
_VAGUE_RE = re.compile(r"(一件事|那件事|这件事|有件事|慢慢讲给你听|慢慢同你讲)")


def _conn() -> sqlite3.Connection:
    con = sqlite3.connect(str(DB), timeout=5)
    con.execute(
        """CREATE TABLE IF NOT EXISTS promises (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               owner TEXT NOT NULL,
               text TEXT NOT NULL,
               topic TEXT,
               embedding BLOB,
               status TEXT NOT NULL DEFAULT 'open',
               mentions INTEGER NOT NULL DEFAULT 1,
               created_at TEXT NOT NULL,
               last_mentioned TEXT,
               settled_at TEXT
           )"""
    )
    # v2 新增列（老库平滑升级）
    cols = {r[1] for r in con.execute("PRAGMA table_info(promises)")}
    for name, ddl in (
        ("kind", "TEXT DEFAULT 'once'"),
        ("condition", "TEXT"),
        ("due_at", "TEXT"),
        ("last_shown", "TEXT"),
    ):
        if name not in cols:
            con.execute(f"ALTER TABLE promises ADD COLUMN {name} {ddl}")
    con.commit()
    return con


def detect(text: str) -> bool:
    t = text or ""
    if not _PROMISE_RE.search(t):
        return False
    # 结账句不是新承诺：她说“讲完了/不算欠/还清了…”是收尾，不是又欠一笔
    if any(w in t for w in _SETTLE_WORDS):
        return False
    # 空头支票：只说了「一件事」，没说是什么事（2026-12-14：她凭空说"还欠你一件事"）
    if _VAGUE_RE.search(t) and not any(w in t for w in _CONCRETE):
        return False
    return bool(_TOPIC_RE.search(t)) or "讲" in t or "故事" in t or "唱" in t


def topic_core(text: str) -> str:
    t = _LEAD_RE.sub("", text or "")
    t = _VERB_RE.sub("", t)
    t = _TAIL2_RE.sub("", t)
    return t.strip("的个一场") or (text or "").strip()[:20]


def _lcs(a: str, b: str) -> int:
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    best = 0
    for ca in a:
        cur = [0] * (len(b) + 1)
        for j, cb in enumerate(b, 1):
            if ca == cb:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best


def _same_promise(text_a: str, text_b: str) -> tuple[bool, float]:
    import semantic

    ca, cb = topic_core(text_a), topic_core(text_b)
    # 无向量时也能认出同一件讲述约定。只比较完整主题，不降低其他承诺的匹配阈值。
    a = re.fullmatch(r"(.{2,})的(?:故事|事)", ca)
    b = re.fullmatch(r"(.{2,})的(?:故事|事)", cb)
    if a and b and a[1] == b[1]:
        return True, 1.0
    s = semantic.cosine(semantic.vec(ca), semantic.vec(cb))
    if s >= 0.75:
        return True, s
    if _lcs(ca, cb) >= 5 and min(len(ca), len(cb)) <= 12:
        return True, max(s, 0.75)
    return False, s


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


def _days_since(ts: str) -> float:
    try:
        t = datetime.strptime(str(ts)[:16], "%Y-%m-%d %H:%M")
        return (datetime.now() - t).total_seconds() / 86400
    except Exception:
        return 0.0


def clean_promise_text(text: str) -> tuple[str, str, str | None]:
    """返回 (要做什么, kind, condition)。

    例：「记得呀，人家答应过你——等人家读完了，再慢慢讲给你听♪」
        → ("讲书里那段给你听", "conditional", "读完书")
    """
    t = _SHELL_RE.sub("", str(text or "").strip())
    t = _TAIL_RE.sub("", t).strip()
    cond = None
    kind = "once"
    if _COND_RE.search(t) or any(w in t for w in _COND_WORDS):
        kind = "conditional"
        m = re.search(r"等[^，。！？]{0,14}", t)
        cond = (m.group(0) if m else "").strip()
        for w in _COND_WORDS:
            if w in t:
                cond = cond or w
                break
        # "等人家读完了，再慢慢讲给你听" → "讲书里那段给你听"
        t = re.sub(r"等[^，。！？]{0,16}(再)?(慢慢)?", "", t)
        t = re.sub(r"^(就|再)?(慢慢)?", "", t).strip("，,。 ")
        if "书" in (cond or "") or "读" in (cond or ""):
            t = "讲书里那段给你听"
    return (t.strip()[:160] or str(text)[:160]), kind, cond


def add(owner: str, text: str) -> dict:
    import semantic

    owner = str(owner or "local")
    raw = str(text or "").strip()
    if not raw:
        return {"ok": False, "reason": "empty"}
    # 结账句不立新账
    if any(w in raw for w in _SETTLE_WORDS):
        return {"ok": True, "skipped": True, "reason": "结账句不是新承诺"}
    # 空头支票不立账
    if _VAGUE_RE.search(raw) and not any(w in raw for w in _CONCRETE):
        return {"ok": True, "skipped": True, "reason": "没说是哪件事，不立账"}
    clean, kind, cond = clean_promise_text(raw)
    # 承诺必须是短句：超过 50 字的是她一段叙事/感慨，不是"欠你的事"
    # （2026-12-11 实测被存进去过整段"秋千上那句讲完…"）
    if len(clean) > 40 or "——" in clean or "：" in clean:
        # 长句 / 带破折号或冒号的，是她的一段叙事或感慨，不是"欠你的事"
        return {"ok": True, "skipped": True, "reason": "不是承诺（太长或像叙事）"}
    # 「读完书再讲」这类不记成欠账：读书是日常，不该变成永远还不清的债
    if kind == "conditional" and cond and ("读" in cond or "书" in cond):
        return {"ok": True, "skipped": True, "reason": "读书类条件承诺不记账", "text": clean}
    v = semantic.vec(clean)
    con = _conn()
    try:
        rows = con.execute(
            "SELECT id, text, mentions, embedding FROM promises WHERE owner=? AND status='open'",
            (owner,),
        ).fetchall()
        best_id, best_s = None, 0.0
        for rid, rtext, mentions, emb in rows:
            same, s = _same_promise(clean, rtext)
            if same and s > best_s:
                best_id, best_s = rid, s
        if best_id is not None and best_s > 0:
            con.execute(
                "UPDATE promises SET mentions=mentions+1, last_mentioned=? WHERE id=?",
                (_now(), best_id),
            )
            con.commit()
            return {"ok": True, "merged": True, "id": best_id, "score": round(best_s, 3)}
        due = (datetime.now() + timedelta(days=ONCE_EXPIRE_DAYS)).strftime("%Y-%m-%d")
        cur = con.execute(
            "INSERT INTO promises(owner, text, topic, embedding, status, mentions, created_at, "
            "last_mentioned, kind, condition, due_at) VALUES(?,?,?,?, 'open', 1, ?, ?, ?, ?, ?)",
            (owner, clean[:300], topic_core(clean)[:60], _pack(v), _now(), _now(), kind, cond, due),
        )
        con.commit()
        return {"ok": True, "merged": False, "id": cur.lastrowid, "kind": kind, "condition": cond}
    finally:
        con.close()


def _pack(v: list[float] | None) -> bytes | None:
    if not v:
        return None
    import array

    return array.array("f", v).tobytes()


def _unpack(b: bytes | None) -> list[float] | None:
    if not b:
        return None
    import array

    a = array.array("f")
    a.frombytes(b)
    return list(a)


def open_list(owner: str, limit: int = MAX_OPEN) -> list[dict]:
    con = _conn()
    try:
        rows = con.execute(
            "SELECT id, text, mentions, created_at, kind, condition FROM promises "
            "WHERE owner=? AND status='open' ORDER BY id DESC LIMIT ?",
            (str(owner or "local"), limit),
        ).fetchall()
        return [
            {"id": r[0], "text": r[1], "mentions": r[2], "created_at": r[3],
             "kind": r[4] or "once", "condition": r[5]}
            for r in rows
        ]
    finally:
        con.close()


def settle(owner: str, idx: int | None = None, keyword: str | None = None,
           status: str = "settled") -> int:
    import semantic

    owner = str(owner or "local")
    con = _conn()
    try:
        rows = con.execute(
            "SELECT id, text, embedding FROM promises WHERE owner=? AND status='open'",
            (owner,),
        ).fetchall()
        n = 0
        for rid, rtext, emb in rows:
            hit = False
            if idx is not None and rid == idx:
                hit = True
            elif keyword:
                if keyword in rtext:
                    hit = True
                else:
                    q = semantic.vec(keyword)
                    hit = semantic.cosine(q, _unpack(emb)) >= THRESHOLD if emb else False
            if hit:
                con.execute(
                    "UPDATE promises SET status=?, settled_at=? WHERE id=?", (status, _now(), rid)
                )
                n += 1
        con.commit()
        return n
    finally:
        con.close()


def _book_finished() -> str:
    """当前这本书读完了吗？读完返回书名。"""
    try:
        import bookshelf

        b = bookshelf.current_book()
        if not b:
            return ""
        done = int(b.get("done") or 0)
        total = int(b.get("total") or b.get("chapters") or 0)
        if total and done >= total:
            return str(b.get("title") or "")
    except Exception:
        pass
    return ""


def _kind_of(text: str) -> str:
    """同一类承诺只提醒一次（讲的事、唱的歌、要去的地方…）。"""
    t = str(text or "")
    if any(w in t for w in ("讲", "说", "聊", "故事")):
        return "讲"
    if "唱" in t:
        return "唱"
    if any(w in t for w in ("去", "带我", "带你", "一起")):
        return "去"
    if any(w in t for w in ("给你", "做", "写", "画", "留")):
        return "给"
    return "其他"


def hint(owner: str) -> str:
    owner = str(owner or "local")
    items = open_list(owner, limit=10)
    if not items:
        return ""

    book_done = _book_finished()
    debts: list[str] = []
    waits: list[str] = []

    for it in items:
        age = _days_since(it["created_at"])
        if it["kind"] == "conditional":
            cond = it.get("condition") or "等条件"
            if ("读" in cond or "书" in cond) and book_done:
                debts.append(f"{it['text']}（《{book_done}》已经读完了，可以讲了）")
                settle(owner, idx=it["id"])
                continue
            if age >= ONCE_EXPIRE_DAYS:
                settle(owner, idx=it["id"], status="lapsed")
                continue
            waits.append(f"{it['text']}（在等：{cond}，别催自己）")
            continue
        if age >= ONCE_EXPIRE_DAYS:
            settle(owner, idx=it["id"], status="lapsed")
            continue
        if age >= ONCE_STALE_DAYS:
            debts.append(
                f"{it['text']}（已经拖了 {int(age)} 天：这一轮就讲，"
                f"或者说「算了不讲了」，别再答应一次）"
            )
        elif it["mentions"] >= 3:
            debts.append(f"{it['text']}（说过好几次了：这一轮就讲，或者说算了）")
        else:
            debts.append(it["text"])

    # 同一类（讲/唱/去/给）只留一条 —— 她容易把同一件事换个说法反复提
    _seen_kind: set[str] = set()
    _uniq: list[str] = []
    for x in debts:
        k = _kind_of(x)
        if k in _seen_kind:
            continue
        _seen_kind.add(k)
        _uniq.append(x)

    lines = []
    if _uniq:
        lines += [
            "【你还欠着的事】（挑一件，别每轮都提；**同一类只说一次**，"
            "别把同一件事换个说法再提一遍）"
        ] + [f"- {x}" for x in _uniq[:3]]
    if waits:
        _wk: set[str] = set()
        _wu: list[str] = []
        for x in waits:
            k = _kind_of(x)
            if k in _wk:
                continue
            _wk.add(k)
            _wu.append(x)
        lines += ["【在等条件的（不算欠账，别当话题提）】"] + [f"- {x}" for x in _wu[:2]]
    if not lines:
        return ""
    tail = "（讲过的那些别再提了；说「算了」也算还清）"
    return "\n<promises>\n" + "\n".join(lines) + "\n" + tail + "\n</promises>\n"


# 他"开口要"的样子：请求标记 + 一个动作
_REQUEST_MARK = re.compile(
    r"(给我|帮我|替你|替你|陪我|教我|念给|讲给|唱给|读给|说个|讲个|来个|来一首|再来一遍"
    r"|能不能|可不可以|要不要|可以吗|能吗)"
)
_REQUEST_ACT = re.compile(r"(讲|说|唱|念|读|聊|写|画|教|带|陪|做)")


def _is_request(text: str) -> bool:
    """他这一句是不是在向她要东西（讲/唱/念/陪我…）。"""
    t = str(text or "")
    return bool(_REQUEST_MARK.search(t) and _REQUEST_ACT.search(t))


def post_turn(owner: str, reply: str, task: str = "") -> None:
    """只有他开口要了，才把她答应下来的话记成欠账。

    task 是他这一轮的原话：没有"请求"就不记账——她单方面说"人家答应给你讲"
    不算欠他的（2026-12-14 定的）。
    """
    try:
        r = (reply or "").strip()
        if not r:
            return
        if not _is_request(task):
            return
        if detect(r):
            _sent = [s for s in re.split(r"(?<=[。！？~♪])", r) if s.strip()]
            _pick = next((s for s in _sent if detect(s) and len(s) <= 80), None)
            if _pick:
                add(owner, _pick.strip())
    except Exception:
        pass

def migrate_settle_lines() -> int:
    """一次性迁移：把 status='open' 且 text 命中结账句的旧账，改成 lapsed。

    返回改了几条。老库里“讲完了”这种收尾句曾被误记成新账，这里一次性结清。
    """
    con = _conn()
    try:
        rows = con.execute("SELECT id, text FROM promises WHERE status='open'").fetchall()
        changed = 0
        today = time.strftime("%Y-%m-%d")
        for rid, ptext in rows:
            if any(w in (ptext or "") for w in _SETTLE_WORDS):
                con.execute(
                    "UPDATE promises SET status='lapsed', settled_at=? WHERE id=?",
                    (today, rid),
                )
                changed += 1
        con.commit()
        return changed
    finally:
        con.close()


if __name__ == "__main__":
    n = migrate_settle_lines()
    print(f"结账句迁移完成：{n} 条旧账已标为 lapsed")
