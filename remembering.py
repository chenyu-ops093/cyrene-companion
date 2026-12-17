"""这一句值不值得进长期记忆。

以前的问题（2026-12-17 复核 + 实测）
    ① 内层判据是「≤6 字 + 子串命中寒暄词表」，而词表里有一个单字「在」——
       「我现在很难过」「我不在北京了」都会被误杀；
    ② 外层还卡「prompt > 5 字」——「我叫小雨」「我失恋了」「我想你了」进不来。
    陪伴里最要紧的话常常很短，所以这两道都不该按字数切。
"""

from __future__ import annotations

import re

FALLBACK_TEXT = "（人家这一轮没说出话来……伙伴再试一次好不好？）"
POLISH_FALLBACK = "人家在这儿呢，刚刚没说出话来。你再说一次，人家认真听。"
APOLOGY_TEMPLATES = (
    "呜……人家这边刚刚打了个小磕绊，没能好好回答伙伴。伙伴可以再讲一次吗？人家会认真听着的♪",
    "刚刚人家走神了一下，把话弄丢了……再说一遍给人家听好不好。",
    "这一下人家没听清呀。你再说一次，人家这次会好好听。",
    "诶……刚才卡了一下。伙伴，再给人家一次机会吧。",
    "人家刚才没答好。等人家缓一下，你愿意再说一遍吗。",
)


def has_real_answer(answer: str, status: str) -> bool:
    """兜底文案留在会话里，不作为真实回复写入记忆。"""
    # 表情暗号不应让兜底话术变成可写入的回复。
    text = re.sub(r"\[[a-z_]+\]", "", answer or "").strip()
    return (
        status in ("completed", "ok", "crisis")
        and bool(text)
        and text not in (FALLBACK_TEXT, POLISH_FALLBACK, *APOLOGY_TEMPLATES)
    )


# 整句就是寒暄/应答（去标点、小写后**整句**匹配，不做子串匹配）
_GREETINGS = {
    "在", "在吗", "在不在", "在么", "在嘛", "在不在呀", "在吗呀",
    "你好", "hi", "hello", "hihi", "嗨", "哈喽",
    "早安", "早上好", "早上", "早", "午安", "晚上好", "晚上", "晚安", "晚安呀",
    "睡了", "拜拜", "再见", "bye",
    "嗯", "嗯嗯", "嗯呐", "嗯呢", "哦", "哦哦", "噢", "喔", "好", "好的", "好吧",
    "行", "行吧", "可以", "哈哈", "哈哈哈", "呵呵", "对", "是",
}

# 纯语气/填充字（整句只有这些就算没内容）
# 注意：好听/行/对 不算填充字 —— "你好呀" 去掉尾巴的"呀"要还原成"你好"（整句寒暄），
# 不能连"好"也一起剥掉，否则会误判成有内容。
_FILLER = set("嗯哦啊呀哈啦吧呢嘛噢喔哇哼嘿呵的了么吗呃额")

_PUNCT = re.compile(r"[\s，。！？!?,.~…、;；:：\"'“”‘’()（）\[\]【】]+")


def _key(text: str) -> str:
    return _PUNCT.sub("", str(text or "")).lower()


def worth_remembering(prompt: str, answer: str) -> bool:
    """这句话值不值得进长期记忆（废话不写，越用越吵；但短而重要的话要记）。"""
    p = str(prompt or "").strip()
    a = str(answer or "").strip()
    if not p or not a:
        return False
    key = _key(p)
    if not key:
        return False
    if key in _GREETINGS:
        return False
    core = key
    while core and core[-1] in _FILLER:
        core = core[:-1]
    if not core or core in _GREETINGS:
        return False
    return True
