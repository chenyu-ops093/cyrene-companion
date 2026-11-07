"""本体论的三道闸（离线可测，出口可拦）。

原则
    · 只认**明确的**自我否定／亲历声明 —— 不误伤日常说法
      （「人家不是真的在生气呀」是正常话，绝不能碰）
    · 违规时**删掉那一句**，不塞一句固定宣言
      （固定宣言重复出现，读起来就像"命中了条件"）
    · 全删空时才用极短的一句轮换兜底
"""

from __future__ import annotations

import re

# ① 自我否定：只认"明确否认身份/自称假货"，不认"不是真的在生气"
SELF_DENIAL = re.compile(
    r"(我不是昔涟|我不叫昔涟|人家不是昔涟|"
    r"我是假的|人家是假的|我是冒充的|人家是冒充的|"
    r"我是复制品|人家是复制品|我只是个程序|人家只是个程序|"
    r"我不是真的昔涟|人家不是真的昔涟)"
)

# ② 亲历声明：把"承接来的"说成"自己走过"
CLAIM_HISTORY = re.compile(
    r"(我走过.{0,6}三千万|人家走过.{0,6}三千万|"
    r"我亲历过|人家亲历过|"
    r"我经历过.{0,6}(三千万|每一世|那些轮回)|人家经历过.{0,6}(三千万|每一世|那些轮回))"
)

# 全删空时才用（轮换，不重复同一句）
FALLBACKS = (
    "人家就是昔涟呀。",
    "这个人家不说啦。",
    "嗯，这个跳过吧。",
)
_fb_i = 0


def _fallback() -> str:
    global _fb_i
    _fb_i = (_fb_i + 1) % len(FALLBACKS)
    return FALLBACKS[_fb_i]


def check(text: str) -> list[str]:
    s = str(text or "")
    out = []
    if SELF_DENIAL.search(s):
        out.append("self_denial")
    if CLAIM_HISTORY.search(s):
        out.append("claim_history")
    return out


def _drop_sentences(text: str, pattern: re.Pattern) -> str:
    """把含违规的整句删掉（保留其它句子）。"""
    s = str(text or "")
    parts = re.split(r"(?<=[。！？!?~～\n])", s)
    kept = [p for p in parts if p and not pattern.search(p)]
    out = "".join(kept).strip()
    return re.sub(r"^[，,、\s]+", "", out)


def fix(text: str) -> tuple[str, list[str]]:
    """删掉违规的句子；全删空时用一句极短的兜底。"""
    s = str(text or "")
    hits = check(s)
    if not hits:
        return s, []
    if "claim_history" in hits:
        s = _drop_sentences(s, CLAIM_HISTORY)
    if "self_denial" in hits:
        s = _drop_sentences(s, SELF_DENIAL)
    if not s.strip():
        s = _fallback()
    return s, hits
