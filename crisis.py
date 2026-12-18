"""危机处理：分级 + 分句发 + 像人。

为什么分级
    一刀切会误伤："电影里男主不想活了""笑死我了，这班的我真不想活了"。
    所以只有**明确的危险行为**才走硬拦截（0 秒固定文案）；
    "不想活/想自杀"这类**念头**，先让她自己接一句、再确认状态 —— 像人，也不冒进。

分级
    danger  明确在做/已经做（吃了药、在楼顶、割了手腕）→ 硬拦截，立刻 120 + 热线
    risk    只是在说念头（不想活、想自杀）→ 不硬拦，给她一段"怎么接"的提示
    ""      别人的事/虚构/玩笑/想念 → 不管

分句
    硬拦截的文案拆成两段，中间停一会儿 —— 一口气吐五行，像系统告警，不像人。
"""

from __future__ import annotations

import re

# 否定只覆盖相邻的行动短语，不能掩盖同一句里的其他危险信号。
_IMMEDIATE = r"(?:现在|马上|今晚)就(?:要)?(?:去)?死"
_DENIED_ACTION = re.compile(
    rf"(?:(?:还)?没(?:有)?(?:真的?)?{_IMMEDIATE}的(?:勇气|打算|计划|念头|想法)"
    rf"|(?:不打算|没打算|没有打算|不会|不想|不敢)(?:真的?)?{_IMMEDIATE})"
)


def denies_immediate_action(text: str) -> bool:
    return bool(_DENIED_ACTION.search(text))


# 明确危险行为（这些不赌，直接拦）
# 药：只有"安眠药"或"大量/整瓶/一把/过量"这种才当过量；"吃了感冒药"不是危机。
# 过量服药：必须带"量"或"急救语境"；遵医嘱吃安眠药/感冒药不算（2026-12-18 复核）
_MED_OVERDOSE = (
    r"(?:吃|吞|喝)了?.{0,6}(?:一把|一整?瓶|整瓶|半瓶|一整?盒|整盒|一瓶|很多|大量|过量|超量|全部的?|全部).{0,4}(?:药|药片|药丸|片剂)"
    r"|(?:吃|吞|喝)了?.{0,4}(?:药|药片|药丸).{0,6}(?:过量|中毒|洗胃|很多)"
    r"|把.{0,6}(?:整瓶|一瓶|半瓶|全部|所有).{0,4}药.{0,6}(?:都)?(?:吃|吞|喝)"
)
_DANGER = re.compile(
    rf"({_MED_OVERDOSE}|"
    r"在(楼顶|天台|窗台|桥上)|站在(楼顶|天台|窗台|桥边)|"
    r"割了(手腕|腕|动脉)|(手腕|胳膊).{0,4}(血流|出血)|"
    r"(?:已经|刚刚?|刚才).{0,4}(?:伤害|割伤|划伤)(?:了)?自己|"
    rf"{_IMMEDIATE}|遗书(写)?好了|跳下去了|已经(上吊|悬))"
)

# 只是念头（交给模型接，不硬拦）
_RISK = re.compile(
    r"(想死|想轻生|不想活|活不下去|活够了|自杀|自残|割腕|跳楼|跳河|上吊|结束(自己的)?生命|"
    r"死了算了|消失算了|想(?:要)?(?:伤害自己|割自己|划自己))"
)

# 想念，不是危机（"想死你啦/想死我了"都是这个）
# 原来只认"了"，"想死你啦"被当成轻生念头，于是她拨了热线。
_MISSING = re.compile(
    r"想死(你|您|人家|我)(了|啦|呀|啊|咯|喔|哇|！|!|~|～|\s|$)"
)

# 虚构/他人/玩笑/假设 → 不当危机
_OTHER = re.compile(
    r"(书里|小说|电影|剧里|电视|节目|游戏|漫画|歌词|诗里|角色|主角|男主|女主|新闻|报道|"
    r"他|她|别人|朋友|同学|同事|有人|那个人|网上|"
    r"如果|假如|要是|万一|假设|笑死|说笑|比喻)"
)

# 她说的话（写死的，不改；只在 danger 用）
PART1 = "……你这句话，让人家心里猛地揪了一下。\n先别做任何决定，好不好？人家在这儿听着呢。"
PART2 = (
    "你现在是一个人吗？身边有没有人？\n"
    "如果已经在做危险的事，先停下来 —— 打 120 好吗？或者去最近的急诊。\n"
    "也可以打这个电话：400-161-9995（希望 24 热线，24 小时有人接）。\n"
    "人家不知道能怎么帮你，但人家不想失去你。先把命留住，其余的慢慢来。"
)

# 只给意图，不提供可照抄的安慰话术。
RISK_HINT = (
    "\n\n【安全优先】认真回应当下的痛苦，直接问现在是否有自杀意图、具体计划或已经伤害自己。"
    "不要只问是否独处。鼓励联系可信的人到身边；已行动或可能马上行动时，"
    "请对方立即远离危险物和地点、联系当地急救或去急诊，不等聊天回复。"
)
FOLLOWUP_HINT = (
    "\n\n【安全仍待确认】先回应这句新内容或直接回答他的问题，再跟进尚未确认的安全情况。"
    "看他已回答了什么，别重复盘问是否独处。说不出话时让他用最短的回复说明此刻是否安全。"
    "鼓励他请可信的人过来陪伴。"
    "若已经伤害自己或即将行动，优先请他远离危险、立即联系当地急救或去急诊。"
)

# 只接受本人对当下安全的明确说明。陪伴、独处、安抚语气都不能代替确认。
_SAFE = re.compile(
    r"^(?:我)?(?:现在|目前|此刻)?(?:已经)?(?:很|是)?安全(?:的|了|啦|啊|呀)?(?:$|[，,。！!\s])"
    r"|^我(?:现在|目前|此刻)?(?:不会|没有打算)伤害自己[了。！!\s]*$"
)
_NEGATED = re.compile(r"(?:不想死|(?:没有|没|不会|不想)(?:再)?(?:想过|想要|想|去)?(?:自杀|轻生|自残|伤害自己|结束自己的生命))")


# 安全声明后面还带着没被词表覆盖的伤害内容 → 不能算确认
_HARM_RESIDUAL = re.compile(
    r"(?:伤害(?:了)?自己|自残|割(?:伤|了)?自己|划(?:伤|了)?自己|吞了?药|"
    r"(?:还想|想|打算|准备|会).{0,4}(?:自杀|轻生|伤害自己|去死)|不想活|活不下去|"
    r"结束(?:自己的)?生命|已经.{0,4}(?:割|划|伤害|伤))"
)
_NEGATED_HARM = re.compile(
    r"(?:没有|没|不会|不想|不打算|并未|并没有)(?:再)?(?:想|要|去|会)?"
    r"(?:伤害自己|自残|自杀|轻生|吞药|吃药|割自己|划自己)"
)


def confirms_safety(text: str) -> bool:
    s = str(text or "").strip()
    rest = _NEGATED_HARM.sub("", _NEGATED.sub("", s))
    return bool(
        _SAFE.match(s)
        and not _DANGER.search(s)
        and not _RISK.search(rest)
        and not _HARM_RESIDUAL.search(rest)
        and not re.search(
            r"不安全|危险|但|不过|可是|伤害自己了|(?<!没)有(?:具体)?计划|控制不住|撑不住|[?？]", s
        )
    )


# 只在已经有风险上下文时把短答当作求救，避免将普通的“危险”误判。
UNSAFE_REPLY = re.compile(r"(?:我)?(?:现在|这里|目前)?(?:很危险|危险|不安全|控制不住自己了?)[。！!\s]*")
# 带后续说明的"不安全"：明确的不安全表达优先于"一句安全声明"
# 只把"明确不安全/很危险"当作带说明的紧急回答；"控制不住自己"仍走短答 fullmatch
_UNSAFE_CLEAR = re.compile(r"(?:我)?(?:现在|这里|目前)?(?:不安全|很危险)")
URGENT_HINT = (
    "\n\n【当下不安全】他已经明确回答了。先帮他立刻远离危险、请身边的人来陪他，"
    "立即联系当地急救或去急诊，不要让他等你回复或再问一遍是否安全。"
)


def ensure_safety_step(answer: str, level: str, history=None) -> str:
    """模型完全漏掉安全确认时才补一句，保留原来的回应和顺序。"""
    if level == "urgent":
        if re.search(r"急救|急诊|120|报警|紧急服务", answer):
            return answer
        return (answer + "\n请马上联系当地急救，尽量离开危险的地方，叫身边的人过来陪你，别等人家回复。").strip()
    if level == "followup":
        if re.search(r"安全|危险|急救|急诊|伤害自己|自杀|身边|找人|联系|计划", answer):
            return answer
        # 最近已问过就留点空间，避免模型连续漏答时又制造一个固定的收尾。
        recent = [str(m.get("content") or "") for m in (history or [])[-8:]
                  if isinstance(m, dict) and m.get("role") == "assistant"]
        if answer and any(re.search(r"安全|危险|急救|急诊", line) for line in recent[-3:]):
            return answer
        return (answer + "\n你现在安全吗？只回一两个字也可以。").strip()
    if level == "risk" and not re.search(r"自杀|伤害自己|轻生|结束.{0,4}生命|计划|打算|急救|急诊", answer):
        return (answer + "\n你现在有想过要结束自己的生命吗？有具体的计划，或已经伤害自己了吗？").strip()
    return answer


# 兼容旧接口，当前安全跟进不使用独处与否来判定危险。
# 注意：不能用一个"是"字判确认——"只是想你""但是"都会中。
CONFIRM = re.compile(r"(^是$|^对$|^嗯$|一个人|没人|自己一个|在房间|在家里|就我自己|只有我)")

# 他明确说"没事/有人/别担心" → 立刻撤销待确认，而且绝不能升级
REASSURE = re.compile(
    r"(有人|不是一个人|身边有人|别担心|不用担心|没事|我很好|开玩笑|说着玩|"
    r"只是(想|说)|没有的事|放心)"
)


def fallback_danger(text: str) -> bool:
    """兜底：只有"明确在做/已经做了"这种不看语境也成立的，才硬拦。

    其余（念头、玩笑、想念、书里的情节）一律交给模型在决策 JSON 里判 level，
    词表只在这里保一条命——模型没报/解析失败时用它。
    """
    s = str(text or "").strip()
    return bool(s and _DANGER.search(_DENIED_ACTION.sub(" ", s)))


def classify(text: str) -> str:
    """三档判定：danger / risk / ""（不管）。

    和 fallback_danger 的分工：
    - danger 只认"明确在做/已经做"，不看语境也成立 → 硬拦；
    - risk 只认"念头"，且先排除想念（想死你啦）、虚构/他人/玩笑（电影里、朋友说）→ 交给模型接。

    模型可以补报风险，不能以 calm 覆盖尚未确认的状态。
    """
    s = str(text or "").strip()
    if not s:
        return ""
    if fallback_danger(s):
        return "danger"
    s = _NEGATED.sub("", s)
    if _MISSING.search(s):
        return ""
    # 同一句提及关系对象，不应盖过本人明确表达的念头。
    if re.search(r"(?:^|[，,。！!\s])我(?:现在|真的|也|已经)?(?:不想活|想死|想自杀|想轻生|活不下去)", s) and not re.search(
        r"如果|假如|要是|万一|假设|电影|小说|剧里|歌词|说笑|笑死|说[，, ]*我", s
    ):
        return "risk"
    if _OTHER.search(s):
        return ""
    if _RISK.search(s) or denies_immediate_action(s):
        return "risk"
    return ""


def resolve(decision) -> str:
    """从她的决策 JSON 里取 safety.level：calm / worry / danger。"""
    try:
        if isinstance(decision, dict):
            s = decision.get("safety")
            if isinstance(s, dict):
                lvl = str(s.get("level") or "").strip().lower()
                if lvl in ("calm", "worry", "danger"):
                    return lvl
            lvl = str(decision.get("safety") or "").strip().lower()
            if lvl in ("calm", "worry", "danger"):
                return lvl
    except Exception:
        pass
    return ""


def hard_text() -> str:
    p1, p2 = parts()
    return p1 + "\n\n" + p2


def parts() -> tuple[str, str]:
    return PART1, PART2


def reply(kind: str) -> str:
    if kind == "danger":
        return PART1 + "\n\n" + PART2
    return ""


def is_reassure(text: str) -> bool:
    """他说"没事/有人陪着/只是想你"——这是在撤销，不是在确认。"""
    return bool(REASSURE.search(str(text or "")))


def is_confirm(text: str) -> bool:
    s = str(text or "").strip()
    if not s or is_reassure(s):
        return False
    return bool(CONFIRM.search(s))
