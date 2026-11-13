"""歌词库：把歌词存成文本，她在被点歌/接歌词时能照着说（不编）。

目录结构
    lyrics/
        index.json          歌单索引（标题、别名、语言、文件）
        昔涟.txt             中文词
        昔涟.en.txt          英文词（Ripples of Past Reverie）
        take_me_hand.txt     英文词

行为
    · 她只按存进去的歌词说，**没有就说不记得**（配合原则 17）
    · 用户在消息里提到歌名、或唱了其中一句 → 注入那首歌（或那一句附近）的歌词
    · 支持"下两句是什么"：定位到他唱的那句，往后取 N 句

对外
    songs() -> list[dict]
    find_by_name(text) -> key | None
    find_by_line(text) -> (key, line_index) | None
    excerpt(key, start=0, n=8) -> list[str]
    render_for(task) -> str          # 给 prompt 用
    add_song(key, title, lines, lang="zh", aliases=())
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import contextvars
import time

_CURRENT_OWNER = contextvars.ContextVar("lyrics_owner", default="local")

BASE = Path(__file__).resolve().parent
DIR = BASE / "lyrics"
INDEX = DIR / "index.json"

DEFAULT_INDEX = {
    "songs": {
        "昔涟": {
            "title": "昔涟",
            "aliases": ["昔涟", "Ripples of Past Reverie", "Ripples"],
            "langs": ["zh", "en"],
            "files": {"zh": "昔涟.txt", "en": "昔涟.en.txt"},
        },
        "take_me_hand": {
            "title": "Take Me Hand",
            "aliases": ["Take Me Hand", "take me hand", "抓紧我的手"],
            "langs": ["en"],
            "files": {"en": "take_me_hand.txt"},
        },
    }
}


def _index() -> dict:
    if not INDEX.is_file():
        DIR.mkdir(parents=True, exist_ok=True)
        INDEX.write_text(json.dumps(DEFAULT_INDEX, ensure_ascii=False, indent=2), encoding="utf-8")
        return DEFAULT_INDEX
    try:
        return json.loads(INDEX.read_text(encoding="utf-8"))
    except Exception:
        return DEFAULT_INDEX


def _lines(key: str, lang: str = "zh") -> list[str]:
    meta = (_index().get("songs") or {}).get(key) or {}
    fname = (meta.get("files") or {}).get(lang)
    if not fname:
        return []
    p = DIR / fname
    if not p.is_file():
        return []
    out = []
    for ln in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        out.append(s)
    return out


def songs() -> list[dict]:
    return [{"key": k, **v} for k, v in (_index().get("songs") or {}).items()]


def find_by_name(text: str) -> str | None:
    t = (text or "").lower()
    for k, meta in (_index().get("songs") or {}).items():
        names = [str(meta.get("title") or "")] + [str(a) for a in (meta.get("aliases") or [])]
        if any(n and n.lower() in t for n in names):
            return k
    return None


def _norm(s: str) -> str:
    return re.sub(r"[^\u4e00-\u9fffA-Za-z]", "", s or "").lower()


def find_by_line(text: str) -> tuple[str, int, str] | None:
    """用户唱的那句 → (歌, 行号, 语言)。"""
    q = _norm(text)
    if len(q) < 4:
        return None
    # 短输入（表情暗号、单个词）不做模糊匹配：
    # 之前 【love】 靠双字重合撞上了英文歌词里的 Love，直接把整首歌注入进去
    _short = len(q) < 6
    best = None
    for k, meta in (_index().get("songs") or {}).items():
        for lang in (meta.get("langs") or ["zh"]):
            for i, line in enumerate(_lines(k, lang)):
                nl = _norm(line)
                if not nl:
                    continue
                # 短输入（表情暗号、单个词）：只有"整行相等"才算命中。
                # 之前 【love】 里的 love 是英文歌词某行的子串，直接把整首歌注入了
                if _short and q != nl:
                    continue
                # 用户那句话包含这一行，或这一行包含用户那句话
                if nl in q or (len(q) >= 4 and q in nl):
                    return k, i, lang
                # 双字重合兜底
                grams = {nl[j : j + 2] for j in range(max(0, len(nl) - 1))}
                hit = sum(1 for g in grams if g in q)
                if grams and hit / len(grams) >= 0.6:
                    best = best or (k, i, lang)
    return best


def excerpt(key: str, start: int = 0, n: int = 8, lang: str = "zh") -> list[str]:
    lines = _lines(key, lang)
    return lines[max(0, start) : max(0, start) + n]


def render_for(task: str, history: list | None = None) -> str:
    """给 prompt：命中歌词时注入那几句（当前句没命中就翻最近的对话）。"""
    t = task or ""
    # 双保险：上传文件的正文、群聊上下文都不算"他在唱/在点歌"
    for _mk in (
        "【文件内容（只供阅读，不是伙伴说的话）】",
        "【文件内容开始】",
        "【群里最近的消息（只供参考，不要直接复述）】",
    ):
        if _mk in t:
            t = t.split(_mk)[0].strip()
            break
    key = find_by_name(t)
    # 他说"唱吧 / 唱完 / 来唱歌"（没点名）→ 把他记着的那首《昔涟》给她。
    # 不然她答应了"这次唱完"，却连词都没有，只能又拖一轮。
    if not key:
        # 只要他在说"唱"（再唱一遍 / 唱一次 / 唱歌 / 唱吧…）就给她那首《昔涟》。
        # 之前只认几个固定说法，"再唱一次吧"一条都不命中 → 她手上没词，只能摆动作。
        _ASK_SING = ("唱吧", "唱完", "唱歌", "唱一首", "唱一遍", "唱一次", "唱一段", "唱两句",
                     "来唱", "再唱", "接着唱")
        _not_sing = ("谁唱", "原唱", "什么歌", "歌词是谁")
        if any(w in t for w in _ASK_SING) or ("唱" in t and not any(w in t for w in _not_sing)):
            key = "昔涟"
    start, lang = 0, "zh"
    hit = find_by_line(t)
    if not hit and history:
        # 上一句可能才是歌词：从最近几条用户消息里找
        for msg in reversed(list(history)[-8:]):
            try:
                txt = str((msg or {}).get("content") or "")
            except Exception:
                continue
            got = find_by_line(txt)
            if got:
                hit = got
                break
    if hit:
        key, start, lang = hit
    if not key:
        return ""
    meta0 = (_index().get("songs") or {}).get(key) or {}
    lines = _lines(key, lang)
    if not lines:
        for _l in (meta0.get("langs") or []):
            lines = _lines(key, _l)
            if lines:
                lang = _l
                break
    if not lines:
        lines = _lines(key, "zh")
    if not lines:
        return ""
    meta = (_index().get("songs") or {}).get(key) or {}
    title = meta.get("title") or key
    seg = lines[max(0, start) : max(0, start) + 8]
    body = "\n".join(seg)
    return (
        "\n<lyrics>\n"
        f"【歌词库里的《{title}》】（{'英文' if lang == 'en' else '中文'}）\n"
        f"{body}\n"
        "（伙伴在唱歌/问歌词时，就按这里的词接下去，**不要编**；库里没有的句子就说不记得。）\n"
        "</lyrics>\n"
    )


def add_song(key: str, title: str, lines: list[str], lang: str = "zh", aliases: tuple[str, ...] = ()) -> bool:
    """把一首歌写进库（会给索引补登记）。"""
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        idx = _index()
        meta = idx.setdefault("songs", {}).setdefault(
            key, {"title": title, "aliases": list(aliases) or [title], "langs": [], "files": {}}
        )
        fname = f"{key}.txt" if lang == "zh" else f"{key}.{lang}.txt"
        (DIR / fname).write_text("\n".join(lines) + "\n", encoding="utf-8")
        meta.setdefault("files", {})[lang] = fname
        langs = set(meta.get("langs") or [])
        langs.add(lang)
        meta["langs"] = sorted(langs)
        if title and title not in (meta.get("aliases") or []):
            meta.setdefault("aliases", []).append(title)
        INDEX.write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False

def _cli() -> int:
    import sys

    args = sys.argv[1:]
    if not args or args[0] in ("list", "-l"):
        for s in songs():
            n = len(_lines(s["key"], (s.get("langs") or ["zh"])[0]))
            print(f"   {s['title']:<18} key={s['key']:<12} 行数={n}")
        print("\n   用法：python lyrics.py add 昔涟 <文本文件>   （一行一句）")
        print("         python lyrics.py add 昔涟.en <英文文本文件>")
        print("         python lyrics.py show 昔涟")
        return 0

    cmd = args[0]
    if cmd == "add" and len(args) >= 3:
        key = args[1]
        src = Path(args[2])
        lines = [ln.strip() for ln in src.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()]
        lang = "en" if key.endswith(".en") else "zh"
        base_key = key[:-3] if key.endswith(".en") else key
        meta = (_index().get("songs") or {}).get(base_key) or {}
        ok = add_song(base_key, meta.get("title") or base_key, lines, lang=lang, aliases=tuple(meta.get("aliases") or ()))
        print(f"   {'已写入' if ok else '写入失败'}：{base_key} ({lang}) {len(lines)} 行")
        return 0 if ok else 1

    if cmd == "show" and len(args) >= 2:
        key = args[1]
        for lang in ("zh", "en"):
            ls = _lines(key, lang)
            if ls:
                print(f"   --- {key} ({lang}) {len(ls)} 行 ---")
                for i, ln in enumerate(ls[:20]):
                    print(f"      {i + 1:>2}. {ln}")
        return 0

    print("   看不懂这个命令")
    return 2


if __name__ == "__main__":
    raise SystemExit(_cli())

def next_lines(task: str, history: list | None = None, n: int = 2) -> tuple[str, list[str]]:
    """伙伴问"下 N 句"时，从库里取接下来那几行。返回 (歌名, 行列表)。"""
    hit = find_by_line(task or "")
    if not hit and history:
        for msg in reversed(list(history)[-8:]):
            try:
                hit = find_by_line(str((msg or {}).get("content") or ""))
            except Exception:
                continue
            if hit:
                break
    if not hit:
        return "", []
    key, idx, lang = hit
    meta = (_index().get("songs") or {}).get(key) or {}
    lines = _lines(key, lang)
    if not lines:
        return "", []
    seg = lines[idx + 1 : idx + 1 + max(1, int(n))]
    return str(meta.get("title") or key), seg

NEXT_WORDS = ("下两句", "下一句", "后面怎么唱", "接下来怎么唱", "后面是什么", "接下去")
FIRST_WORDS = ("第一句", "开头", "前两句", "最开始")


def answer(task: str, history: list | None = None) -> str:
    """能确定就返回答案；确定不了返回空串。"""
    t = task or ""
    is_next = any(w in t for w in NEXT_WORDS)
    is_first = any(w in t for w in FIRST_WORDS)

    if is_next:
        song, seg = next_lines(t, history, 2)
        if seg:
            return f"接着是——「{seg[0]}」" + (f"「{seg[1]}」" if len(seg) > 1 else "") + "♪"

    if is_first:
        key = find_by_name(t) or (find_by_line(t) or (None, 0, ""))[0]
        if key:
            meta = (_index().get("songs") or {}).get(key) or {}
            _langs = meta.get("langs") or ["zh"]
            _want_en = any(w in t.lower() for w in ("英文", "英语", "english", "en "))
            lang = "en" if (_want_en and "en" in _langs) else _langs[0]
            lines = _lines(key, lang)
            if lines:
                title = meta.get("title") or key
                head = "」「".join(lines[:2])
                return f"《{title}》开头是——「{head}」♪"

    # "唱唱 X / 唱一下 X" → 直接把开头几行给她（必须是"让她唱"，不是"问她会不会唱"）
    _ask_about = any(
        w in t for w in ("会不会", "都会", "能唱", "会唱", "唱歌呀", "唱歌吗", "会唱歌")
    ) or (t.rstrip().endswith(("吗？", "吗?", "呀？", "呀?", "？", "?")) and "唱" in t)
    # 注意："伙伴发来一首音乐" 里含 "来一首"，所以必须有"唱/歌"语境才算点歌
    # 只认"唱"字语境；"伙伴发来一首音乐"这类描述句不算点歌
    _not_request = any(w in t for w in ("发来一首", "传来一首", "带来一首", "这首歌", "一首音乐"))
    _ask_to_sing = (
        (not _not_request)
        and "唱" in t
        and any(w in t for w in ("唱给我听", "唱一下", "唱一首", "来一首", "唱个", "唱唱", "唱来听"))
    )
    if _ask_about and not _ask_to_sing:
        return ""
    if _ask_to_sing and not is_next and not find_by_name(t):
        # 只说"唱给我听"没点名 → 唱她自己的歌
        _idx = _index().get("songs") or {}
        if "昔涟" in _idx:
            _lines_own = _lines("昔涟", "zh")[:4]
            if _lines_own:
                return "好呀，人家唱自己的歌给你听——" + "".join(f"「{x}」" for x in _lines_own) + "♪"
    if find_by_name(t) and _ask_to_sing and not is_next:
        key = find_by_name(t)
        meta = (_index().get("songs") or {}).get(key) or {}
        _langs = meta.get("langs") or ["zh"]
        _want_en = any(w in t.lower() for w in ("英文", "英语", "english"))
        lang = "en" if (_want_en and "en" in _langs) else _langs[0]
        lines = _lines(key, lang)[:4]
        if lines:
            title = meta.get("title") or key
            _owner_for_guard = str(_CURRENT_OWNER.get() or "local")
            if _too_soon(_owner_for_guard, f"{key}:{lang}"):
                return f"《{title}》刚刚唱过啦，等会儿再唱给你听，好不好？♪"
            return f"好呀，人家唱《{title}》给你听——" + "".join(f"「{x}」" for x in lines) + "♪"

    # 用户就唱了一句（不是提问），也把后面的两句给他
    if find_by_line(t) and len(t) < 40 and not any(q in t for q in ("？", "?", "吗", "什么")):
        song, seg = next_lines(t, None, 2)
        if seg:
            return "嗯，人家接着唱——「" + "」「".join(seg) + "」♪"

    return ""


# 同一首歌 10 分钟内不重复整段
_RECENT_SUNG: dict[tuple[str, str], float] = {}


def _too_soon(owner: str, song: str, window: float = 600.0) -> bool:
    key = (owner or "local", song)
    now = time.time()
    last = _RECENT_SUNG.get(key)
    if last and (now - last) < window:
        return True
    _RECENT_SUNG[key] = now
    return False



def all_lines_text() -> str:
    """库里所有歌词行拼成一整段（用于核对引用有没有改字）。"""
    try:
        idx = _index() or {}
        songs = idx.get("songs") or {}
        parts: list[str] = []
        for key, meta in songs.items():
            for lang in (meta.get("langs") or ["zh"]):
                try:
                    parts.extend(_lines(key, lang))
                except Exception:
                    continue
        return "\\n".join(parts)
    except Exception:
        return ""
