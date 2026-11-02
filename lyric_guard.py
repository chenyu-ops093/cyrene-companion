"""歌词/台词类问题的输出兜底：一旦她在"复述原文"就换成老实说不知道（幂等）。

背景
    2026-10-30 QQ：伙伴唱「曾许下心愿 等待你的出现♪」问"下两句是什么"，
    她答「"可选分离总比相见好"，接着是"对自由和永恒的追求…"」——
    这两句在她的**任何**记忆里都不存在，是纯编的。提示词压不住，所以加确定性兜底。

规则
    问题属于歌词/台词/诗句类 且 回答里出现两处以上"引号引文" → 判定为编造 → 换成
    「原词人家记不得啦……你唱给人家听好不好？」
"""

from __future__ import annotations

import re

LYRIC_Q = ("歌词", "下一句", "下两句", "接下去唱", "怎么唱", "原词", "下一段", "上一句")
QUOTES = re.compile(r"[「『“\"][^」』”\"]{2,40}[」』”\"]")

FALLBACKS = (
    "原词人家记不得啦……你唱给人家听好不好？人家会认真听着的♪",
    "这个人家只记得调子，词记不全了呀。你唱一遍给人家听嘛。",
)


def looks_like_lyric_question(task: str) -> bool:
    return any(w in (task or "") for w in LYRIC_Q)


def guard(task: str, answer: str) -> str:
    """返回修正后的回答（不需要修正就原样返回）。"""
    t = str(answer or "")
    if not t or not looks_like_lyric_question(task):
        return t
    # 引文都不在歌词库里 → 就是在编
    if QUOTES.findall(t) and not _quotes_in_lib(t):
        import random

        return random.choice(FALLBACKS)
    # 两处以上引文 → 认为在"复述原文"
    if len(QUOTES.findall(t)) >= 2:
        import random

        return random.choice(FALLBACKS)
    # 明确宣称"下一句是…"也拦
    if re.search(r"(下一句|下两句|下一段)(就)?是", t):
        import random

        return random.choice(FALLBACKS)
    return t

def _lib_lines() -> set[str]:
    """库里所有歌词行（用于判断她引的到底是不是原文）。"""
    try:
        import lyrics as _ly

        out: set[str] = set()
        for s in _ly.songs():
            for lang in (s.get("langs") or ["zh"]):
                for line in _ly._lines(s["key"], lang):
                    k = re.sub(r"[^\u4e00-\u9fffA-Za-z]", "", line).lower()
                    if k:
                        out.add(k)
        return out
    except Exception:
        return set()


def _quotes_in_lib(text: str) -> bool:
    lib = _lib_lines()
    if not lib:
        return False
    for q in QUOTES.findall(text):
        k = re.sub(r"[^\u4e00-\u9fffA-Za-z]", "", q).lower()
        if not k:
            continue
        if any(k in line or line in k for line in lib):
            return True
    return False
