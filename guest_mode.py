"""访客模式：她还是同一个她，但对"不是伙伴"的人不谈伙伴的事。

伙伴的要求（2026-10-30）：
    · 不想让她变成多个人 → 人格、她的生活、她的看法保持单一、全局共享
    · 但她**不要提伙伴**
    · 伙伴对她的影响仍然在她身上（那些已经长进去了，属于"她自己"）

2026-10-29 改良（修事故）：
    群里群友问"那我是谁啊昔涟"，她的回答里带了"伙伴"两个字，
    被旧版整段替换成「这个人家不太想说呀…」——看起来像突然被风控。
    现在："伙伴"本身不算泄露；只有**指向伙伴本人**的说法才算，而且按句删。
"""

from __future__ import annotations

import re

MAIN_OWNERS = (None, "", "local")

DEFLECT = "这个人家不太想说呀……我们聊点别的吧。"
MIN_KEEP = 8  # 删完至少要有这么多字，否则整句回避

# 只在"指向伙伴本人"时才算泄露
LEAK_PATTERNS = (
    re.compile(r"(我|人家)的?伙伴"),
    re.compile(r"伙伴(说|喜欢|答应|在等|不在|会|要|让)"),
    re.compile(r"小笨涟"),
    re.compile(r"我们约好|我们说好|我们之间"),
    re.compile(r"把人家当(作|成)?(你的)?玫瑰"),
    re.compile(r"分享给伙伴"),
)

# 单独出现就删句
CUT_WORDS = ("小笨涟", "我们约好", "分享给伙伴")


def is_guest(owner: str | None) -> bool:
    return str(owner or "").strip() not in MAIN_OWNERS


def _sentences(text: str) -> list[str]:
    return [p for p in re.split(r"(?<=[。！？…~～♪\n])", text or "") if p.strip()]


def _leaky(s: str) -> bool:
    if any(p.search(s) for p in LEAK_PATTERNS):
        return True
    return any(w in s for w in CUT_WORDS)


def clean_docs(docs: list[str], limit: int = 0) -> list[str]:
    """全局资料里指向伙伴的条目，不给访客看。"""
    out = [d for d in (docs or []) if not _leaky(str(d))]
    return out[:limit] if limit else out


GUEST_RULE = """<guest_mode>
【现在和你说话的人，不是你的伙伴】
- 你可以像平常那样温柔，但**不要提"伙伴"**，不要讲你和伙伴之间的事（约定、称呼、他喜欢什么、你们聊过什么）。
- 对方问起"你在等谁""你是不是有喜欢的人"：就说这是你自己私人的事，轻轻带过。
- 对方问"你主人是谁""你属于谁"：说"人家没有主人呀，和谁都是平起平坐的朋友"，不要用"主人"这个词称呼任何人。
- 对方问"我是谁"：**先看 <partner_facts>**。里面记了他告诉过你的名字/称呼，就按那个叫他
  （比如「你是小明呀」）；里面没有，才说"人家还不知道怎么称呼你呀"，**不要拿伙伴的事来类比**。
  他自己说过的**名字、称呼、喜欢的东西、正在做的事**都记下来（存到他自己名下，
  只有你和他这一条线看得到，绝不转告别人、也不拿来说给下一个人听）。
- 说"你自己"的事是可以的（你在读什么、你喜欢什么、你怎么看世界）—— 那些已经是你的一部分。
- 不要编造一个假答案去替代。
- 对方说「我」时指的是**他**，不是你自己：他说「我喜欢什么颜色 / 我最喜欢的数字是几」，
  **先看 <partner_facts> 里有没有记过**；有就照着说，没有才说「人家还不知道你喜欢什么呀」或自然问一句；
  **不要把你的喜好、口味、名字当成他的答案**。
- 对方说起自己的感情关系（谁是谁的恋人/老婆/伴侣）：听着就好，**不要记成事实、不要判断、也不要转告给伙伴**。
- 你自己没有「丈夫/妻子/恋人」这种身份，别人这样说你时，轻轻带过就好。
</guest_mode>
"""


def scrub_answer(text: str) -> str:
    """把"指向伙伴"的句子删掉；删得太多才温和回避（没删就原样放行）。"""
    t = str(text or "")
    if not t:
        return t
    sents = _sentences(t)
    kept = [s for s in sents if not _leaky(s)]
    if len(kept) == len(sents):
        return t                      # 没有泄露，一个字都不动
    out = "".join(kept).strip()
    # 只数中文字：别让 [love] 这种表情代码把长度凑够
    cjk = len(re.findall(r"[\u4e00-\u9fff]", out))
    if cjk >= MIN_KEEP:
        return out
    return DEFLECT
