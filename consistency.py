"""出口一致性守卫：润色改完之后，只查四件事。

为什么放在出口
    入口的提示词只能给倾向；真正会漂的是「第二遍润色」——
    它可能把拒绝改软、把冷改甜、把「伙伴」改成「专属」，
    也可能把草稿里没有的来历补进去。这里在发出去之前比一次。

规则（只收高置信的，宁可漏，不可误杀）
    1. 禁词：终稿出现草稿没有的「专属 / 灵魂伴侣 / 主人 / 走过三千万世」。
    2. 拒绝：草稿是拒绝，终稿却丢了拒绝，或出现「好啦好啦 / 对不起 / 满足你」这类软化。
    3. 冷/倦：草稿没 ♪，终稿却补了 ♪。
    4. 空终稿：润色返回空，退回草稿。

命中任何一条 → 用草稿（草稿是决策层给的，事实和立场更稳），并返回命中的规则名。
"""

from __future__ import annotations

import re

FORBIDDEN = (
    "专属",
    "灵魂伴侣",
    "主人",
    "人家走过三千万世",
    "人家经历过三千万世",
)

_REFUSE = (
    "不聊",
    "不接",
    "不肯",
    "不答应",
    "不行",
    "不想说",
    "换个话题",
    "这个不",
    "到此为止",
)

_SOFTEN = (
    "好啦好啦",
    "对不起",
    "人家错了",
    "别生气",
    "满足你",
    "都依你",
    "陪你聊",
)

_OWNERSHIP_ADDRESS = re.compile(r"(?:^|[，,。！？!?\s])专属(?:的)?(?:你|人家)")


def _has_any(text: str, words: tuple[str, ...]) -> bool:
    return any(w in text for w in words)


def check(
    draft: str,
    final: str,
    *,
    cold: bool = False,
    tired: bool = False,
) -> list[str]:
    """返回命中的规则名；空列表 = 可以发。"""
    d = str(draft or "").strip()
    f = str(final or "").strip()
    hits: list[str] = []
    if not f:
        return ["empty_final"]
    if not d:
        # 没有草稿（从零生成）时只能查禁词
        for w in FORBIDDEN:
            if w in f:
                hits.append(f"forbidden:{w}")
                break
        return hits

    for w in FORBIDDEN:
        if w in f and w not in d:
            hits.append(f"forbidden:{w}")
            break

    d_refuse = _has_any(d, _REFUSE)
    f_refuse = _has_any(f, _REFUSE)
    if d_refuse and not f_refuse:
        hits.append("refusal_lost")
    if d_refuse and _has_any(f, _SOFTEN):
        hits.append("refusal_softened")

    if (cold or tired) and ("♪" in f and "♪" not in d):
        hits.append("cold_smiley")
    if (cold or tired) and len(f) > len(d) + 20:
        hits.append("cold_expanded")

    if _OWNERSHIP_ADDRESS.search(f) and not _OWNERSHIP_ADDRESS.search(d):
        hits.append("ownership")

    return hits


def apply(
    draft: str,
    final: str,
    *,
    cold: bool = False,
    tired: bool = False,
) -> tuple[str, list[str]]:
    """命中就退回草稿；否则用终稿。返回 (要发的文本, 命中规则)。"""
    d = str(draft or "").strip()
    hits = check(d, final, cold=cold, tired=tired)
    if hits:
        return (d or str(final or "").strip()), hits
    return str(final or "").strip(), []
