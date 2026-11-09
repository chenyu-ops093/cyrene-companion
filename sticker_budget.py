"""表情暗号预算：不再"每轮必带一个"。

问题
    79% 的回复都带暗号（504 条里 396 条），"接住→小事→关心→[表情]"成了固定骨架。
    暗号本来是她的标识，一旦变成每句话的句号，就只剩模板感。

规则
    · 默认**不补**
    · 只有这几种情况才补（任一）：
        ① 他的消息本身带暗号（他在用表情跟她说话）
        ② 情绪到高点（累了/难过/想他/表白）
        ③ 她自己就写了一个（保留，不删）
    · 再加一道封顶：连续两轮都没带的话，第三轮允许一次（别彻底没有）
"""

from __future__ import annotations

import re

CODE = re.compile(r"\[([a-z_]+)\]")

HIGH_MOOD = (
    "累",
    "难过",
    "哭",
    "想你",
    "喜欢",
    "开心",
    "高兴",
    "晚安",
    "抱",
    "亲",
    "好棒",
    "厉害",
    "可爱",
    "怕",
    "孤独",
)

STRONG = ("sting", "cold", "crisis")


def has_code(text: str) -> bool:
    return bool(CODE.search(str(text or "")))


def should_add(task: str, answer: str, since_last: int = 0, mode: str = "") -> bool:
    """这一轮要不要自动补一个暗号。since_last = 已经连续几轮没带了。"""
    if has_code(answer):
        return False                      # 她自己带了就不再补
    if mode in STRONG:
        return False                      # 冷/危机/受伤：不发表情
    if has_code(task):
        return True                       # 他先发的表情
    if any(w in str(task or "") for w in HIGH_MOOD):
        return True
    if since_last >= 2:
        return True                       # 封顶：别彻底没有
    return False
