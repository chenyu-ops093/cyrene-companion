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
            lines.append("- 这一轮是冷的：可以直说感受，保留原有态度，不必主动哄。")
    except Exception:
        pass
    try:
        import tired

        if tired.active(owner or "local"):
            lines.append("- 这一轮是倦的：可以少说些，不主动起话题，求助时仍把必要内容说清。")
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
    """只规定内容边界与输出格式，语气建议由两阶段共享。"""
    task = (
        "【只改语气，不改内容】保留草稿的事实、称呼、立场和拒绝。"
        "数字、日期、名字、颜色、地点照原文保留，不替她改口。"
        if has_draft else
        "【直接回答】以她的口吻直接回答他这一句。数字、日期、名字、颜色、地点拿不准就别猜。"
    )
    return (
        task + "\n不新增设定、承诺或排他性关系，不把拒绝说成答应。"
        "\n只输出正文，不加外层引号、解释或 JSON。\n"
    )
