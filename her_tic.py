"""她自己重复用同一句话（不是同一个开头，是同一个"句子骨架"）。

为什么单独做
    复读有几种：
        ① 他问同一句 → 她已经会换开头（repeat_info）
        ② 抽屉把旧句子递回来 → 已按相似度跳过（heavy.take 的 recent）
        ③ **她自己形成了口头禅**：连着几轮都用「余下的空白…一起写」
    ③ 不是任何单一来源造成的，只能从"她最近说的话里找重复片段"。

做法
    取她最近 2~3 条回复，两两求最长公共子串；
    够长（>= 6 字）、又不是「人家/伙伴」这类泛词 → 认为这是口头禅，
    提示她这一轮换掉。
"""

from __future__ import annotations

# 泛词：出现在几乎每句里，不算口头禅
_STOP = (
    "人家",
    "伙伴",
    "什么",
    "可以",
    "不是",
    "就是",
    "这个",
    "这么",
    "觉得",
    "知道",
)


def _lcsub(a: str, b: str) -> str:
    """最长公共子串（返回字符串本体）。"""
    a = "".join(str(a or "").split())
    b = "".join(str(b or "").split())
    if not a or not b:
        return ""
    prev = [0] * (len(b) + 1)
    best, end = 0, 0
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        for j in range(1, len(b) + 1):
            if a[i - 1] == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best, end = cur[j], i
        prev = cur
    return a[end - best : end] if best else ""


def catchphrase(lines: list[str], min_len: int = 5) -> str:
    """从她最近几句里找出反复出现的片段。没有就返回空串。"""
    import re as _re

    def _clean(s: str) -> str:
        return _re.sub(r"[，。！？、~～…♪\s\n]", "", str(s or ""))

    rows = [_clean(x) for x in (lines or []) if str(x or "").strip()]
    if len(rows) < 2:
        return ""
    best = ""
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            got = _lcsub(rows[i], rows[j])
            if len(got) > len(best):
                best = got
    best = best.strip("，。！？、~～…♪ \n")
    if len(best) < min_len:
        return ""
    # 只看去掉「人家/伙伴/什么…」这些泛词之后还剩多少：剩下太少就不算口头禅
    # （原来的写法会把「人家就在这儿不」这种整句重复也放过——2026-12-17 安静场景实测）
    core = best
    for _w in _STOP:
        core = core.replace(_w, "")
    if len(core) < 4:
        return ""
    return best


# 转折口头禅：这几个词一出现就像模板（"倒是你"一次就够；其余要看两次）
_TURNS_ONE = ("倒是你", "话说回来", "说真的")
_TURNS_MANY = ("倒是", "不过", "说实话", "其实")


def transition_hint(lines: list[str]) -> str:
    """她最近两条里有没有用转折词起头。有就抬头提醒一句（只是建议）。"""
    rows = [str(x or "") for x in (lines or [])][-2:]
    if not rows:
        return ""
    used: dict[str, int] = {}
    for x in rows:
        for w in _TURNS_ONE + _TURNS_MANY:
            if w in x:
                used[w] = used.get(w, 0) + 1
    hot = [w for w in _TURNS_ONE if w in used]
    if not hot:
        hot = [w for w, c in used.items() if c >= 2]
    if not hot:
        return ""
    return (
        f"\n\n【提示】你最近用过「{hot[0]}」来起转折（这不像你平常的说法）。"
        "可以换个说法开头，直接说下去；需要照原话说时保留。"
    )


def hint(lines: list[str]) -> str:
    trans = transition_hint(lines)
    if trans:
        return trans
    got = catchphrase(lines)
    if not got:
        return ""
    return (
        f"\n\n【提示】你最近几轮反复用同一个说法：「{got}」。"
        "可以换个讲法。需要照原话说时就保留。"
    )
