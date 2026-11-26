"""事实的"新鲜度"：记下来的一件事，两周前的打算和一辈子的喜好不该一样重。

为什么
    11-25：他只是在说润唇膏还没买（"最近钱不够"），她聊起了两周前的买电脑。
    那条「买电脑预算：6000 元以内」当时还挂在 facts 里，跟今天记的一样新鲜。
    事实表只有 open/settled，**没有年龄**：20 天前的一次性打算，被当成"现在的事"。

做法
    · 按"这件事有多重要"分档，**默认会忘**：认不出的小事 14 天减半，约三周就不再主动提；
      吃喝这类随口念头 7 天；一次性打算 8 天；作息习惯 45 天；
      偏好/性格 一年；身份/名字/生日 十年；关系与称呼永久。
    · salience = 2^(-年龄/半衰期) × 类型权重 × 提过加成（30 天内提过才算，最多 ×1.5）；
    · salience < 0.3 视为"不新鲜"：不再进提示词（除非他明确问"你记得…"），
      也进不了"旧事回访"的候选；
    · 降级是**算出来的**：不写状态、不改表、不删数据。改规则、或它又被提起来，就自动回来。

    "按类型分档"不是白名单式地列举小事——恰恰相反，**认不出的一律当小事**，
    只有明确是身份/关系/偏好的才留得久。人本来就是这样记人的。

不做什么
    · 不把"不新鲜"当"假"：她问起时照样能说（只是不再主动端出来）。
    · 不动状态类事实的结账逻辑（那是 fact_touch/fact_settle 的事）。
    · 不按字数/情感在算：只看"这是什么类型的事"和"多久了"。
"""

from __future__ import annotations

import math
from datetime import date, datetime

# 类型 → (半衰期天数, 权重)
KINDS = {
    "relation": (10**9, 1.0),  # 关系与称呼：定了就定了，不会"过时"
    "core": (3650, 1.0),       # 身份/名字/生日/学校/家人：十年也还是这些
    "trait": (365, 1.0),       # 偏好/性格/长期愿望：可以喜欢很多年，但也会变
    "habit": (45, 0.9),        # 习惯/作息：一阵一阵的，两个月不提就该淡了
    "state": (21, 0.9),        # 当时的状态：睡眠、焦虑、心情、梦境
    "minor": (14, 0.8),        # 其他小事（没被归类的）：默认会忘，约三周淡出
    "task": (8, 1.0),          # 一次性打算：买电脑、装修、面试、报名…
    "trivia": (7, 0.8),        # 随口一句的念头：想吃炸鸡、想喝奶茶
}

TRIVIA_KEY_WORDS = (
    "想吃", "想喝", "想买", "好想", "馋", "零食", "想尝", "想看点",
)
TASK_KEY_WORDS = (
    "买", "预算", "用途", "内存", "配置", "装修", "搬", "面试", "考试", "报名",
    "体检", "上课", "剪辑", "准备", "打算", "计划", "要学", "想做",
)
STATE_KEY_WORDS = (
    "睡眠", "失眠", "焦虑", "压力", "心情", "情绪", "状态", "梦境", "近期",
    "昨晚", "今天", "最近", "身体", "头疼", "胃",
)
RELATION_KEY_WORDS = (
    "称呼", "关系", "亲密", "边界", "相处", "定位", "心意", "愿望", "恋爱",
)
CORE_KEY_WORDS = (
    "身份", "名字", "生日", "职业", "工作", "学校", "专业", "家乡", "家人",
    "父母", "年龄", "城市", "所在地",
)
HABIT_KEY_WORDS = (
    "习惯", "每天", "经常", "总是", "睡前", "夜里", "平时", "作息", "日常",
)
TRAIT_KEY_WORDS = (
    "偏好", "喜欢", "喜好", "性格", "忌口", "兴趣", "长期", "梦想", "人生观",
    "价值观", "社交", "表达", "态度", "恐惧", "害怕", "内心", "记忆", "童年",
)
EMOTION_KEY_WORDS = ("噩梦",)

LIVE_THRESHOLD = 0.3
MENTION_WINDOW_DAYS = 30
MENTION_BOOST = 0.15
MENTION_CAP = 1.5


def _days_since(stamp, today: date | None = None) -> int:
    day = today or date.today()
    try:
        return max(0, (day - datetime.strptime(str(stamp)[:10], "%Y-%m-%d").date()).days)
    except Exception:
        return 0


def kind_of(item: dict) -> str:
    """这条事实是哪一类（relation / core / trait / habit / state / minor / task / trivia）。

    分类**只看键名**（键名是抽取时给它贴的标签，比自由文本的值可靠）。
    值只用来兜一个强信号：吃喝这类念头（"想吃炸鸡"）。
    这样不会因为值里出现"学校"就把"近期梦境"当成身份，
    也不会因为值里出现"称呼"就把"逗人习惯"当成关系（都真发生过）。
    """
    key = str((item or {}).get("key") or "").split("::")[-1]
    value = str((item or {}).get("value") or "")

    # "长期"优先：正在长期做的事，不该按一次性打算过期
    if "长期" in key:
        return "trait"
    if any(w in key for w in RELATION_KEY_WORDS):
        return "relation"
    if any(w in key for w in CORE_KEY_WORDS):
        return "core"
    if any(w in key for w in EMOTION_KEY_WORDS) or any(w in key for w in STATE_KEY_WORDS):
        return "state"
    if any(w in key for w in TRIVIA_KEY_WORDS) or any(w in value for w in TRIVIA_KEY_WORDS):
        return "trivia"
    if any(w in key for w in TASK_KEY_WORDS):
        return "task"
    if any(w in key for w in HABIT_KEY_WORDS):
        return "habit"
    if any(w in key for w in TRAIT_KEY_WORDS):
        return "trait"
    # 认不出的按"小事"算：人本来就会淡忘没被反复提起的事。
    # 她问起时照样记得（只是不再主动端出来）。
    return "minor"


def age_days(item: dict, today: date | None = None) -> int:
    return _days_since((item or {}).get("updated_at"), today)


def salience(item: dict, today: date | None = None) -> float:
    """0~1.5 的"还值不值得端出来"。"""
    kind = kind_of(item)
    half_life, weight = KINDS[kind]
    age = age_days(item, today)
    try:
        score = math.pow(2.0, -age / float(half_life)) * weight
    except Exception:
        score = 0.0
    # 最近提过 → 说明还在你们之间活着，给一点加成（太久没提就不算）
    mentions = int((item or {}).get("mentions") or 0)
    if mentions > 0:
        gap = _days_since((item or {}).get("last_mentioned"), today)
        if gap <= MENTION_WINDOW_DAYS:
            score *= min(MENTION_CAP, 1.0 + MENTION_BOOST * mentions)
    return round(min(score, 1.5), 3)


def live(item: dict, today: date | None = None) -> bool:
    """还该不该主动端出来（进提示词 / 进回访候选）。"""
    return salience(item, today) >= LIVE_THRESHOLD


def label(item: dict, today: date | None = None) -> str:
    """给提示词用的"时间感"后缀（新事实返回空）。"""
    age = age_days(item, today)
    if age < 7:
        return ""
    kind = kind_of(item)
    if kind == "task":
        weeks = age // 7
        when = f"{weeks} 周前" if weeks >= 1 else f"{age} 天前"
        return f"（{when}的打算，可能已经过去了，别当成现在的计划）"
    if kind == "state":
        return "（当时的状态，可能已经变了）"
    if kind == "trivia":
        return "（当时随口说的，现在不一定还想）"
    if kind == "habit":
        return "（前阵子的习惯，可能不是每天都这样了）"
    if kind == "minor":
        return "（前阵子的小事，不一定还作数）"
    if age >= 30:
        return f"（{age // 30} 个月前记的）"
    return ""


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")

    from datetime import date as _d

    today = _d.today()
    samples = [
        {"key": "买电脑预算", "value": "6000元以内，最多8000", "updated_at": "2026-11-05"},
        {"key": "买电脑用途", "value": "学习用", "updated_at": "2026-11-05"},
        {"key": "睡眠状况", "value": "最近睡得挺好", "updated_at": "2026-11-14"},
        {"key": "喜欢的颜色", "value": "粉色", "updated_at": "2026-10-01"},
        {"key": "称呼", "value": "他叫人家昔涟", "updated_at": "2026-08-01"},
        {"key": "发型习惯", "value": "睡前扎小辫子", "updated_at": "2026-11-14"},
        {"key": "正在长期做的事", "value": "可能要学剪辑", "updated_at": "2026-11-05"},
    ]
    for s in samples:
        print(
            f"{s['key']:10} {kind_of(s):8} age={age_days(s, today):3} "
            f"salience={salience(s, today):.2f} live={live(s, today)} {label(s, today)}"
        )
