"""短期安全跟进。只保存时间与"已经确认/还没确认"的那几件事；私聊与各群隔离。

2026-12-17 补：除了时间，还记一点短期结构化状态（用户明确说过什么：
一个人/有人陪/不安全/否认立即行动），好让下一轮只追问仍不明确的那一点，
别把整套安全问卷逐字重复。只记状态标签，不记原文；30 分钟自己过期。
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import crisis
import json_store

BASE = Path(__file__).resolve().parent
STATE = BASE / "crisis_state.json"
TTL_MINUTES = 30

# 只认当前实际在场。计划、愿望、远程联系不构成在场证明。
_ALONE = re.compile(
    r"^(?:就|只有|只剩)?(?:我)?(?:现在|目前)?一个人(?:啊|呢|了)?$|"
    r"我一个人|只剩我一个人|就我自己|自己一个|身边没人|身边没有人|旁边没人|没人陪|没有人陪|只有我"
)
_SOMEONE = re.compile(
    r"不是(?:自己)?一个人(?!的事|的问题|的错)|(?:身边|旁边|边上|周围)有人|有人(?:陪|看着|在旁|在身边)|"
    r"(?:朋友|家人|同学|室友)(?:就)?(?:在(?:我)?(?:旁边|身边|旁)|陪着我|在陪我)|"
    r"(?:我)?(?:和|跟)(?:朋友|家人|同学|室友)(?:在)?一起"
)
_NOT_PRESENT = re.compile(r"在路上|会有人|等有人|等朋友|等家人|电话|视频|网上|线上|远程|外地|还没到|等会|明天|希望|想要|要是|如果|以前|昨天")
_LEFT = re.compile(r"(?:朋友|家人|同学|室友|他们|他|她|后来)(?:刚刚?|已经|都|刚才)?(?:走了|离开了|不在了)")


def _company(s: str) -> str | None:
    """后续明确的变化覆盖前句。没有新信息时保留旧状态。"""
    result = None
    for clause in re.split(r"[，,。；;！!\n]|但是|不过", s):
        clause = clause.strip()
        if _LEFT.search(clause):
            result = "unknown"
        if _NOT_PRESENT.search(clause) or re.search(r"不想|不希望|[?？]|吗$|是不是|有没有|好想|希望|想有人|想找|想和|想跟", clause):
            continue
        if _ALONE.search(clause) and not re.search(r"不是(?:自己)?一个人", clause):
            result = "alone"
        elif _SOMEONE.search(clause) and not re.search(r"没人|没有|不在|没和|没跟|不跟|不和|不是和|不是跟", clause):
            result = "someone"
    return result


def _default() -> dict:
    return {}


def _rec(owner: str, expire: bool = True) -> dict | None:
    owner = owner or "local"
    try:
        d = json_store.load(STATE, _default()) or {}
        rec = d.get(owner) or {}
        if not isinstance(rec, dict):
            return None
        at = str(rec.get("at") or "")
        if not at:
            return None
        age = (datetime.now() - datetime.strptime(at, "%Y-%m-%d %H:%M:%S")).total_seconds() / 60
        if age >= TTL_MINUTES:
            if expire:
                clear(owner)
            return None
        return rec
    except Exception:
        return None


def _save(owner: str, rec: dict) -> None:
    owner = owner or "local"
    json_store.update(STATE, lambda d: {**d, owner: dict(rec)}, _default())


def _apply_known(rec: dict, text: str) -> None:
    s = str(text or "")
    known = rec.setdefault("known", {})
    if crisis.confirms_safety(s):
        known["safe"] = True
    elif crisis._UNSAFE_CLEAR.search(s) or crisis.UNSAFE_REPLY.fullmatch(s.strip()):
        known["safe"] = False
    company = _company(s)
    if company == "unknown":
        known.pop("alone", None)
        known.pop("someone", None)
    elif company:
        known["alone"] = company == "alone"
        known["someone"] = company == "someone"
    # 危险只认 fallback_danger（它内部已剥掉否定），不直接扫 _DANGER
    try:
        _danger = bool(crisis.fallback_danger(s))
    except Exception:
        _danger = False
    if _danger:
        known["danger"] = True
        known.pop("denied_now", None)      # 紧迫危险优先，避免"否认"与"危险"并存
    elif not known.get("danger") and crisis.denies_immediate_action(s):
        known["denied_now"] = True


def set_pending(owner: str = "local", text: str = "") -> None:
    # 同一安全跟进期间再次出现风险：保留仍然有效的 known 与跟进轮数，只补新信息
    old = _rec(owner) or {}
    rec = {
        "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "known": dict(old.get("known") or {}),
        "turns": int(old.get("turns") or 0),
    }
    if text:
        if crisis.classify(text) == "risk" and not crisis.denies_immediate_action(text):
            rec["known"].pop("denied_now", None)
        _apply_known(rec, text)
    _save(owner, rec)


def pending(owner: str = "local") -> bool:
    return _rec(owner) is not None


def clear(owner: str = "local") -> None:
    owner = owner or "local"
    json_store.update(STATE, lambda d: {k: v for k, v in d.items() if k != owner}, _default())


def known(owner: str = "local") -> dict:
    rec = _rec(owner) or {}
    return dict(rec.get("known") or {})


def turns(owner: str = "local") -> int:
    rec = _rec(owner) or {}
    return int(rec.get("turns") or 0)


def company_hint(kn: dict) -> str:
    if kn.get("someone"):
        return "他说过身边有人，别再重复问「身边有没有人」，可以请那个人陪着。"
    if kn.get("alone"):
        return "他说过一个人/身边没人，鼓励他立刻联系一个信得过的人过来。"
    return ""


def followup_hint(owner: str = "local") -> str:
    """按已知情况给跟进方向，不提供固定台词。"""
    rec = _rec(owner) or {}
    kn = rec.get("known") or {}
    n = int(rec.get("turns") or 0)
    lines = ["\n\n【安全仍待确认】先回应这句新内容或直接回答他的问题，别再复述整套问题，只跟进尚未确认的一点。"]
    lines.append(company_hint(kn) or "看上一轮已经问过什么，优先确认此刻是否安全。")
    if kn.get("denied_now"):
        lines.append("他否认了立刻行动，安全仍未确认；别把轻生说成勇气问题。")
    if n >= 2:
        lines.append("已经跟进过几轮了，他哭或说不清时就简短陪着，让他用最少的字回复。")
    lines.append("若已经伤害自己或即将行动，优先请他远离危险、立即联系当地急救或去急诊。")
    return "".join(lines)


def begin_turn(owner: str, text: str) -> str:
    """返回本轮安全处理级别。新风险优先，不能用模型的 calm 代替用户确认。"""
    owner = owner or "local"
    level = crisis.classify(text)
    if level == "risk" and crisis._UNSAFE_CLEAR.search(text):
        set_pending(owner, text)
        return "urgent"
    if level == "risk" and crisis.denies_immediate_action(text) and pending(owner):
        # 回答了上一轮的问题，不重启整套初次询问，也不直接解除关注。
        rec = _rec(owner) or {"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "known": {}}
        _apply_known(rec, text)
        rec["turns"] = int(rec.get("turns") or 0) + 1
        _save(owner, rec)
        return "followup"
    if level:
        set_pending(owner, text)
        return level
    if not pending(owner):
        return ""
    rec = _rec(owner) or {"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "known": {}}
    _apply_known(rec, text)
    if crisis._UNSAFE_CLEAR.search(text) or crisis.UNSAFE_REPLY.fullmatch(text.strip()):
        _save(owner, rec)
        return "urgent"
    if crisis.confirms_safety(text):
        clear(owner)
        return ""
    rec["turns"] = int(rec.get("turns") or 0) + 1
    _save(owner, rec)
    return "followup"
