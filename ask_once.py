"""同一个问题，别问第二遍。

为什么
    她把"你前阵子说常做焦虑的梦，这回又说睡得挺好"这件事问了三遍。
    他不是没答（"最近好些啦""真的安稳了"），她换着说法又问一次。

做法
    把她最近几轮说过的话里的**问句**抽出来；
    这一轮如果又问了一个和旧的重复的问句（最长公共片段够长）就把这句删掉。
    只删问句，不动其它句子；删完如果只剩半句，就保留前面的陈述。
"""

from __future__ import annotations

import re

_SPLIT = re.compile(r"(?<=[。！？!?])")
_Q = re.compile(r"[？?]\s*$")


def _lcsub(a: str, b: str) -> int:
    a, b = str(a or ""), str(b or "")
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    best = 0
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        ai = a[i - 1]
        for j in range(1, len(b) + 1):
            if ai == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
    return best


def questions(text: str) -> list[str]:
    """抽出一段话里的问句。"""
    out = []
    for s in _SPLIT.split(str(text or "")):
        s = s.strip()
        if s and _Q.search(s):
            out.append(s)
    return out


def _norm(s: str) -> str:
    return re.sub(r"[，。！？、~～…♪\s]", "", str(s or ""))


def drop_repeated_questions(answer: str, history: list | None, min_overlap: int = 6) -> tuple[str, str]:
    """把"和最近几轮问过的重复"的问句删掉。返回 (新文本, 被删的问句)。"""
    old: list[str] = []
    for h in list(history or [])[-8:]:
        if isinstance(h, dict) and h.get("role") == "assistant":
            old.extend(questions(str(h.get("content") or "")))
    if not old:
        return answer, ""
    olds = [_norm(x) for x in old]
    kept: list[str] = []
    dropped = ""
    for s in _SPLIT.split(str(answer or "")):
        seg = s.strip()
        if not seg:
            continue
        if _Q.search(seg):
            cur = _norm(seg)
            if any(_lcsub(cur, o) >= min_overlap for o in olds if o):
                dropped = seg
                continue
        kept.append(seg)
    return "".join(kept).strip(), dropped
