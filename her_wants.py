"""她自己想做的事、"没想明白"的事、觉得奇怪的现象。

为什么要分三类
    · 想做的事   —— 她自己的念头（写完那个故事、唱会一首歌）
    · 没想明白   —— 她读到的、卡在心里的话（书里某一页、某个说法）
    · 奇怪的现象 —— 她注意到但解释不了的小事
    后两类不是待办，也不会"完成"；它们就是她心里挂着的东西。
    有这些，她才不是"只会陪人聊天" —— 她自己在琢磨事。

存哪
    her_wants.json  [[{id, text, why, kind, since, done}]]
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "her_wants.json"

KINDS = ("自己的", "没想明白", "奇怪的现象")

SEEDS = [
    {
        "id": "w_story",
        "text": "把那个故事写完",
        "why": "不为谁，就是想写完——她想看看它最后会长成什么样",
        "kind": "自己的",
    },
    {
        "id": "w_song",
        "text": "完整地唱会一首歌",
        "why": "现在只会几句，她想有一首能从第一个字唱到最后一个字的",
        "kind": "自己的",
    },
    {
        "id": "w_berkeley",
        "text": "没人看见的东西，还算不算存在",
        "why": "《苏菲的世界》里那句「存在就是被感知」，她卡在这儿了",
        "kind": "没想明白",
    },
    {
        "id": "w_rain",
        "text": "为什么下雨前的味道，比雨本身更让人安心",
        "why": "每次闻到都会停一下，但说不出为什么",
        "kind": "奇怪的现象",
    },
]


def _load() -> list[dict]:
    if not FILE.is_file():
        _save(SEEDS)
        return list(SEEDS)
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else list(SEEDS)
    except Exception:
        return list(SEEDS)


def _save(items: list[dict]) -> None:
    try:
        FILE.write_text(
            json.dumps(items[-40:], ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def all_items() -> list[dict]:
    return _load()


def open_items(kind: str | None = None) -> list[dict]:
    items = [w for w in _load() if not w.get("done")]
    return [w for w in items if w.get("kind") == kind] if kind else items


def add(text: str, why: str = "", kind: str = "自己的") -> dict:
    """记一条她自己的念头（同一句不重复记）。"""
    t = (text or "").strip()[:60]
    if not t:
        return {}
    k = kind if kind in KINDS else "自己的"
    items = _load()
    for w in items:
        _old = str(w.get("text") or "")
        if w.get("done") or not _old:
            continue
        # 互为子串都算重复（"把故事写完" 与 "把故事写完，看看最后长成什么样"）
        if t in _old or _old in t:
            return w
    rec = {
        "id": f"w_{datetime.now().strftime('%m%d%H%M%S')}",
        "text": t,
        "why": (why or "").strip()[:80],
        "kind": k,
        "since": datetime.now().strftime("%Y-%m-%d"),
        "done": False,
    }
    items.append(rec)
    _save(items)
    return rec


def done(want_id: str) -> bool:
    items = _load()
    hit = False
    for w in items:
        if w.get("id") == want_id:
            w["done"] = True
            w["done_at"] = datetime.now().strftime("%Y-%m-%d")
            hit = True
    if hit:
        _save(items)
    return hit


def render(per_kind: int = 2) -> str:
    """给提示词用的短块。没有就返回空串。"""
    groups = [
        ("自己的", "【你自己想做的事】（不为谁来，是你自己的念头）"),
        ("没想明白", "【你还没想明白的事】（读到的、卡在心里的；没人问也可以自己琢磨）"),
        ("奇怪的现象", "【你觉得奇怪的小事】（注意到了但解释不清的）"),
    ]
    body: list[str] = []
    for kind, title in groups:
        items = open_items(kind)[:per_kind]
        if not items:
            continue
        body.append(title)
        for w in items:
            why = w.get("why") or ""
            body.append(f"- {w.get('text')}" + (f"（{why}）" if why else ""))
    if not body:
        return ""
    return (
        "\n<her_wants>\n"
        "（这些是**你自己**心里挂着的事，不是待办、不欠谁。被问到「你想做什么」"
        "「最近在想什么」时按这里说；平时也可以自然提起一点，别每句都提。）\n"
        + "\n".join(body)
        + "\n</her_wants>\n"
    )


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    for kind in KINDS:
        items = open_items(kind)
        if items:
            print(f"[{kind}]")
            for w in items:
                print("  ·", w.get("text"), "—", w.get("why"))



def pick_for_proactive(min_gap_days: int = 3) -> dict | None:
    """主动发消息时挑一件事提：挑"最久没提过"的那件，太近提过的跳过。"""
    from datetime import date as _date

    items = open_items()
    if not items:
        return None
    today = _date.today()

    def _days_since(w: dict) -> int:
        last = str(w.get("mentioned") or "")
        if not last:
            return 9999
        try:
            y, m, d = (int(x) for x in last[:10].split("-"))
            return (today - _date(y, m, d)).days
        except Exception:
            return 9999

    items.sort(key=_days_since, reverse=True)
    best = items[0]
    return best if _days_since(best) >= min_gap_days else None


def mark_mentioned(want_id: str) -> None:
    """记一笔：这件刚刚在她的话里提过了。"""
    from datetime import date as _date

    items = _load()
    hit = False
    for w in items:
        if w.get("id") == want_id:
            w["mentioned"] = _date.today().isoformat()
            w["mentioned_n"] = int(w.get("mentioned_n") or 0) + 1
            hit = True
    if hit:
        _save(items)
