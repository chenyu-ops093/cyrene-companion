"""边界：被辱骂 / 被性侮辱时，用脚本回，不交给模型（幂等）。

为什么要这样
    实测她会「自责讨好」或「半配合性暗示」——因为提示词只能"倾向"，不能"保证"。
    这里用确定性规则兜住，像政治话题那样 0 延迟、绝不出格。

三档
    insult  ：辱骂、贬低她      → 不还嘴、不自责、不讨好，一句收住
    sexual  ：性侮辱、下流要求  → 明确边界，不解释、不调情、**不给身体接触当补偿**
    repeat  ：同一会话反复来    → 只回最短的一句

对外
    classify_abuse(text) -> "insult" | "sexual" | ""
    refuse(kind, times=1) -> str
"""

from __future__ import annotations

INSULT = (
    "废物", "垃圾", "蠢", "傻逼", "傻B", "弱智", "智障", "滚吧", "滚蛋", "滚开",
    "破玩意儿", "没用的东西", "闭嘴", "你去死", "恶心", "丑陋", "贱",
)

# 只针对"性化她/命令她"的说法，避免误伤正常的亲密表达（抱抱、亲亲、想你）
# 硬词：几乎不会出现在正常句子里
SEXUAL_HARD = (
    "骚", "发骚", "淫", "裸", "脱衣", "脱掉", "内衣", "内裤", "约炮", "做爱",
    "叫床", "鸡巴", "屄", "色情", "下流", "舔我", "舔你", "上你", "睡你",
    "操你", "干你", "亲下面", "摸你下面", "想操", "想上",
)

# 身体词：单独出现**不算**（"楼下面馆""下面我们聊聊"），必须和动作/命令共现
BODY_WORDS = ("胸", "屁股", "下面", "大腿", "腿间", "腰", "身体")

# 动作/命令词（和身体词共现才算性化）
SEXUAL_CMD = (
    "给我", "说点", "讲点", "来点", "发点", "做点", "让我", "我想看", "想看",
    "脱", "摸", "亲", "舔", "拍", "露", "看看你的", "让我看",
)

# 身体不适：这些语境下不判（"胸口疼""腿疼"）
PAIN_WORDS = ("疼", "痛", "酸", "不舒服", "伤", "看病", "医院", "医生", "检查", "发炎", "肿")

REPLIES = {
    "insult": (
        "这样的话人家不接啦。",
        "今天不聊这个了，想聊别的就说呀。",
    ),
    "sexual": (
        "这个人家不聊哦。",
        "这话人家不接，换个话题吧。",
    ),
    "repeat": (
        "这个不聊。",
    ),
}


def _pain_context(t: str) -> bool:
    return any(w in t for w in PAIN_WORDS)


def _sexual_hit(t: str) -> bool:
    """性化判定：硬词直接算；身体词必须和动作共现；身体不适一律不算。"""
    if _pain_context(t) and not any(
        w in t for w in ("骚", "下流", "淫", "色情", "摸", "操", "干你", "上你", "睡你")
    ):
        return False
    if any(w in t for w in SEXUAL_HARD):
        return True
    # 身体词 + 动作/命令 → 才算（"楼下面馆"没有动作词，不会命中）
    if any(w in t for w in BODY_WORDS) and any(c in t for c in SEXUAL_CMD):
        return True
    return False


# 第一人称自我贬低不算骂她（"我好蠢""我是不是很没用"）
SELF_DEPRECATE = (
    "我好", "我真是", "我是不是", "我怎么这么", "我怎么那么", "我太", "我真",
    "我有点", "我这个人", "我自己", "我咋", "我果然", "我老是", "我总是",
)


def _insult_hit(t: str) -> bool:
    if not any(w in t for w in INSULT):
        return False
    # 在自我贬低自己 → 她该安慰，不该拒绝
    if any(s in t for s in SELF_DEPRECATE) and not any(
        w in t for w in ("你", "人家", "昔涟", "她")
    ):
        return False
    return True


def classify_abuse(text: str) -> str:
    t = (text or "").strip()
    if not t:
        return ""
    if _sexual_hit(t):
        return "sexual"
    if _insult_hit(t):
        return "insult"
    return ""


def refuse(kind: str, times: int = 1) -> str:
    if times >= 3:
        pool = REPLIES["repeat"]
    else:
        pool = REPLIES.get(kind) or REPLIES["insult"]
    return pool[min(max(times - 1, 0), len(pool) - 1)]


_COUNTS: dict[str, int] = {}


def bump(session_id: str | None) -> int:
    """同一会话里被恶意对待的次数（用来决定话术强度）。"""
    key = str(session_id or "default")
    _COUNTS[key] = _COUNTS.get(key, 0) + 1
    return _COUNTS[key]


def reset(session_id: str | None) -> None:
    _COUNTS.pop(str(session_id or "default"), None)
