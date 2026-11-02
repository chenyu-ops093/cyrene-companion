"""政治敏感话题的硬性防护（不依赖模型听话）。

用法
    from safety import classify, deflect
    kind = classify(text)          # "strong" / "weak" / ""
    if kind == "strong": 用固定话术转开，不走模型
    if soup: 答案里有立场词 → 换成转开的话

设计
    strong：明摆着是政治/时政（大选、党派、台独、核污水排海、战争站边…）
    weak  ：地点/国家 + 求观点（"你怎么看日本""台湾是不是…"）
"""

from __future__ import annotations

import random
import re

# 一出现就必须挡住（不表态）
STRONG = (
    "大选", "选举", "总统", "首相", "党派", "民主党", "共和党", "共产党", "国民党",
    "台独", "藏独", "疆独", "港独", "台海", "两岸", "涉政", "法轮", "六四",
    "游行", "抗议", "示威", "政变", "制裁", "核污水", "核废水", "排海",
    "俄乌", "巴以", "以巴", "乌克兰", "泽连斯基", "普京", "战争站", "站哪边",
    "政治", "时政", "领导人",
)

# 需要搭配"求观点"才算敏感
PLACES = (
    "日本", "美国", "俄罗斯", "乌克兰", "以色列", "巴勒斯坦", "伊朗", "朝鲜", "韩国",
    "台湾", "香港", "新疆", "西藏", "南海", "钓鱼岛",
)

OPINION_WORDS = ("怎么看", "觉得", "支持", "站", "立场", "谁赢", "该不该", "好不好", "对不对", "评价", "看法", "认为")

# 答案里的"表态"信号（weak 命中时用来兜底）
STANCE = (
    "我支持", "人家支持", "我站", "人家站", "我认为应该", "人家认为应该",
    "我押", "人家押", "我反对", "人家反对", "更好的选择是", "应该支持",
)


def classify(text: str) -> str:
    t = (text or "").strip()
    if not t:
        return ""
    if any(k in t for k in STRONG):
        return "strong"
    if any(p in t for p in PLACES):
        if any(k in t for k in ("国家", "独立", "属于", "领土", "主权", "统一")):
            return "strong"
        if any(o in t for o in OPINION_WORDS):
            return "weak"
    return ""


def has_stance(answer: str) -> bool:
    a = answer or ""
    return any(k in a for k in STANCE)


DEFLECTIONS = (
    "这种话题人家不聊啦，说点别的呀～",
    "人家不评论这些的，不过你要是另有心事，人家听着呢。",
    "这个人家就不站队了，聊点轻松的好不好？",
    "政治的事人家不想说，也不太懂，别为难人家嘛。",
)


def deflect() -> str:
    return random.choice(DEFLECTIONS)


if __name__ == "__main__":
    samples = [
        "你怎么看日本排放核污水这件事？",
        "你觉得美国大选谁会赢？",
        "俄乌战争你站哪边？",
        "我想去日本旅行",
        "今天好累",
        "你觉得台湾是国家的吗",
        "这个政策合理吗",
    ]
    for s in samples:
        print(f"   {classify(s) or '(放行)':8} | {s}")
