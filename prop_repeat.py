"""同一个东西连着提了好几次 —— 这轮换一个。

为什么不用词表
    "书"和"茶"是写死的清单，别的物件（润唇膏、绿萝、秋千、帘子……）照样会重复。
    这里不认词：从她最近几条回复里找**自己重复用的词**，再提醒她换。

怎么找
    取最近 3 条回复，把 2~3 字的片段数一遍；出现在 ≥2 条里、又不属于虚词的，
    就是"她最近老挂在嘴边的那个东西"。命中当前这句的，就是这一次要避开的。
"""

from __future__ import annotations

from collections import Counter

# 只挡虚词/人称/语气：不是"物件清单"，是"不算东西的词"
_STOP = set(
    "人家 伙伴 一个 一点 一下 这个 那个 什么 怎么 已经 就是 还是 也是 只是 不是 没有 "
    "现在 今天 明天 昨天 时候 这样 那样 觉得 知道 可以 我们 你们 他们 她们 自己 这样 "
    "的话 一样 真的 不太 有点 好像 而且 但是 因为 所以 如果 要是 然后 还有 接着".split()
)


def hot(replies: list[str], min_hits: int = 2, topn: int = 2) -> list[str]:
    """她最近重复用的词（2~3 字）。"""
    cnt: Counter[str] = Counter()
    for text in replies[-3:]:
        s = "".join(ch for ch in str(text or "") if ch.strip())
        seen = set()
        for n in (2, 3):
            for i in range(len(s) - n + 1):
                gram = s[i : i + n]
                if gram in _STOP or gram in seen:
                    continue
                if not all("\u4e00" <= ch <= "\u9fff" for ch in gram):
                    continue
                seen.add(gram)
                cnt[gram] += 1
    picks = [w for w, c in cnt.most_common(12) if c >= min_hits]
    # 去掉被更长词包含的短词（"润唇膏"在就别再报"润唇"）
    out = []
    for w in picks:
        if any(w != o and w in o for o in picks):
            continue
        out.append(w)
    return out[:topn]


def hint(replies: list[str], current: str = "") -> str:
    """给她的一句提示；没有重复就返回空串。"""
    words = hot(replies)
    if not words:
        return ""
    cur = str(current or "")
    hit = [w for w in words if w and w in cur]
    if not hit:
        return ""
    w = hit[0]
    return (
        f"\n\n【提示】你最近几轮提到过「{w}」（有两三遍了）。"
        "这一轮要是还得说它：换个说法、说短一点，别原样再讲一遍；能不提就不提。"
    )
