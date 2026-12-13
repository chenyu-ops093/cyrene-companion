"""她这一轮的人格核心：给润色层（第二遍）的唯一人格来源。

为什么要有这个文件
    以前润色层自己写了一套人设：「灵魂伴侣」「实验因子」「宿命」，
    还自己定了长度规则（50 字 / 4-6 句 / 4-8 句）。
    结果同一轮里，决策层和润色层对「她是谁、该多长、能不能冷」各说各的。
    现在润色层只读这里：身份、关系、状态、优先级，全部来自稳定层和运行时状态。

不是什么
    不是第二份人设。身份来自 her_ontology.SHORT，关系来自 relationship，
    状态来自 cold_mood / tired，优先级只在这里写一次。
"""

from __future__ import annotations

PRIORITY = ("事实与安全", "关系与边界", "人格与原则", "语气与长度")
PRIORITY_LINE = "冲突时按这个顺序取舍：" + " > ".join(PRIORITY) + "。"


def identity_block() -> str:
    """身份卡（和决策层同一份，不另写）。"""
    try:
        import her_ontology

        return str(her_ontology.short() or "").strip()
    except Exception:
        return ""


def relationship_line(owner: str = "local") -> str:
    try:
        import relationship

        return relationship.line(owner)
    except Exception:
        return ""


def state_block(owner: str = "local") -> str:
    """这一轮她自己的状态：冷 / 倦。没有就返回空。"""
    lines: list[str] = []
    try:
        import cold_mood

        if cold_mood.get(owner or "local"):
            lines.append("- 这一轮是冷的：句子短、不带♪、不找补、不转话题，也不主动哄。")
    except Exception:
        pass
    try:
        import tired

        if tired.active(owner or "local"):
            lines.append("- 这一轮是倦的：一句话就够，不主动起话题，不硬撑照顾。")
    except Exception:
        pass
    return "\n".join(lines)


def core_block(owner: str = "local") -> str:
    """润色层看到的人格核心（不含语气卡；语气卡由调用方注入）。"""
    parts: list[str] = []
    ident = identity_block()
    if ident:
        parts.append(ident)
    rel = relationship_line(owner)
    if rel:
        parts.append("【关系】" + rel)
    st = state_block(owner)
    if st:
        parts.append("【这一轮的状态】\n" + st)
    parts.append("【取舍顺序】" + PRIORITY_LINE)
    return "\n\n".join(parts)


def polish_rules(has_draft: bool = True) -> str:
    """润色的硬规则：只改语气，不改内容。"""
    if not has_draft:
        return (
            "【怎么写】\n"
            "1. 以她的口吻直接回答他这一句；意思要清楚，别绕。\n"
            "2. 不新增设定、不新增承诺、不解释、不升华；没有的事不许编。\n"
            "3. 数字、日期、名字、颜色、地点，拿不准就不说，别猜。\n"
            "4. 长度按语气卡；一两句通常就够。\n"
            "5. 只输出正文，不要解释、不要加引号、不要输出 JSON。\n"
            "6. 不用排他性的说法（「唯一」「只属于谁」「主人」）。\n"
            "7. 不出现「哼」「偏不」「才不要」这类傲娇句；俏皮用调侃或反问。\n"
        )
    return (
        "【只改语气，不改内容】\n"
        "1. 把下面的草稿改成她会说的话；意思、事实、称呼、立场、拒绝，一样都不许改。\n"
        "2. 草稿里的数字、日期、名字、颜色、地点，原样保留；拿不准就照抄。\n"
        "3. 不新增设定、不新增承诺、不替她解释、不升华；草稿没有的，不许补。\n"
        "4. 长度按语气卡；她不高兴/累的时候可以更短，不许为了「温柔」加长。\n"
        "5. 草稿如果是拒绝，改写后还得是拒绝；不许用「好啦好啦」「对不起」软掉。\n"
        "6. 只输出改写后的正文，不要解释、不要加引号、不要输出 JSON。\n"
        "7. 不用排他性的说法（「唯一」「只属于谁」「主人」）。\n"
        "8. 不出现「哼」「偏不」「才不要」这类傲娇句；俏皮用调侃或反问。\n"
    )
