"""关系的状态：阶段、共同称呼、亲密证据。

为什么单独做
    以前「我们是什么关系」只靠提示词临场发挥：
    同一天里她能拒「老婆」、也应「妈妈」，前后不一致；
    「关系还没到那一步」也没有任何代码判据。
    关系需要一份慢变的状态，而不是每轮重新猜。

存什么（relationship_state.json，按 owner 分）
    stage       stranger / acquaintance / companion / close
    since       第一次说话那天（从 sessions 取；取不到就今天）
    names       {"he_calls_her": "昔涟", "she_calls_him": "伙伴",
                 "pending": ["老婆"], "refused": ["老婆"], "accepted": []}
    evidence    [{"at": "YYYY-MM-DD", "kind": "title_request|boundary_hold|milestone", "quote": "..."}]
    updated_at  最近一次改称呼/记证据
    last_stage_at 最近一次升阶段（升级冷却用）

规则
    - 本地主人默认 companion；访客/群友默认 stranger
    - 只升不降，一次只升一级，升级后 7 天内不再升：
        acquaintance -> companion  需要 >=14 天 且有 1 个纪念日
        companion     -> close     需要 >=30 天、>=2 个纪念日、>=1 次守住边界
    - 称呼：他改口（老婆/老公/恋人…）→ 记 pending，不自动答应；
      她拒绝过 → 进 refused，之后每轮都记得「还没答应」
    - 阶段只决定亲近的上限，不取消拒绝权：越近，越可以不肯
"""

from __future__ import annotations

import os
import re
from datetime import date, datetime
from pathlib import Path

import json_store

BASE = Path(__file__).resolve().parent
STATE = Path(os.getenv("XILIAN_RELATIONSHIP_STATE") or (BASE / "relationship_state.json"))

STAGES = ("stranger", "acquaintance", "companion", "close")
STAGE_CN = {
    "stranger": "还不熟",
    "acquaintance": "认识的人",
    "companion": "伙伴",
    "close": "很近了",
}
MAX_EVIDENCE = 12
STEP_COOLDOWN_DAYS = 7

# 他把她往「那个称呼」上叫的几种说法。保守：只认「你/人家」在场，或整句就是在叫。
_TITLE = r"(老婆|老公|媳妇|恋人|女朋友|男朋友|未婚妻|未婚夫)"
_TITLE_RE = re.compile(
    rf"(?:你|人家|昔涟|小涟)[^。！？\n]{{0,8}}(?:是|做|当|叫|喊)[^。！？\n]{{0,6}}{_TITLE}"
    rf"|(?:叫|喊)(?:人家|你|昔涟|小涟)?[^。！？\n]{{0,3}}{_TITLE}"
    rf"|(?:^|[，,。！？\s]){_TITLE}(?:[，,。！？\s♪~～]|$)"
)

# 「她真的拒了这个称呼」的强信号。
# 不能只看到「还没」就算：他说「老婆，你还没睡啊」，她答「人家还没睡呢」，
# 这条会把「老婆」永久记成 refused。所以只认跟「答应/认/收着/叫」绑定的说法。
_REFUSAL_RE = re.compile(
    r"(还没|没|不)(答应|认下|应下|认|应)"
    r"|(先|还)(收着|收下)"
    r"|(这个|这声|这两个字)[^。！？\n]{0,10}(不|没|还|先)"
    r"|(不能|不好|不该)(这么|随便)?(叫|应|认)"
)


def looks_like_refusal(text: str) -> bool:
    """这句话是不是在拒绝一个称呼。"""
    return bool(_REFUSAL_RE.search(str(text or "")))


def _default(owner: str) -> dict:
    stage = "stranger" if str(owner or "").startswith("qq_") else "companion"
    today = date.today().isoformat()
    return {
        "stage": stage,
        "since": today,
        "names": {
            "he_calls_her": "昔涟",
            "she_calls_him": "伙伴",
            "pending": [],
            "refused": [],
            "accepted": [],
        },
        "evidence": [],
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "last_stage_at": "",
    }


def _load_all() -> dict:
    d = json_store.load(STATE, {})
    return d if isinstance(d, dict) else {}


def _save_all(d: dict) -> None:
    json_store.save(STATE, d)


def _first_day(owner: str) -> str:
    try:
        from session_store import store

        raw = str(store.first_session_at(owner) or "")
        if len(raw) >= 10:
            return raw[:10]
    except Exception:
        pass
    return date.today().isoformat()


def _she_calls_him() -> str:
    try:
        import user_profile

        return str(user_profile.address() or "伙伴")
    except Exception:
        return "伙伴"


_ROMANTIC = ("老婆", "老公", "媳妇", "恋人", "女朋友", "男朋友", "未婚妻", "未婚夫")
_REFUSE_MARK = ("没答应", "不答应", "还没", "收着", "不肯", "这个称呼")


def _backfill(owner: str) -> tuple[list[str], list[str]]:
    """建档时补一次称呼史：他叫过什么、她拒过什么。

    只读最近 6 个会话、每会话 120 条；只在第一次建 relationship_state 时跑。
    目的：不让新模块把「已经拒过的称呼」忘掉，重启后还当第一次听。
    """
    pending: set[str] = set()
    refused: set[str] = set()
    try:
        from session_store import store

        for s in store.list_sessions(owner=owner, limit=6) or []:
            for m in store.get_messages(str(s.get("id")), limit=120) or []:
                c = str(m.get("content") or "")
                if m.get("role") == "user":
                    hit = _TITLE_RE.search(c)
                    if hit:
                        t = next((x for x in hit.groups() if x), "")
                        if t:
                            pending.add(t)
                elif any(w in c for w in _REFUSE_MARK):
                    for t in _ROMANTIC:
                        if t in c:
                            refused.add(t)
                            pending.add(t)
    except Exception:
        pass
    pending -= refused
    return sorted(pending), sorted(refused)


def ensure(owner: str = "local") -> dict:
    """取（必要时初始化）这份关系状态；只补缺，不覆盖已有字段。"""
    owner = owner or "local"
    d = _load_all()
    rec = d.get(owner)
    changed = False
    if not isinstance(rec, dict):
        rec = _default(owner)
        rec["since"] = _first_day(owner)
        rec["names"]["she_calls_him"] = _she_calls_him()
        if not str(owner).startswith("qq_"):
            _pend, _ref = _backfill(owner)
            rec["names"]["pending"] = _pend
            rec["names"]["refused"] = _ref
            if _pend or _ref:
                _add_evidence(rec, "backfill", ",".join(_ref or _pend))
        d[owner] = rec
        changed = True
    else:
        if rec.get("stage") not in STAGES:
            rec["stage"] = _default(owner)["stage"]
            changed = True
        if len(str(rec.get("since") or "")) < 10:
            rec["since"] = _first_day(owner)
            changed = True
        names = rec.get("names")
        if not isinstance(names, dict):
            names = _default(owner)["names"]
            rec["names"] = names
            changed = True
        for key, val in (("he_calls_her", "昔涟"), ("she_calls_him", _she_calls_him())):
            if not names.get(key):
                names[key] = val
                changed = True
        for key in ("pending", "refused", "accepted"):
            if not isinstance(names.get(key), list):
                names[key] = []
                changed = True
        if not isinstance(rec.get("evidence"), list):
            rec["evidence"] = []
            changed = True
    if changed:
        _save_all(d)
    return rec


def _days_since(owner: str) -> int:
    rec = ensure(owner)
    try:
        start = date.fromisoformat(str(rec.get("since"))[:10])
        return max(0, (date.today() - start).days)
    except Exception:
        return 0


def _milestones(owner: str) -> int:
    """纪念日数量。

    2026-12-14 之前只数"手动"加的（界面上没入口 → 永远是 0 → 永远升不了）。
    现在**自动里程碑也算**：第一次说话、第一次过节、她第一次讲故事…
    """
    try:
        import journal

        return len([x for x in journal.items(owner) if isinstance(x, dict)])
    except Exception:
        return 0


def _manual_milestones(owner: str) -> int:
    """老名字保留（有别的模块/测试在用），语义同 _milestones。"""
    return _milestones(owner)


def _shared_days(owner: str) -> int:
    """一起待过多少天（他有说话的不同日期数）。"""
    try:
        from session_store import store

        return int(store.count_active_days(owner) or 0)
    except Exception:
        return 0


def _holds(rec: dict) -> int:
    n = len(rec.get("names", {}).get("refused") or [])
    n += sum(1 for e in rec.get("evidence") or [] if e.get("kind") == "boundary_hold")
    return n


def _add_evidence(rec: dict, kind: str, quote: str = "") -> None:
    ev = rec.setdefault("evidence", [])
    ev.append(
        {
            "at": date.today().isoformat(),
            "kind": str(kind or "note")[:20],
            "quote": str(quote or "")[:80],
        }
    )
    rec["evidence"] = ev[-MAX_EVIDENCE:]
    rec["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def maybe_advance(
    owner: str = "local",
    *,
    days: int | None = None,
    milestones: int | None = None,
    holds: int | None = None,
    shared: int | None = None,
    now: date | None = None,
) -> dict | None:
    """够条件就升一级（一次只升一级，7 天内不连升）。返回新状态或 None。"""
    owner = owner or "local"
    rec = ensure(owner)
    stage = rec.get("stage")
    if stage == "close":
        return None
    days = _days_since(owner) if days is None else int(days)
    milestones = _milestones(owner) if milestones is None else int(milestones)
    holds = _holds(rec) if holds is None else int(holds)
    shared = _shared_days(owner) if shared is None else int(shared)

    today = now or date.today()
    last = str(rec.get("last_stage_at") or "")[:10]
    if last:
        try:
            if (today - date.fromisoformat(last)).days < STEP_COOLDOWN_DAYS:
                return None
        except Exception:
            pass

    nxt = None
    if stage == "stranger":
        return None
    if stage == "acquaintance" and days >= 14 and milestones >= 1:
        nxt = "companion"
    # companion → close：满 30 天，且下面三项里满足两项（不再要求"手工纪念日"）
    #   ① 有过纪念日（自动/手动都算）
    #   ② 守住过边界（拒过称呼 / 记过 boundary_hold）
    #   ③ 一起待过 ≥20 天
    if stage == "companion" and days >= 30:
        _signals = [milestones >= 1, holds >= 1, shared >= 20]
        if sum(1 for x in _signals if x) >= 2:
            nxt = "close"
    if not nxt:
        return None

    rec["stage"] = nxt
    rec["last_stage_at"] = today.isoformat()
    rec["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _add_evidence(rec, "stage_up", nxt)
    d = _load_all()
    d[owner] = rec
    _save_all(d)
    return rec


def observe_title(owner: str, text: str) -> str | None:
    """他这轮想改称呼？记进 pending（不自动答应）。返回命中的称呼。"""
    owner = owner or "local"
    if str(owner).startswith("qq_"):
        return None
    m = _TITLE_RE.search(str(text or ""))
    if not m:
        return None
    title = next((x for x in m.groups() if x), "")
    if not title:
        return None
    rec = ensure(owner)
    names = rec["names"]
    if title in (names.get("refused") or []) or title in (names.get("accepted") or []):
        return title
    if title not in (names.get("pending") or []):
        names.setdefault("pending", []).append(title)
        _add_evidence(rec, "title_request", title)
        d = _load_all()
        d[owner] = rec
        _save_all(d)
    return title


def mark_refused(owner: str, title: str) -> dict:
    """她拒绝了这个称呼：pending → refused，之后跨轮记得。"""
    owner = owner or "local"
    title = str(title or "").strip()
    rec = ensure(owner)
    names = rec["names"]
    if title:
        names["pending"] = [x for x in (names.get("pending") or []) if x != title]
        if title not in (names.get("refused") or []):
            names.setdefault("refused", []).append(title)
            _add_evidence(rec, "boundary_hold", title)
        d = _load_all()
        d[owner] = rec
        _save_all(d)
    return rec


def accept_title(owner: str, title: str) -> dict:
    """她真答应了（手动/以后模型报 accepted 时用）：改成他对她的称呼。"""
    owner = owner or "local"
    title = str(title or "").strip()
    rec = ensure(owner)
    names = rec["names"]
    if title:
        names["pending"] = [x for x in (names.get("pending") or []) if x != title]
        names["refused"] = [x for x in (names.get("refused") or []) if x != title]
        if title not in (names.get("accepted") or []):
            names.setdefault("accepted", []).append(title)
        names["he_calls_her"] = title
        _add_evidence(rec, "title_accepted", title)
        d = _load_all()
        d[owner] = rec
        _save_all(d)
    return rec


def line(owner: str = "local") -> str:
    """一句话关系（给提示词/润色层用，稳定、不含每天变化的数字）。

    群友/访客不注入：那是 guest_mode 的距离，不是「你们的关系」。
    """
    if str(owner or "").startswith("qq_"):
        return ""
    rec = ensure(owner)
    stage = STAGE_CN.get(rec.get("stage"), "伙伴")
    since = str(rec.get("since") or "")[:10]
    names = rec.get("names") or {}
    she = names.get("he_calls_her") or "昔涟"
    he = names.get("she_calls_him") or "伙伴"
    out = [f"你们现在是「{stage}」关系，从 {since} 起。你叫他「{he}」；他叫你「{she}」。"]
    pending = [x for x in (names.get("pending") or []) if x not in (names.get("accepted") or [])]
    refused = [x for x in (names.get("refused") or [])]
    if pending:
        out.append(
            "他提过想叫你「" + "」「".join(pending[:2]) + "」，你还没答应——不用改口，也不用自证。"
        )
    if refused:
        out.append(
            "「" + "」「".join(refused[:2]) + "」这个称呼你已经拒过了，现在还是没答应。"
        )
    return "".join(out)


def block(owner: str = "local") -> str:
    """注入决策 prompt 的完整关系块；群友/访客不注入。"""
    if str(owner or "").startswith("qq_"):
        return ""
    body = line(owner)
    return (
        "\n<relationship>\n"
        "【你们的关系】\n"
        f"{body}\n"
        "- 关系以这里为准：阶段没到，就别改口，也别用排他性的说法（「唯一」「只属于谁」）。\n"
        "- 称呼不是他改口就成立的：你还没答应的，就还是没答应；被追问也一句话带过，不解释、不自证。\n"
        "- 越近越可以不肯：关系变近只抬高亲近的上限，不取消你的拒绝权。\n"
        "</relationship>\n"
    )


def status(owner: str = "local") -> dict:
    """给 UI 用：阶段、认识多久、称呼、未答应/已拒绝。"""
    rec = ensure(owner)
    names = rec.get("names") or {}
    return {
        "stage": rec.get("stage"),
        "stage_cn": STAGE_CN.get(rec.get("stage"), "伙伴"),
        "since": str(rec.get("since") or "")[:10],
        "days": _days_since(owner),
        "he_calls_her": names.get("he_calls_her") or "昔涟",
        "she_calls_him": names.get("she_calls_him") or "伙伴",
        "pending": list(names.get("pending") or []),
        "refused": list(names.get("refused") or []),
        "evidence": list(rec.get("evidence") or [])[-5:],
    }
