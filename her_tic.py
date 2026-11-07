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
    if any(s in best for s in _STOP) and len(best) < 12:
        return ""
    return best


def hint(lines: list[str]) -> str:
    got = catchphrase(lines)
    if not got:
        return ""
    return (
        f"\n\n【提示】你最近几轮反复用同一个说法：「{got}」。"
        "这一轮**换个讲法**，别再带这句；实在想收尾，就换个具体的动作或干脆收短。"
    )
