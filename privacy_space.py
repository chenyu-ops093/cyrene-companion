"""他没想讲的私事：不追问、不猜、不暗示，也不借玩笑劝他交底。

P1-I（2026-12-17）
    证据：他说"明晚的事我想自己留着"，她先答应、下一句又"有点心虚"；
    他说不想讲散步去哪，她又说"回来可以告诉她"；他心疼她，被猜成
    "有什么舍不得、又不敢承认的东西"。

设计（2026-12-17 晚复核调整）
    · 三种状态分开记：privacy（不想透露这件事）/ no_guess（别猜我的心思）
      — 安静请求是单轮的，由 state_arbiter 的 wants_quiet 管，不存这里
    · 只有他**明确**说不想讲时才记；30 分钟自己散；他主动说"算了，还是告诉你"
      → 立刻解除
    · 记一个短 topic（最多 16 字）只用来判断"后来的回访/问题是不是还绕着这件事"，
      不写进提示词，免得又变成她复述的素材
    · 状态按 owner(+会话) 存，走 json_store（原子写 + 备份 + 锁）
    · 安全（危机）另走独立逻辑，这里不管
"""

from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import json_store  # noqa: E402

STATE = BASE / "privacy_space.json"
TTL_MINUTES = 30

_DEFAULT = dict

# "这件事我不想讲"——除了旧词，补上"就不说了 / 留一点自己的空间"这类说法
_DECLINE = (
    "不想说", "不想讲", "不想告诉你", "想自己留着", "自己留着", "保密",
    "先不聊", "暂时不说", "别问", "不问这个", "不方便说", "私事", "以后再说",
    "不想提", "保留一下", "说的不是我", "就不说了", "不说了这件事",
    "就不讲了", "先不讲了", "自己的空间", "留点空间", "留一点自己的空间", "想留一点",
)

# "别猜我心里在想什么 / 我只是心疼你"——不是不想说，是不想被分析
_GUESS = (
    "别猜我", "别猜我心里", "别猜我在想", "别猜了", "别推测我", "别分析我",
    "我只是心疼你", "没有别的意思", "不是你想的那样", "别多想",
)

# 他改主意了
_RELEASE = re.compile(
    r"(算了[，, ]*(?:我)?(?:还是)?(?:说|告诉)|想告诉你|告诉(?:给)?你吧|可以(?:跟你)?说了|"
    r"我还是说(?:出来|给你听)|说给你听吧|不用瞒了|我告诉你吧)"
)

# 从拒绝句里抠一个短 topic（只做作用域判断，不进提示词）
_TOPIC_MARKERS = (
    "想自己留着", "自己想留着", "不想说", "不想讲", "不想告诉你", "不想提",
    "保密", "别问", "暂时不说", "先不聊", "以后再说", "就不说了", "留一点自己的空间",
    "留点空间", "自己的空间",
)


def declines(task: str) -> bool:
    """这一句是不是在说"这件事我不想讲"。"""
    t = str(task or "")
    return bool(t) and any(w in t for w in _DECLINE)


def guess_refusal(task: str) -> bool:
    """这一句是不是在说"别猜我的心思"。"""
    t = str(task or "")
    return bool(t) and any(w in t for w in _GUESS)


def released(task: str) -> bool:
    return bool(_RELEASE.search(str(task or "")))


def _key(owner, scope) -> str:
    o = str(owner or "local")
    s = str(scope or "").strip()
    return f"{o}|{s}" if s else o


def _topic(task: str) -> str:
    t = str(task or "").strip()
    cut = len(t)
    for m in _TOPIC_MARKERS:
        i = t.find(m)
        if i >= 0:
            cut = min(cut, i)
    head = t[:cut].strip("，,。.！!？?、；;：: 我")
    parts = [p for p in re.split(r"[，,。；;！!？?\s]+", head) if p]
    topic = parts[-1] if parts else head
    return topic[:16]


def _default() -> dict:
    return {}


def _rec(owner, scope, now: datetime | None = None) -> dict | None:
    d = json_store.load(STATE, _default()) or {}
    raw = d.get(_key(owner, scope))
    if not raw:
        return None
    if isinstance(raw, str):        # 兼容旧格式：只有时间戳
        raw = {"at": raw, "kind": "privacy", "topic": ""}
    if not isinstance(raw, dict):
        return None
    at = str(raw.get("at") or "")
    if not at:
        return None
    try:
        when = datetime.strptime(at[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None
    now = now or datetime.now()
    if now - when > timedelta(minutes=TTL_MINUTES):
        return None
    return raw


def note(owner: str, task: str, scope: str | None = None) -> str:
    """他这一句明确说不想讲 / 别猜心思 → 记一笔；他改主意 → 清掉。"""
    t = str(task or "")
    key = _key(owner, scope)
    if released(t):
        json_store.update(STATE, lambda d: {k: v for k, v in d.items() if k != key}, _default())
        return "released"
    if declines(t):
        kind = "privacy"
    elif guess_refusal(t):
        kind = "no_guess"
    else:
        return ""
    # 已经在"这件事不想讲"里：别猜心思是它的一部分，别被"别猜"覆盖掉
    if kind == "no_guess":
        try:
            cur = _rec(owner, scope) or {}
            if cur.get("kind") == "privacy":
                return "privacy"
        except Exception:
            pass
    rec = {
        "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "kind": kind,
        "topic": _topic(t) if kind == "privacy" else "",
    }
    json_store.update(STATE, lambda d: {**d, key: rec}, _default())
    return kind


def clear(owner: str, scope: str | None = None) -> None:
    key = _key(owner, scope)
    json_store.update(STATE, lambda d: {k: v for k, v in d.items() if k != key}, _default())


def active(owner: str, kind: str | None = None, scope: str | None = None,
           now: datetime | None = None) -> bool:
    rec = _rec(owner, scope, now=now)
    if not rec:
        return False
    if kind and rec.get("kind") != kind:
        return False
    return True


def active_any(owner: str, now: datetime | None = None) -> bool:
    """这个人的任意会话里有没有未过期的隐私/别猜状态（主动消息用）。"""
    owner = str(owner or "local")
    d = json_store.load(STATE, _default()) or {}
    for k, raw in d.items():
        if k != owner and not str(k).startswith(owner + "|"):
            continue
        if isinstance(raw, str):
            raw = {"at": raw}
        if not isinstance(raw, dict):
            continue
        at = str(raw.get("at") or "")
        try:
            when = datetime.strptime(at[:19], "%Y-%m-%d %H:%M:%S")
        except Exception:
            continue
        if (now or datetime.now()) - when <= timedelta(minutes=TTL_MINUTES):
            return True
    return False


def get(owner: str, scope: str | None = None, now: datetime | None = None) -> dict | None:
    return _rec(owner, scope, now=now)


def hint(owner: str, scope: str | None = None, now: datetime | None = None) -> str:
    rec = _rec(owner, scope, now=now)
    if not rec:
        return ""
    if rec.get("kind") == "no_guess":
        return (
            "\n\n【他不是这个意思】他刚说过「别猜我心里在想什么 / 我只是心疼你」。\n"
            "· 别替他编没说出口的动机，别问「你是不是藏着什么」；他说出来的才算。\n"
            "· 可以收下他的关心，或说说你今天身边的小事；不用反过来分析他。\n"
        )
    return (
        "\n\n【他没想讲的私事】他刚说过有件事想自己留着、不想讲。\n"
        "· 别追问，别绕着问，也别猜他藏着什么（不说『心虚』『舍不得』『不敢承认』）；也别拿玩笑劝他交底。\n"
        "· 拒绝细节不是拒绝聊天：可以聊点别的，或说说你今天身边的小事（窗台、天气、读到的一句）。他主动提起时再听。\n"
    )


_CHAR_SKIP = set("的那这那只个吗呢吧啊呀你我的了是在有和与也就都还")


def _chars(s: str) -> set[str]:
    return {c for c in str(s or "") if c not in _CHAR_SKIP and (("\u4e00" <= c <= "\u9fff") or c.isalnum())}


def relates(owner: str, text: str, scope: str | None = None, now: datetime | None = None) -> bool:
    """这段文字（比如一条回访候选）是不是还绕着之前那件私事。

    没记 topic 时只能保守地算"相关"；记了 topic 就看字面是否有足够重合。
    """
    rec = _rec(owner, scope, now=now)
    if not rec:
        return False
    topic = str(rec.get("topic") or "")
    if not topic:
        return True
    return len(_chars(topic) & _chars(text)) >= 2
