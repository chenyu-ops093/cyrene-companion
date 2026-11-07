"""主动提起：让她偶尔自己想起一件旧事。

为什么要有这个
    之前她"问得出来，但不会想起" —— 主动提起率 2.4%（离线统计）。
    原因不是她没记，是**没有任何机制提醒她"这条可以提"**。
    这一版每 8 轮给一次机会：从「没做完的约定」和「7 天前的旧事」里挑一件，
    写成一条**许可**（不是命令）：觉得自然就提，不合适就别说。

设计要点（踩过的坑）
    · 不能"为了提而提"：所以是"如果自然"，并且提示里明说可以放过
    · 同一件不要连着提：记下最近用过的 3 件，轮着来
    · 别把它放进稳定前缀：它会变，属于缓存边界之后
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

EVERY = 8          # 每 8 轮给一次机会
RECENT_SKIP = 3    # 最近用过的 3 件不再提


def _store():
    from session_store import store

    return store


def _tk(sid: str | None) -> str:
    return f"recall:tick:{sid or '-'}"


def _uk(sid: str | None) -> str:
    return f"recall:used:{sid or '-'}"


def _bump(sid: str | None) -> int:
    """轮次计数，返回这一轮是不是"该给机会"的那一轮。"""
    try:
        st = _store()
        raw = st.get_meta(_tk(sid))
        n = int(raw or 0) + 1
        st.set_meta(_tk(sid), str(n))
        return n
    except Exception:
        return 0


def _used(sid: str | None) -> list[str]:
    try:
        raw = _store().get_meta(_uk(sid))
        return json.loads(raw) if raw else []
    except Exception:
        return []


def _mark_used(sid: str | None, key: str) -> None:
    try:
        st = _store()
        used = _used(sid)[-RECENT_SKIP:]
        if key not in used:
            used.append(key)
        st.set_meta(_uk(sid), json.dumps(used[-RECENT_SKIP:], ensure_ascii=False))
    except Exception:
        pass


def _candidates(owner: str) -> list[tuple[str, str]]:
    """返回 [(去重键, 给提示词的一句话)]。"""
    out: list[tuple[str, str]] = []
    st = _store()

    # 1) 没做完的约定 / 她自己说过想做的事
    try:
        import intents as _it

        rows = _it.all_open(owner or "local") or []
    except Exception:
        rows = []
    for it in rows[:4]:
        text = str(it.get("text") or "").strip()
        if text and len(text) <= 60:
            out.append((f"intent:{it.get('id')}", f"你之前说过、还没做的一件事：{text}"))

    # 2) 7 天前的老事实
    try:
        facts = st.list_facts(owner or "local", limit=30) or []
    except Exception:
        facts = []
    old_line = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    for f in facts:
        when = str(f.get("updated_at") or "")[:10]
        if when and when <= old_line:
            k = str(f.get("key") or "").split("::")[-1]
            v = str(f.get("value") or "").strip()
            if k and v:
                out.append((f"fact:{k}", f"他很早以前告诉过你：{k}是{v}（{when}）"))
    return out


def block(session_id: str | None, owner: str | None) -> str:
    """这一轮要不要给她"可以提起"的许可；不要就返回空。"""
    n = _bump(session_id)
    if not n or n % EVERY != 0:
        return ""
    cands = _candidates(owner or "local")
    if not cands:
        return ""
    used = _used(session_id)
    for key, line in cands:
        if key in used:
            continue
        _mark_used(session_id, key)
        return (
            "\n<her_recall>\n"
            "【你自己想起来的一件事】\n"
            f"{line}\n"
            "（这一轮**如果聊到相关的地方**，可以自然地带一句；\n"
            "不合适就别说 —— 不要为了提而提，也不要一口气说完，更不要编细节。）\n"
            "</her_recall>\n"
        )
    return ""
