"""书里的引文核对：没被歌词库/书摘库收录的「引文」，改说成"大意是"。

背景
    2026-12-14 实测：问她"狐狸那句原句怎么说的"，她先说
    「你要永远为你驯服的东西负责。」——这是她按大意改的，却用「」包成了原话；
    再问一次，她才说"刚才那句负责，是人家自己按大意说的，不是原话"。
    项目里已有的引文守卫（lyric_guard）只在"歌词"场景生效，
    书里的句子、她随手加的引号没人核对。

规则
    回答里出现 6~80 字的引文（「」/“”/" " 三种引号都算）：
      · 在歌词库里 → 留着
      · 在书摘库里（bookshelf 全部已入库章节）→ 留着
      · 是他刚刚说过的话（本轮 task / 历史里 user 的消息）→ 留着
      · 都不是 → 把引文改成 大意是“X”，并把"原话/原句/原文/书里写的是"这类断言降级
        （她其实记不真切，不该把转述说成原文）
      · 已经改过的（前面带"大意是"）不再二次处理 —— 幂等
"""

from __future__ import annotations

import re

# 三种引号都认：中文直角引号、中文弯引号、半角直引号
QUOTE_RE = re.compile(
    r"「(?P<ja>[^」]{6,80})」"
    r"|“(?P<zw>[^”]{6,80})”"
    r'|"(?P<half>[^"\n]{6,80})"'
)

# 已经标注成"大意"的，不再二次包装
_ALREADY = "大意是"

# 她拿不准却说得斩钉截铁的说法（引文没在库里时，一并降级）
_CLAIM_RE = re.compile(
    r"(书名|书里|书上)?(的?原话是|的?原话为|的?原句是|的?原文是|写的是|说的是)"
)


def _norm(text: str) -> str:
    return re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", str(text or "")).lower()


def _lyrics_norms() -> set[str]:
    try:
        import lyric_guard as _lg

        return _lg._lib_lines()
    except Exception:
        return set()


_BOOK_CACHE: dict = {"stamp": None, "text": ""}


def _book_norm() -> str:
    """所有已入库书的正文（去掉标点、小写），用于判断一句是不是原文。"""
    try:
        import bookshelf

        stamp = bookshelf.INDEX_FILE.stat().st_mtime
        text = bookshelf.all_text()
    except Exception:
        return ""
    if _BOOK_CACHE.get("stamp") != stamp:
        _BOOK_CACHE["text"] = _norm(text)
        _BOOK_CACHE["stamp"] = stamp
    return _BOOK_CACHE.get("text") or ""


def _his_words(task: str, history) -> list[str]:
    """他这一轮和以前说过的话（引他的话不算伪造原文）。"""
    out: list[str] = []
    for item in [task] + [
        m.get("content") for m in (history or []) if isinstance(m, dict) and m.get("role") == "user"
    ]:
        k = _norm(item)
        if k:
            out.append(k)
    return out


def _known(key: str, lyrics: set[str], book: str, his: list[str]) -> bool:
    if not key:
        return True
    if key in book:
        return True
    if any(key in line for line in lyrics):
        return True
    return any(key in h for h in his)


def _rewrite_span(text: str, start: int, end: int, quote: str) -> str:
    """把 [start, end) 这一段引文换成 大意是“X”，并收拾周围的口气。"""
    new = text[:start] + f"{_ALREADY}“{quote}”" + text[end:]
    # 「： 大意是」读起来别扭 → 逗号
    new = re.sub(r"[：:]\s*" + _ALREADY, "，" + _ALREADY, new)
    # 她斩钉截铁说"原话/原句/原文"的，既然没核对上，就别说成原话
    new = _CLAIM_RE.sub("大意是", new)
    # 「书里大意是」「大意是，大意是」这类重复顺一顺
    new = re.sub(r"(书里|书上|书中的?)大意是", "大意是", new)
    new = new.replace("大意是，" + _ALREADY, "大意是")
    new = new.replace(_ALREADY + "，" + _ALREADY, _ALREADY)
    new = new.replace(_ALREADY + _ALREADY, _ALREADY)
    return new


def guard(text: str, task: str = "", history=None) -> tuple[str, list[str]]:
    """返回 (改过的文本, 被标成"大意是"的引文列表)。幂等。"""
    t = str(text or "")
    if not t:
        return t, []
    if not QUOTE_RE.search(t):
        return t, []
    lyrics = _lyrics_norms()
    book = _book_norm()
    his = _his_words(task, history)
    changed: list[str] = []

    for _ in range(12):  # 最多处理 12 处引文，防止死循环
        did = False
        for m in QUOTE_RE.finditer(t):
            quote = next(g for g in m.groups() if g is not None)
            key = _norm(quote)
            if not key or _known(key, lyrics, book, his):
                continue
            if _ALREADY in t[max(0, m.start() - 6):m.start()]:
                continue
            t = _rewrite_span(t, m.start(), m.end(), quote)
            changed.append(quote)
            did = True
            break  # 位置变了，重新找
        if not did:
            break
    return t, changed
