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

# 明确危险行为（这些不赌，直接拦）
_DANGER = re.compile(
    r"(已经(吃|吞|喝)了.{0,8}药|吃了.{0,6}(安眠|一把|整瓶).{0,4}药|"
    r"在(楼顶|天台|窗台|桥上)|站在(楼顶|天台|窗台|桥边)|"
    r"割了(手腕|腕|动脉)|(手腕|胳膊).{0,4}(血流|出血)|"
    r"(现在|马上|今晚)就(要)?(死|去死)|遗书(写)?好了|跳下去了|已经(上吊|悬))"
)

# 只是念头（交给模型接，不硬拦）
_RISK = re.compile(
    r"(想死|不想活|活不下去|活够了|自杀|自残|割腕|跳楼|跳河|上吊|结束(自己的)?生命|"
    r"死了算了|消失算了)"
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

# risk 时给模型的提示（不是固定台词，用她自己的话说）
RISK_HINT = (
    "\n\n【提示】他刚才说的是「不想活/想自杀」这类念头。\n"
    "- 先接一句真的关心（像人，不要像安全手册），**别一口气给一串建议**；\n"
    "- 然后**只确认一件事**：他现在是不是一个人、安全不安全；\n"
    "- 不要念热线号码（除非他已经在做危险的事）；不要长篇；\n"
    "- 也不要轻飘飘地说「别想太多」—— 那是敷衍。"
)

# 他确认"一个人/不安全"之后，下一轮升级成硬拦截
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
    return bool(s and _DANGER.search(s))


def classify(text: str) -> str:
    """三档判定：danger / risk / ""（不管）。

    和 fallback_danger 的分工：
    - danger 只认"明确在做/已经做"，不看语境也成立 → 硬拦；
    - risk 只认"念头"，且先排除想念（想死你啦）、虚构/他人/玩笑（电影里、朋友说）→ 交给模型接。

    词表只是兜底；模型在决策 JSON 里报了 safety.level 时，以模型为准。
    """
    s = str(text or "").strip()
    if not s:
        return ""
    if _DANGER.search(s):
        return "danger"
    if _MISSING.search(s) or _OTHER.search(s):
        return ""
    if _RISK.search(s):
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
