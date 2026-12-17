"""引文核对：只处理「声称是某处原话」的引文。

背景（2026-12-14）
    问她"狐狸那句原句怎么说的"，她先说「你要永远为你驯服的东西负责。」——这是她
    按大意改的，却用「」包成了原话；再问一次，她才说"不是原话"。

2026-12-17 复核（P1-G）
    以前只要出现 6~80 字的引号就一律当成"引文"——原创对白（"隔壁那只猫已经欠了
    三回了"）、给东西起的名字、随口强调、角色玩笑，都被改成了"大意是“…”"。
    现在按**局部语境**判断：这句话是不是在声称逐字引用某个真实来源。
      · 有来源词（书里/原文/原话/诗句/歌词/台词/剧本…）→ 当作引文，核对
      · 说/写/唱/念/读 + "的/过" 的第三人称转述（"狐狸说的：「…」"）→ 当作引文
      · 前面是"人家说/我想/编的/梦里" → 是自拟内容，不是引文，不动
      · 没有来源断言，只是引号强调/名字/原创对白 → 不动
    真在歌词库/书摘库/他（user）说过的话里 → 原样留着。
    核对不上的引文：改成 大意是“X”，并在**同一句内**把"原话/原句/原文/写的是"
    之类的断言降级。只改那一个引文所在句，不波及同回复里别的话。

规则（写死在此，便于查）
    · 用户原话只对照 user 消息（history 里 role=user）——不拿助手自己的话佐证
    · 已标过"大意是"的不再二次处理（幂等）
    · 引文只按单段判断（不整轮豁免）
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

# 「这是某处原话」的来源词（局部语境里出现才算）
_SOURCE_WORDS = (
    "书里", "书上", "书中", "原文", "原句", "原话", "原词", "诗里", "诗句", "诗是",
    "古诗", "词里", "歌词", "台词", "剧本", "剧里", "剧中", "小说", "文章里",
    "文中", "课文", "名言", "谚语", "古语", "他说的", "你说过", "他说过",
    "你说的是", "他说的是", "你写过", "他写过", "你说的是", "书上有",
)

# 自拟/想象的标记：出现在引文前的同一句里就不是"引文"
_INVENTED_WORDS = ("编", "梦", "想象", "假装", "杜撰", "自拟", "瞎", "胡诌", "人家想")

# 第三人称转述的动词尾巴：「狐狸说的：」「她念过：」
_ATTR_RE = re.compile(r"(?:说|问|答|写|唱|念|读|背)(?:过)?(?:的)?\s*[:：]?\s*$")
# 主语是代词时多半是叙述里的人物对白（「它说：…」），不当成引用原文
_PRONOUN_SUBJECTS = {"它", "他", "她", "这", "那", "它们", "他们", "她们", "这个", "那个", "人家", "我", "你"}

# 说这话的是她自己 → 是自拟对白，不当引文
_SELF_WORDS = ("人家", "我", "自己")

_SENT_BREAK = "。！？!?\n"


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
    """他这一轮和以前说过的话（只取 role=user，不拿助手的话佐证）。"""
    out: list[str] = []
    for item in [task] + [
        m.get("content")
        for m in (history or [])
        if isinstance(m, dict) and m.get("role") == "user"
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


def _clause_before(text: str, start: int) -> str:
    frag = text[max(0, start - 45):start]
    return re.split(r"[。！？!?\n]", frag)[-1]


def claims_source(text: str, start: int, end: int) -> bool:
    """这一段引文是不是在声称「某处的原话」。"""
    before = _clause_before(text, start)
    after = text[end:end + 16]
    if any(w in before for w in _INVENTED_WORDS):
        return False
    if any(w in before for w in _SOURCE_WORDS):
        return True
    m = _ATTR_RE.search(before)
    if m and not any(w in before for w in _SELF_WORDS):
        sub = re.split(r"[，,、；;：:\s]", before[:m.start()].strip())[-1]
        if sub in _PRONOUN_SUBJECTS:
            return False        # 「它说：…」是叙述里的对白，不是引用原文
        if sub:
            return True
    if any(w in after for w in ("出自", "原文", "原句", "原话")):
        return True
    return False


def _sentence_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    s = start
    while s > 0 and text[s - 1] not in _SENT_BREAK:
        s -= 1
    e = end
    n = len(text)
    while e < n and text[e] not in _SENT_BREAK:
        e += 1
    if e < n and text[e] in "。！？!?":
        e += 1          # 把结尾标点也包进这一句
    return s, e


def _rewrite_span(text: str, start: int, end: int, quote: str) -> str:
    """把引文换成 大意是“X”，并只在**同一句**里收拾口气。"""
    s, e = _sentence_bounds(text, start, end)
    seg = text[s:e]
    a, b = start - s, end - s
    seg = seg[:a] + f"{_ALREADY}“{quote}”" + seg[b:]
    seg = _CLAIM_RE.sub(_ALREADY, seg)
    seg = re.sub(r"(书里|书上|书中的?)" + _ALREADY, _ALREADY, seg)
    seg = re.sub(r"[：:]\s*" + _ALREADY, "，" + _ALREADY, seg)
    seg = seg.replace(_ALREADY + "，" + _ALREADY, _ALREADY)
    seg = seg.replace(_ALREADY + _ALREADY, _ALREADY)
    return text[:s] + seg + text[e:]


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
            if not claims_source(t, m.start(), m.end()):
                continue
            t = _rewrite_span(t, m.start(), m.end(), quote)
            changed.append(quote)
            did = True
            break  # 位置变了，重新找
        if not did:
            break
    return t, changed
