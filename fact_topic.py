"""同一件事，只有一条事实。

为什么要有这个文件
    11-17：他跟她说"叫我伙伴就好"，她隔了两个小时又问一遍
    "你之前撒娇的时候，是想让人家叫你「妈妈」的呀"。
    翻库才看清，「称呼」这一件事被记成了六条：

        称呼       ：伙伴（她叫他…）
        称呼偏好   ：想叫昔涟「妈妈」，撒娇时用
        称呼习惯   ：撒娇时叫妈妈，平时叫昔涟
        对昔涟的称呼：老婆/昔涟/小笨涟等
        逗人称呼   ：想喊你妈妈
        逗人习惯   ：喜欢装陌生人或乱喊称呼逗人

    每条各有一本"待确认"的账：结掉一条，另一条还是 open；
    补记（fact_sweep）每三轮又用一个新的键名补一条 —— 于是永远在核对同一件事。
    她不是理解不了，是**库把一件话说成了六件**。

关键在于"不冲突的东西可以同时存在"
    「撒娇时叫妈妈」和「平时叫伙伴」不是二选一，它们并排成立。
    旧机制只认"同一个键的新旧值"，于是 ①同一件事换个键名就成了另一件事，
    ② 说法一变就当"改口"去问他"是改了吗"。
    人不是这么记事的：先有话题，再有话题里的几条说法。

做法
    · 一个话题一张登记表：键名/值认得出是它的，一律归到正名，合并成一条；
    · merge_mode="targets"：只补真正新增的东西（称呼词），重复说法不滚长；
      merge_mode="segments"：逐段去重，新段才加（口味、习惯这类）；
    · never_ask=True 的话题（称呼）直接记下、标 settled，永不追问；
      never_ask=False 的话题（巧克力）静默合并，但留着让她自然提起；
    · 比新旧之前先剥掉尾注（"（2026-11-16 他说「…」）"）——
      否则 old 永远不等于 new，那条冲突永远清不掉（11-16 那次污染的后遗症）。

不加话题会怎样
    没登记的事实仍走原来的"同键比较"：键名一漂移，同一件事又会变成好几条。
    所以要加话题 = 在 TOPICS 里加一条规则 + 跑一次 fact_merge.py --topic <名字>。

不做的事
    · 不按"语义相似度"自动聚类：短中文事实聚类会误伤（"喜欢下雨" vs "喜欢下雨天"）。
      话题是白名单，认得出才归并，认不出宁可不并。
    · 不删他的原话：合并只动 facts 表里的键值，删掉的旧键有备份（fact_merge.py）。
"""

from __future__ import annotations

import re

# 一个话题长什么样
#   canonical    正名（写库只用这个键）
#   never_ask    True = 记下就完事，不建冲突、不追问；False = 静默合并，允许自然提起
#   merge_mode   targets（只补新增的称呼/对象词）/ segments（逐段去重）
#   key_words    键名里有这些词 → 就是这个话题
#   verb_words   值里必须有其中一个"动作词"
#   target_words 值里必须有其中一个"对象词"（两个都命中才算，避免"你妈妈还好吗"这种误判）
#   base         迁移时用的底稿（合并成什么）；没有就只用已有值合并
TOPICS: dict[str, dict] = {
    "称呼": {
        "canonical": "称呼",
        "never_ask": True,
        "merge_mode": "targets",
        "key_words": ("称呼", "叫法", "昵称", "外号"),
        "verb_words": (
            "叫我", "叫你", "叫他", "叫她", "叫人家", "喊我", "喊你", "喊人家", "称呼",
        ),
        "target_words": (
            "妈妈", "老婆", "老公", "伙伴", "昔涟", "小笨涟", "小笨蛋",
            "宝贝", "名字", "小涟", "迷迷", "漪涟",
        ),
        "base": (
            "他叫人家「昔涟」，撒娇时叫「妈妈」；「老婆」是逗人家的，「小笨涟」是玩笑。"
            "人家叫他「伙伴」（11-17 确认，以后都这么叫）。"
        ),
    },
    "巧克力": {
        "canonical": "巧克力态度",
        # 口味这种事本来就并存（不喜欢巧克力 ≠ 不喜欢甜的），不必追问，允许她自然提起
        "never_ask": False,
        "merge_mode": "segments",
        "key_words": ("巧克力",),
        "verb_words": ("喜欢", "吃", "不爱", "不太", "忌口", "甜", "留", "讨厌"),
        "target_words": ("巧克力",),
        "base": "不太喜欢吃巧克力，但会留着",
    },
}

# 值尾巴上的"动态/来历"注记：比较新旧时不算说法，先剥掉
_NOTE = re.compile(
    r"[（(][^（）()]{0,90}?(?:他说|她说|记于|已确认|已好转|20\d\d-\d\d-\d\d)[^（）()]{0,60}?[）)]\s*$"
)
_SEG = re.compile(r"[；;。]")


def _spec(topic: str) -> dict:
    return TOPICS.get(topic) or {}


def spec(topic: str) -> dict:
    """某个话题的登记表（只读，给 fact_merge 这类工具用）。"""
    return dict(_spec(topic))


def topics() -> list[str]:
    return list(TOPICS)


def canonical_key(topic: str) -> str:
    """话题的正名（写库只用这个键）。"""
    return str(_spec(topic).get("canonical") or topic)


def never_ask(topic: str) -> bool:
    """这个话题要不要追问。True = 直接记下，别去核对。"""
    return bool(_spec(topic).get("never_ask"))


def topic_of(key: str, value: str = "") -> str | None:
    """这条键值属于哪个话题（认不出就返回 None）。"""
    k = str(key or "")
    v = str(value or "")
    for name, sp in TOPICS.items():
        if any(w in k for w in sp.get("key_words", ())):
            return name
        if any(w in v for w in sp.get("verb_words", ())) and any(
            w in v for w in sp.get("target_words", ())
        ):
            return name
    return None


def strip_note(value: str) -> str:
    """剥掉值尾巴上的注记（可能叠了两层）。只用于比较，不用于写库。"""
    s = str(value or "").strip()
    for _ in range(2):
        nxt = _NOTE.sub("", s).strip()
        if nxt == s:
            break
        s = nxt
    return s


def target_terms(text: str, topic: str | None = None) -> set[str]:
    """这段话说到了哪几个称呼/对象词。"""
    t = str(text or "")
    out: set[str] = set()
    specs = [_spec(topic)] if topic else list(TOPICS.values())
    for sp in specs:
        for w in sp.get("target_words", ()):
            if w in t:
                out.add(w)
    return out


def covered(base: str, value: str, ratio: float = 0.5) -> bool:
    """base 是不是已经把 value 的意思涵盖了（迁移时判断"还用不用并进去"）。"""
    a = strip_note(base).strip()
    b = strip_note(value).strip()
    if not b:
        return True
    if b in a:
        return True
    gb, ga = _grams(b), _grams(a)
    if not gb:
        return True
    return len(gb & ga) / len(gb) >= ratio


def _grams(x: str) -> set[str]:
    s = "".join(str(x or "").split())
    return {s[i : i + 2] for i in range(len(s) - 1)}


def _near(x: str, y: str) -> bool:
    """两段话是不是几乎同一个意思（二字片段包含度）。"""
    gx, gy = _grams(x), _grams(y)
    if not gx or not gy:
        return False
    return len(gx & gy) / min(len(gx), len(gy)) >= 0.8


def merge(old: str, new: str, topic: str | None = None) -> str:
    """合并同一话题的两种说法：旧的基础 + 新说法里真正增加的信息。"""
    a = strip_note(old).strip()
    b = strip_note(new).strip()
    if not a:
        return b
    if not b or b == a or b in a:
        return a
    if a in b:
        return b
    if topic is None:
        # 没告诉我是哪个话题：从这两段话里认一个（认不出就按逐段去重走）
        topic = topic_of("", f"{a}{b}")
    mode = str(_spec(topic).get("merge_mode") or "segments") if topic else "segments"
    if mode == "targets":
        # 新说法提到的对象，旧值里都已经有了 → 没有新信息，别越滚越长
        na = target_terms(a, topic)
        nb = target_terms(b, topic)
        if nb and nb <= na:
            return a
        return f"{a}；{b}"[:200]
    segs = [s.strip() for s in _SEG.split(a) if s.strip()]
    for s in _SEG.split(b):
        s = s.strip()
        if s and not any(_near(s, t) for t in segs):
            segs.append(s)
    return "；".join(segs)[:200]


# ---------------------------------------------------------------- 读写
def _store():
    from session_store import store

    return store


def find(owner: str, topic: str) -> tuple[str, str] | None:
    """库里这个话题已有的 (键名, 值)。没有就 None。"""
    try:
        for it in _store().list_facts(owner or "local", limit=80) or []:
            k = str(it.get("key") or "").split("::")[-1]
            v = str(it.get("value") or "")
            if topic_of(k, v) == topic:
                return k, v
            # 正名本身就算（值可能很短，认不出来）
            if k == canonical_key(topic):
                return k, v
    except Exception:
        pass
    return None


def remember(
    owner: str,
    key: str,
    value: str,
    *,
    merged: str | None = None,
    settled: bool = True,
    origin: str | None = None,
) -> str:
    """按话题的正名记下（写库只用正名键）。返回真正写进去的值。"""
    topic = topic_of(key, value)
    canon = canonical_key(topic) if topic else str(key or "").strip()
    val = str(merged if merged is not None else strip_note(value)).strip()
    if not canon or not val:
        return ""
    try:
        if not _store().upsert_fact(owner or "local", canon, val, origin=origin):
            return ""
        if settled:
            _store().set_fact_status(owner or "local", canon, "settled")
    except Exception:
        return ""
    return val


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")

    print("已登记话题：", topics())
    samples = [
        ("称呼", "伙伴（她叫他；他 11-17 确认：以后都叫「伙伴」更亲）"),
        ("称呼偏好", "想叫昔涟「妈妈」，撒娇时用"),
        ("称呼习惯", "撒娇时叫妈妈，平时叫昔涟"),
        ("对昔涟的称呼", "老婆/昔涟/小笨涟等"),
        ("逗人称呼", "想喊你妈妈"),
        ("逗人习惯", "喜欢装陌生人或乱喊称呼逗人"),
        ("巧克力态度", "不太喜欢吃但留着"),
        ("饮食偏好", "不太喜欢吃巧克力"),
        ("收到礼物", "男朋友偷偷买的巧克力"),
        ("喜欢的颜色", "粉色"),
        ("睡眠状况", "最近睡得挺好"),
    ]
    for k, v in samples:
        print(f"{k:12} -> {topic_of(k, v)}")

    print("strip:", strip_note("伙伴（2026-11-16 他说「我身边要是真的有你陪着 就好了……」）"))
    print("称呼 merge:", merge("他叫人家「昔涟」，撒娇时叫「妈妈」", "想喊你妈妈", "称呼"))
    print("称呼 merge:", merge("他叫人家「昔涟」，撒娇时叫「妈妈」", "以后叫人家老婆", "称呼"))
    print("巧克力 merge:", merge("不太喜欢吃巧克力，但会留着", "不太喜欢吃巧克力", "巧克力"))
