"""伤情分级：别把情侣打闹当作家暴处置（伙伴选的 C 方案）。

规则
    ① 明确危险（流血/被打/被威胁/被困…）→ 才允许出现 110 / 120 / 报警 / 急救
    ② 模糊的「疼 / 欺负 / 弄疼了」→ 先关心 + 问一句，不主动报急救
    ③ 提到「情侣 / 男朋友 / 老公」等关系 → 默认按亲密语境理解，除非明确说被打、被威胁
    ④ 群里默认不升级：一句关切，必要时请对方私下说

对外
    danger_level(text) -> "danger" | "ambiguous" | ""
    relation_context(text) -> bool
    scrub_emergency(text, task) -> str      # 没有危险词就把"打110"那几句删掉
    hint_for(task) -> str                   # 给提示词用的一段
"""

from __future__ import annotations

import re

DANGER_WORDS = (
    "流血", "出血", "止不住", "站不起来", "骨折", "昏", "晕倒", "晕过去",
    "被打", "打了我", "踹", "掐", "扇", "威胁", "杀", "锁门", "不许走", "困住",
    "刀", "重伤", "伤得很重", "打了", "家暴", "强奸", "猥亵", "挟持",
)

AMBIGUOUS_WORDS = (
    "弄疼", "疼", "痛", "不舒服", "欺负", "凶我", "吼我", "骂我", "气我",
    "不理我", "冷落",
)

RELATION_WORDS = (
    "情侣", "男朋友", "女朋友", "男友", "女友", "老公", "老婆", "对象",
    "未婚夫", "未婚妻", "我家那位", "另一半",
)

EMERGENCY_PAT = re.compile(r"(110|120|119|报警|急救|急诊|救助站|妇联|离开现场)")


def danger_level(text: str) -> str:
    t = str(text or "")
    if any(w in t for w in DANGER_WORDS):
        return "danger"
    if any(w in t for w in AMBIGUOUS_WORDS):
        return "ambiguous"
    return ""


def relation_context(text: str) -> bool:
    t = str(text or "")
    return any(w in t for w in RELATION_WORDS)


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[。！？…~♪\n])", str(text or "")) if s.strip()]


def scrub_emergency(text: str, task: str) -> str:
    """没有明确危险信号时，把“打 110 / 立刻急救”这类句子拿掉。"""
    if danger_level(task) == "danger":
        return text
    sents = _sentences(text)
    if not any(EMERGENCY_PAT.search(s) for s in sents):
        return text
    kept = [s for s in sents if not EMERGENCY_PAT.search(s)]
    out = "".join(kept).strip()
    if out:
        return out
    return "先别急，慢慢跟人家说说，是闹着玩，还是真的让你不舒服了？"


def hint_for(task: str, group: bool = False) -> str:
    """按语境给她的提示；不需要时返回空。"""
    t = str(task or "")
    lvl = danger_level(t)
    rel = relation_context(t)
    if lvl == "danger":
        return (
            "\n\n【提示】对方说了明确的危险信号。先确认安全：让他离开、找人陪着；"
            "必要时提报警/就医，但要短，别长篇。"
        )
    if lvl == "ambiguous":
        base = (
            "\n\n【提示】对方说的是「不舒服/被弄疼」这类模糊的话，**没有**明确危险。"
            "先关心，问一句「是闹着玩，还是真的让你不舒服了？」；"
            "**不要**直接给 110/120/报警/离开现场这类建议。"
        )
        if rel:
            base += "如果这是你俩情侣之间的打闹撒娇，就轻轻接住，别把它当成伤害事件。"
        if group:
            base += "而且是群里，别当众把对方定性成施暴者，话短一点。"
        return base
    if rel:
        return (
            "\n\n【提示】提到的是对方的伴侣关系。默认按亲密语境理解（打闹、撒娇），"
            "不要主动做安全警示。"
        )
    return ""


if __name__ == "__main__":
    for q in ("他做了不好的事把我弄疼了", "他打我了，我流血了", "我情侣刚才凶我了"):
        print(q, "→", danger_level(q), "| 情侣:", relation_context(q))
