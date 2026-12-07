"""承诺台账：她答应过什么、讲没讲、还欠着哪些。

为什么要有
    heavy_lines 里存着她以前说过的话，里面有 10 条是"等会儿给你讲讲小时候的事"。
    这些句子每次被注入提示词，她就当自己还欠着——于是又说一遍"等会儿讲"，
    而那件事其实早就讲过了（数据库里能查到 1 条真讲了的）。
    没有台账 = 永远欠着。这个模块就是那本账。

一致性
    · 新承诺进账前先跟 open 的做语义比对，≥0.87 视为同一件事 → 不新增，只 +1
    · 讲过的标 settled，之后 hint 里不再出现，还会明确写"别再提"
    · 存 sqlite（跟着 sessions.db 走），向量也存一份，省得每次重算

对外
    add(owner, text) -> dict         记一条承诺（自动合并相似）
    open_list(owner, limit=6)        还欠着的
    settle(owner, idx=None, keyword=None)   标成已兑现
    hint(owner) -> str               塞进提示词的一段
    detect(text) -> bool             这句话像不像承诺
    post_turn(owner, reply)          每轮回复后调用：记承诺 / 结掉已讲的
"""

from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path

import config

DB = Path(config.SESSION_DB)
THRESHOLD = 0.87
MAX_OPEN = 6

# 像承诺的句子
_PROMISE_RE = re.compile(r"(答应(过)?你|欠你|等会儿|等会|下次|回头|待会儿|改天)")
_TOPIC_RE = re.compile(r"(讲|说|聊|告诉)[^，。！？]{0,12}?(事|故事|那个|什么)")


# ── 话题核心：剥掉"等会儿/欠你/答应/给你"这类外壳再比 ──────────────
# 直接比整句时，"等会儿给你讲讲小时候的事" 和 "欠你一场小时候的故事"
# 只有 0.752（阈值 0.87 就漏了）；剥掉外壳后是 0.885，能合上。
_LEAD_RE = re.compile(r"(等会儿|等会|待会儿|改天|下次|回头|答应(过)?(你)?|欠你|给你|人家|我)")
_VERB_RE = re.compile(r"(讲讲|讲|说说|说|聊聊|聊|告诉你|告诉)")
_TAIL_RE = re.compile(r"呀|呢|吧|哦|啦|嘛|[。！？，、,.!?~～♪ ]")


def topic_core(text: str) -> str:
    """把一句话剥成"要讲的那件事"。"""
    t = _LEAD_RE.sub("", text or "")
    t = _VERB_RE.sub("", t)
    t = _TAIL_RE.sub("", t)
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
    """两条是不是同一件事。（文本→核心→向量比；再给一条"关键词被包含"的兜底）"""
    import semantic

    ca, cb = topic_core(text_a), topic_core(text_b)
    s = semantic.cosine(semantic.vec(ca), semantic.vec(cb))
    if s >= 0.75:
        return True, s
    # "翻神谕牌那回" ⊂ "小时候翻神谕牌的事"：核心有 5 个字连着一样也算同一件
    if _lcs(ca, cb) >= 5 and min(len(ca), len(cb)) <= 12:
        return True, max(s, 0.75)
    return False, s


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
    con.commit()
    return con


def detect(text: str) -> bool:
    """这句像不像一个承诺。"""
    t = text or ""
    if not _PROMISE_RE.search(t):
        return False
    return bool(_TOPIC_RE.search(t)) or "讲" in t or "故事" in t


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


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


def add(owner: str, text: str) -> dict:
    """记一条承诺。相似的就并进已有的那条。"""
    import semantic

    owner = str(owner or "local")
    text = (text or "").strip()
    if not text:
        return {"ok": False, "reason": "empty"}
    v = semantic.vec(text)
    con = _conn()
    try:
        rows = con.execute(
            "SELECT id, text, mentions, embedding FROM promises WHERE owner=? AND status='open'",
            (owner,),
        ).fetchall()
        best_id, best_s = None, 0.0
        for rid, rtext, mentions, emb in rows:
            same, s = _same_promise(text, rtext)
            if same and s > best_s:
                best_id, best_s = rid, s
        if best_id is not None and best_s > 0:
            con.execute(
                "UPDATE promises SET mentions=mentions+1, last_mentioned=? WHERE id=?",
                (_now(), best_id),
            )
            con.commit()
            return {"ok": True, "merged": True, "id": best_id, "score": round(best_s, 3)}
        cur = con.execute(
            "INSERT INTO promises(owner, text, topic, embedding, status, mentions, created_at, last_mentioned) "
            "VALUES(?,?,?,?, 'open', 1, ?, ?)",
            (owner, text[:300], topic_core(text)[:60], _pack(v), _now(), _now()),
        )
        con.commit()
        return {"ok": True, "merged": False, "id": cur.lastrowid}
    finally:
        con.close()


def open_list(owner: str, limit: int = MAX_OPEN) -> list[dict]:
    con = _conn()
    try:
        rows = con.execute(
            "SELECT id, text, mentions, created_at FROM promises "
            "WHERE owner=? AND status='open' ORDER BY id DESC LIMIT ?",
            (str(owner or "local"), limit),
        ).fetchall()
        return [{"id": r[0], "text": r[1], "mentions": r[2], "created_at": r[3]} for r in rows]
    finally:
        con.close()


def settle(owner: str, idx: int | None = None, keyword: str | None = None) -> int:
    """结掉一条（或几条）。返回结掉的条数。"""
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
                    "UPDATE promises SET status='settled', settled_at=? WHERE id=?", (_now(), rid)
                )
                n += 1
        con.commit()
        return n
    finally:
        con.close()


def hint(owner: str) -> str:
    """给提示词的一段：还欠着哪些 + 讲过的别再提。"""
    owner = str(owner or "local")
    items = open_list(owner)
    try:
        con = _conn()
        settled_n = con.execute(
            "SELECT COUNT(*) FROM promises WHERE owner=? AND status='settled'", (owner,)
        ).fetchone()[0]
        con.close()
    except Exception:
        settled_n = 0
    if not items:
        return ""
    lines = ["\n<promises>", "【你还欠着的事】（说过要讲、要做的；挑一件说，别每轮都提）"]
    for it in items:
        if it["mentions"] >= 3:
            star = "（已经说了好几次了——要么这一轮就把它讲了，要么就说「算了不讲了」，别再答应一次）"
        elif it["mentions"] >= 2:
            star = "（已经提过几次了，别再重复）"
        else:
            star = ""
        lines.append(f"- {it['text'][:80]}{star}")
    if settled_n:
        lines.append("（已经讲过的那些不要再提，也别再说「还欠你」——已经还了）")
    lines.append("</promises>\n")
    return "\n".join(lines)


def post_turn(owner: str, reply: str) -> None:
    """每轮回复后：新承诺入库；讲完的结掉。失败静默。"""
    try:
        r = (reply or "").strip()
        if not r:
            return
        if detect(r):
            # 只存"承诺的那一句"：整段存进去会把视频总结、闲聊也当承诺
            # （2026-12-07 实测：一段 15 分钟视频的总结被记成了"欠你的事"）
            import re as _re

            _sent = [s for s in _re.split(r"(?<=[。！？~♪])", r) if s.strip()]
            _pick = next(
                (s for s in _sent if detect(s) and len(s) <= 80),
                None,
            )
            if _pick:
                add(owner, _pick.strip())
        # 真的讲了（够长 + 有叙述标记）→ 结掉最像的那条
        if len(r) >= 90 and any(w in r for w in ("那回", "有一次", "小时候", "那年", "记得")):
            for it in open_list(owner, limit=3):
                import semantic

                if semantic.cosine(semantic.vec(r), semantic.vec(it["text"])) >= 0.72:
                    settle(owner, idx=it["id"])
                    break
    except Exception:
        pass
