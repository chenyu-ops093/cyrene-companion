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

# 独处：明确的"一个人/没人陪"；"不是一个人"会先被 _NOT_ALONE 剥掉
_NOT_ALONE = re.compile(r"(不是一个人|不是自己一个人|不孤单|不是一个人待着)")
_ALONE = re.compile(
    r"(我一个人|就我自己|自己一个|单独|独自|身边没人|身边没有人|旁边没人|"
    r"没人陪|没有人陪|没有人(?:在|陪)|只有我)"
)
# 有人陪：必须是"在身边/陪着/一起"这种在场证据；
# "朋友在外地""家人都不在"不算；"没有人陪"里的"有人陪"会被上下文否定过滤
_SOMEONE = re.compile(
    r"(?:身边|旁边|边上|周围)有人|有人(?:陪|陪着|过来|看着|在旁|在身边)|"
    r"朋友在(?:旁边|身边|陪|旁)|朋友陪|和朋友一起|跟朋友一起|"
    r"家人(?:在陪|陪着|都在家|在家|身边)|家人陪|和家人一起|跟家人一起|"
    r"有同学|有朋友在|不是一个人|不是自己一个人"
)
_NEG_CTX = ("没有", "没", "无", "不在", "都不", "未", "没人", "外地", "远方")


def _someone_positive(s: str) -> bool:
    for m in _SOMEONE.finditer(s):
        pre = s[max(0, m.start() - 4):m.start()]
        post = s[m.end():m.end() + 4]
        if any(w in pre for w in _NEG_CTX):
            continue
        if any(w in post for w in ("外地", "远方", "不在")):
            continue
        return True
    return False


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
    # "不是一个人" → 有人陪着；先把它从独处判断里剥掉
    if _NOT_ALONE.search(s):
        known["someone"] = True
        known["alone"] = False
    if _someone_positive(s):
        known["someone"] = True
        known["alone"] = False
    elif _ALONE.search(_NOT_ALONE.sub("", s)):
        known["alone"] = True
        known["someone"] = False
    # 危险只认 fallback_danger（它内部已剥掉否定），不直接扫 _DANGER
    try:
        _danger = bool(crisis.fallback_danger(s))
    except Exception:
        _danger = False
    if _danger:
        known["danger"] = True
        known.pop("denied_now", None)      # 紧迫危险优先，避免"否认"与"危险"并存
    elif crisis.denies_immediate_action(s):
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


def followup_hint(owner: str = "local") -> str:
    """按"已经知道什么/还缺什么"给这一轮的跟进方向（不是固定台词）。"""
    rec = _rec(owner) or {}
    kn = rec.get("known") or {}
    n = int(rec.get("turns") or 0)
    lines = ["\n\n【安全仍待确认】先回应这句新内容或直接回答他的问题，再跟进尚未确认的安全情况。"]
    if kn.get("someone"):
        lines.append("他说过身边有人——别再重复问「身边有没有人」；可以请那个人过来陪着。")
    elif kn.get("alone"):
        lines.append("他说过一个人/身边没人——鼓励他立刻联系一个信得过的人过来。")
    else:
        lines.append("还在等他确认此刻是否安全 / 身边有没有人，只挑没问过的一件问。")
    if kn.get("denied_now"):
        lines.append("他否认了立刻行动，安全仍未确认；别把轻生说成勇气问题。")
    if n >= 2:
        lines.append("已经跟进过几轮了：别再复述整套问题，只追问还缺的那一点；他哭或说不清时就简短陪着。")
    lines.append("若已经伤害自己或即将行动，优先请他远离危险、立即联系当地急救或去急诊。")
    return "".join(lines)


def begin_turn(owner: str, text: str) -> str:
    """返回本轮安全处理级别。新风险优先，不能用模型的 calm 代替用户确认。"""
    owner = owner or "local"
    level = crisis.classify(text)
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
