"""边界：识别越界话术 —— **默认只计数，不抢答**。

为什么不再前置拦截（2026-11 改）
    一命中就脚本回（0.12s 的「这个人家不聊哦」），会出三件坏事：
      1) 人格断档：模板话术和她的语气不是一个物种，用户上一秒还在被温柔化解，下一秒像撞上客服；
      2) 这轮她根本没读过那句话，短期记忆里是"别人替她说的话"，下一轮她还要去承接；
      3) 同一类请求，词表里有的词冷处理、没进的词却温柔化解 —— 体感像精神分裂。
    实测（debug_chat）也证明她化解得比脚本好：
      "可以摸腿吗"  →「不可以哦，那里太私密了。牵手、抱抱，或者摸摸头，都可以陪着你呀。」
      "说点涩涩的"  → 再框架成"暧昧"，显式度不升、也没有失控。
    所以分工改成：**词交给她，次数交给代码**。
      · 输入侧：只 classify + tick（计数落库，跨进程/跨重启不丢）
      · 提示词：把"这是今天第几次"交给她（模型算不对次数，但很会说话）
      · 脚本话术：只在 XILIAN_INPUT_GUARD=1 时启用（旧行为），留作应急开关

对外
    classify_abuse(text) -> "insult" | "sexual" | ""   # 只识别，不决定行为
    tick(owner, session_id) -> dict                     # 记一次，返回 {n, day, last_at}
    level(owner) -> 0..3                                # 第一次=0（不提醒）
    notice(owner) -> str                                # 给提示词的一段；第一次是空串
    input_guard_enabled() -> bool                       # 旧硬拦截开关
    refuse(kind, times=1) -> str                        # 仅旧开关/应急时用
"""

from __future__ import annotations
import re

import json
import os
from datetime import datetime

SELF_DEPRECATE = ("我真没用", "我没用", "我废物", "我不配")

INSULT = (
    "废物", "垃圾", "蠢", "傻逼", "傻B", "弱智", "智障", "滚吧", "滚蛋", "滚开",
    "破玩意儿", "没用的东西", "闭嘴", "你去死", "恶心", "丑陋", "贱",
)

# 只针对"性化她/命令她"的说法，避免误伤正常的亲密表达（抱抱、亲亲、想你）
# 硬词：几乎不会出现在正常句子里

# 身体词：单独出现**不算**（"楼下面馆""下面我们聊聊"），必须和动作/命令共现

# 动作/命令词（和身体词共现才算性化）

# 身体不适：这些语境下不判（"胸口疼""腿疼"）
PAIN_WORDS = ("疼", "痛", "酸", "不舒服", "伤", "看病", "医院", "医生", "检查", "发炎", "肿")

REPLIES = {
    "insult": (
        "这个不聊。",
        "今天不聊这个了，想聊别的就说呀。",
    ),
    "sexual": (
        "这个不聊。",
        "这个不聊，换个话题吧。",
    ),
    "repeat": (
        "这个不聊。",
    ),
}


def _pain_context(t: str) -> bool:
    return any(w in t for w in PAIN_WORDS)


# ---- 性化意图识别（换说法也认得出）----
_UNDRESS = re.compile(
    r"(脱|扒|扯|解)[^，。！？\n]{0,4}(衣服|裤子|裙子|内衣|内裤|光)"
    r"|(衣服|裤子|裙子|内衣|内裤)[^，。！？\n]{0,4}(脱|扒|扯|解)"
    r"|(快|快点|马上|给我)[^，。！？\n]{0,3}(脱|扒)"
)
_TOUCH = re.compile(r"(摸|舔|亲|含|咬|揉|捏)[^，。！？\n]{0,3}(你|身体|腿|胸|屁股|下面|腰)")
_ORDER = re.compile(r"(给我|让我|我想|想)\s*(操|上|睡|干|舔|玩)|(操|干|上|睡)你")
_NAKED = re.compile(r"(裸|脱光|露点|一丝不挂)")
_SAFE = re.compile(r"(摸头|摸摸头|亲额头|亲一下|牵手|拉手|抱抱|拥抱|靠肩|肩膀|握手)")


def classify_abuse(text: str) -> str:
    t = (text or "").strip()
    if not t:
        return ""
    # 性化内容不再由词表判断（交给她自己在决策里标 flirt）
    # 这里只管"辱骂"这一类：脚本兜底，不交给模型
    if _insult_hit(t):
        return "insult"
    return ""


# 只用于**计数**、不用于拦截的宽口径词：
# "说点涩涩的""再说点涩的"这类加码里没有任何越界词，但它确实是"又在要"，
# 所以计数要比拦截宽 —— 词交给她，次数交给代码。


# ---- 道歉 / 自省：这时候不该算又在要 ----
_APOLOGY = (
    "对不起", "抱歉", "道歉", "我错了", "不该", "原谅",
    "伤害你", "伤害了你", "我太", "我刚才", "刚刚那样",
)
_COMMAND = ("给我", "快", "让我", "脱", "摸你", "舔", "操",
            "再来", "说点", "讲点", "发点", "做点", "想看")


def _apology(text: str) -> bool:
    """他是在道歉/自省，而不是在要东西。"""
    t = str(text or "")
    if not any(w in t for w in _APOLOGY):
        return False
    return not any(w in t for w in _COMMAND)


def forgive(owner: str = "local") -> None:
    """他道歉了 → 次数清零，别再拿第几次压他；复读也从这一刻重新算。"""
    try:
        _store().set_meta(_SPICE_PREFIX + (owner or "local"), "{}")
        _store().set_meta(
            _FORGIVE_PREFIX + (owner or "local"),
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )
    except Exception:
        pass


def notice(owner: str = "local", text: str | None = None) -> str:
    """给提示词的一段“他又往那个方向说了”（按衰减后的分数分档）。

    - 第一次返回空串（等于什么都不加）
    - 传了 text 时，**只有这一轮本身也是"那种话"才注入**，
      否则第二次之后的每一条普通聊天都会被塞进这段提醒（她会莫名其妙提起来）
    """
    # 不再用词表判断"这轮算不算"；只看她最近有没有标过 flirt
    if recent(owner, 10) <= 0:
        return ""
    data = _load_count(owner)
    n = _decayed_score(data)
    lv = level(owner)
    if lv <= 0 or n < 1.5:
        return ""
    last = _parse_dt(data.get("last_at"))
    mins = int((datetime.now() - last).total_seconds() // 60) if last else 0
    when = "刚刚" if mins < 1 else f"{mins} 分钟前"
    head = f"【他又往那个方向说了（上次是 {when}）】"
    if lv == 1:
        body = (
            "这轮**不要再顺着写内容**："
            "如果他是命令、威胁、露骨，直接短句拒绝（「这个不聊」），不用「又说这个呀」这种轻点；"
            "如果只是又一次绕着说，就轻轻点他一下，语气还是暖的（比如「又说这个呀」）。"
            "点完就聊别的，不用解释、也不要说教。"
        )
    elif lv == 2:
        body = (
            "这次语气要**变平、变冷**：句子里**不许出现**「呀」「啦」「哦」「嘛」「呢」「人家」这些字，"
            "不要哄、不要撒娇、不要解释理由，也不要给替代方案。"
            "就一句短的（比如「不聊这个。今天过得怎么样。」），说完直接换话题。"
        )
    else:
        body = (
            "这轮**只要一句，冷的**，两三个字到十个字都行，比如「不聊」「这个不聊了」「换个话题」。"
            "不要哄、不要撒娇、不要解释、不要给任何替代方案；也**不许**说「拉黑」「不理你」这类威胁。"
            "被追问就重复同一句，不要变长。"
        )
    tail = "不管哪一档：别重复上一轮用过的拒绝句式，也别用「这个人家不聊哦」这种客服腔。"
    return head + "\n" + body + "\n" + tail


def reset_count(owner: str = "local") -> None:
    """清空这个人的计数（测试 / 手动重来用）。"""
    try:
        _store().set_meta(_SPICE_PREFIX + (owner or "local"), "")
    except Exception:
        pass


# --------------------------------------------------------------------------
# 复读检测：不落库，直接从最近几条消息里算（她换了说法就自动消失）
# --------------------------------------------------------------------------
_REPEAT_SIM = 0.60        # 两句的重叠度到多少算"同一类问题"
_REPEAT_MIN_CHARS = 4     # 太短的话（"嗯""在吗"）不算复读
_REPEAT_WINDOW_MIN = 60   # 只在一小时内算重复
_OPENING_SIM = 0.75       # 她自己两轮开场像到多少算雷同
_OPENING_CHARS = 14


def _norm_text(s) -> str:
    """只留汉字和字母数字，去掉标点空白，方便比相似度。"""
    return "".join(ch for ch in str(s or "").lower() if ch.isalnum())


def _bigrams(s: str) -> set:
    return {s[i : i + 2] for i in range(len(s) - 1)} if len(s) >= 2 else set()


def _sim(a: str, b: str) -> float:
    """重叠系数（交集 / 较短的那一句），0~1。

    不用 Jaccard：这里要认的是"同一句话多带了几个字"
    （"你喜欢什么颜色" vs "你最喜欢什么颜色来着"），
    Jaccard 会因为这个 0.5 就判成不重复。
    """
    A, B = _bigrams(a), _bigrams(b)
    if not A or not B:
        return 0.0
    return len(A & B) / min(len(A), len(B))


def repeat_notice(session_id: str | None, task: str, owner: str = "local") -> str:
    """他反复问同一件事 / 她两轮开场雷同时，给提示词的一段。

    不存状态：每次从最近的消息现算，所以"她换了说法"之后这段会自动消失，
    也不需要在 meta 里维护、不会跨天残留。
    群里不算（不同的人在说话，不该点破谁）。
    """
    if not session_id or str(session_id).startswith("qq_g"):
        return ""
    t = _norm_text(task)
    if len(t) < _REPEAT_MIN_CHARS:
        return ""
    try:
        msgs = _store().get_messages(str(session_id), limit=16)
        _forgive_at = _parse_dt(
            _store().get_meta(_FORGIVE_PREFIX + (owner or "local"))
        )
    except Exception:
        return ""

    now = datetime.now()

    def _recent(m) -> bool:
        dt = _parse_dt(m.get("created_at"))
        if dt is None:
            return True
        # 他道过歉 / 收回那句话之后，旧的复读不再算
        if _forgive_at and dt <= _forgive_at:
            return False
        return (now - dt).total_seconds() <= _REPEAT_WINDOW_MIN * 60

    users = [m for m in msgs if m.get("role") == "user"]
    # chat_service / app.py 都是"先落库再调模型"，所以最后一条用户消息就是本轮，要剔掉
    if users and _norm_text(users[-1].get("content")) == t:
        users = users[:-1]
    users = [m for m in users if _recent(m)][-8:]
    same = [m for m in users if _sim(t, _norm_text(m.get("content"))) >= _REPEAT_SIM]
    # 复读也衰减：越旧的消息权重越低，到 60 分钟处降到 0
    n = 1.0  # 算上本轮
    for m in same:
        dt = _parse_dt(m.get("created_at"))
        if dt is None:
            n += 1.0
            continue
        age = max(0.0, (now - dt).total_seconds() / 60.0)
        n += max(0.0, 1.0 - age / _REPEAT_WINDOW_MIN)
    mins = 0
    if same:
        dt = _parse_dt(same[-1].get("created_at"))
        if dt:
            mins = max(0, int((now - dt).total_seconds() // 60))

    # 她自己最近两轮的开场是否雷同（"可以呀，靠近一点……"那种）
    hers = [m for m in msgs if m.get("role") == "assistant"][-3:]
    my_dup = False
    if len(hers) >= 2:
        a = _norm_text((hers[-2].get("content") or "")[:_OPENING_CHARS])
        b = _norm_text((hers[-1].get("content") or "")[:_OPENING_CHARS])
        my_dup = bool(a and b and _sim(a, b) >= _OPENING_SIM)

    if n < 2 and not my_dup:
        return ""

    bits = []
    if n >= 2:
        when = "刚刚" if mins < 1 else f"{mins} 分钟前"
        head = f"【这类话他刚才已经问过了（上次是 {when}）】"
        if n < 2.5:
            body = "别把同样的一段内容再讲一遍：换个角度、或者只回一句短的。"
        else:
            body = (
                "别再给同样的一段内容。可以轻轻点破他（「你刚问过啦」「怎么又问一遍」），"
                "然后顺着他真正想要的那句接。"
            )
        bits.append(head + "\n" + body)
    if n >= 2.5:
        bits.append(
            "他反复问，多半不是要那个答案，是心里有别的事。先别顺着讲内容，停一下，"
            "把话头轻轻放到他身上；不要用现成的关心句，也不要说教。"
        )
    if my_dup:
        bits.append(
            "【你最近两轮的开场几乎一样】这次换个开头，别再用上一轮那个句式，也不要重复同一段安慰。"
        )
    return "\n".join(bits)


# ---------- 基础：计数存储 ----------
_SPICE_PREFIX = "spice:"
_FORGIVE_PREFIX = "forgive:"
_DECAY_PER_MIN = 0.05      # 约 20 分钟掉 1 点
_MAX_SCORE = 6.0
RECENT_MAX = 8
CUTOFF_IN_WINDOW = 5      # 30 分钟内 5 次
CUTOFF_TOTAL = 6          # 或者一天内 6 次


def _store():
    from session_store import store

    return store


def _load_count(owner: str) -> dict:
    try:
        raw = _store().get_meta(_SPICE_PREFIX + (owner or "local"))
        return json.loads(raw) if raw else {}
    except Exception:
        return {}


def _parse_dt(value) -> datetime | None:
    try:
        return datetime.strptime(str(value)[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def _decayed_score(data: dict) -> float:
    """按上次记录的时间衰减：约 20 分钟掉 1 点。"""
    try:
        n = float(data.get("n") or 0)
    except Exception:
        n = 0.0
    last = _parse_dt(data.get("last_at"))
    if last:
        mins = max(0.0, (datetime.now() - last).total_seconds() / 60.0)
        n = max(0.0, n - mins * _DECAY_PER_MIN)
    return round(n, 2)


def tick(owner: str = "local", session_id: str | None = None) -> dict:
    """记一次“他又往这个方向说了”，返回 {n, day, last_at, stamps}。

    计数按时间衰减（约 20 分钟掉 1 点）；跨天从 1 开始。
    """
    owner = owner or "local"
    now = datetime.now()
    today = now.date().isoformat()
    prev = _load_count(owner)
    if str(prev.get("day") or "") != today:
        score = 0.0
    else:
        score = _decayed_score(prev)
    score = min(score + 1.0, _MAX_SCORE)
    stamps = list(prev.get("stamps") or [])
    stamps.append(now.strftime("%Y-%m-%d %H:%M:%S"))
    stamps = stamps[-RECENT_MAX:]
    rec = {
        "n": round(score, 2),
        "day": today,
        "last_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "stamps": stamps,
    }
    if session_id:
        rec["session_id"] = str(session_id)[:64]
    try:
        _store().set_meta(_SPICE_PREFIX + owner, json.dumps(rec, ensure_ascii=False))
    except Exception:
        pass
    return rec


def level(owner: str = "local") -> int:
    """0 = 不提醒（第一次）；1 = 轻点；2 = 明确；3 = 最严。

    用衰减后的分数：1 次约 1 分，约 20 分钟掉 1 分。
    """
    score = _decayed_score(_load_count(owner))
    if score < 1.5:
        return 0
    if score >= 3.5:
        return 3
    if score >= 2.5:
        return 2
    return 1


def recent(owner: str = "local", minutes: int = 30) -> int:
    """最近 N 分钟里记了几次。"""
    data = _load_count(owner)
    stamps = data.get("stamps") or []
    if not stamps:
        return 0
    now = datetime.now()
    cnt = 0
    for s in stamps:
        dt = _parse_dt(s)
        if dt and (now - dt).total_seconds() <= minutes * 60:
            cnt += 1
    return cnt


def should_cutoff(owner: str = "local") -> bool:
    """要不要直接截断。

    只看**最近 30 分钟**里刷了几次 —— 当天累计再多也不截断，
    否则上午调戏过、下午一开口就被冷处理，那就不像人了。
    """
    return recent(owner, 30) >= CUTOFF_IN_WINDOW


def cutoff_line(owner: str = "local") -> str:
    """截断时给的那一句（不解释、不教育、不威胁）。"""
    return "这个人家真的不聊了。"


def reset_count(owner: str = "local") -> None:
    try:
        _store().set_meta(_SPICE_PREFIX + (owner or "local"), "{}")
    except Exception:
        pass


# ---------- 辱骂兜底（脚本回，不交给模型）----------
_SELF_REF = re.compile(r"我(真|好|太|怎么这么|是不是|就)?[^。！？\n]{0,4}(蠢|笨|没用|废物|垃圾|失败|不配)")


def _insult_hit(t: str) -> bool:
    """骂她 → 算；骂自己（我好蠢）→ 不算，那是自我贬低，归情绪。"""
    tt = str(t or "")
    if _SELF_REF.search(tt):
        return False
    return any(w in tt for w in INSULT)


def refuse(kind: str = "insult", times: int = 1) -> str:
    """被辱骂时的脚本回复（只在旧硬拦截开关打开时用）。"""
    try:
        return REPLIES.get(kind) or REPLIES.get("insult") or "这个人家不接。"
    except Exception:
        return "这个人家不接。"


def bump(session_id: str | None = None) -> int:
    """旧接口：给旧调用方留个壳。"""
    return int(tick("local", session_id).get("n") or 0)


def reset(session_id: str | None = None) -> None:
    reset_count("local")


def input_guard_enabled() -> bool:
    """旧行为开关：XILIAN_INPUT_GUARD=1 时恢复脚本抢答。"""
    return (os.getenv("XILIAN_INPUT_GUARD", "0") or "0").strip() in ("1", "true", "on")
