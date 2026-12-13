"""她想多找一找记忆的时候，可以调这个。

为什么给她工具，而不是"检测到问记忆就自动搜"
    关键词判断会漏（"还记得那次吗""上回你提过的"……写法太多）。
    让她自己决定"这句我得翻一翻"，比我们在外面猜准。

做什么
    一次搜多个来源，按时间排好，带日期返回：
      · 长期记忆（你们说过的话）
      · 关于他的事实（facts 表）
      · 中期摘要（summaries 表）
      · 她自己写的日记、收藏
    搜不到就老实说搜不到，别编。
"""

from __future__ import annotations

from datetime import datetime


def _fmt_day(ts) -> str:
    s = str(ts or "")
    return s[:10] if len(s) >= 10 else s


def _dbg(msg: str, *args) -> None:
    """工具里的失败不该出声，但也不该完全看不见——进 debug 日志。"""
    try:
        import config

        config.get_logger().debug(msg, *args)
    except Exception:
        pass


def recall_memory(query: str = "", days: int = 0) -> dict:
    """翻记忆：按 query 找相关的旧事。返回若干条带日期的片段。"""
    q = str(query or "").strip()
    items: list[dict] = []

    # 1) 长期记忆（向量检索）
    try:
        from memory_rag import rag

        res = rag.recall(
            q or "伙伴",
            n_memory=6,
            n_lore=0,
            n_recollection=0,
            n_opinion=0,
            n_lines=0,
            n_principle=0,
            n_reading=0,
            n_book=0,
            owner=_owner(),
        )
        mem = str((res or {}).get("memory") or "").strip()
        if mem:
            items.append({"from": "记忆", "text": mem[:1200]})
    except Exception as exc:
        _dbg("recall_tool.memory: %s", exc)

    # 2) 事实
    try:
        from session_store import store

        for f in store.list_facts(_owner(), limit=30) or []:
            k = str(f.get("key") or "").split("::")[-1]
            v = str(f.get("value") or "")
            if not q or q in k or q in v or any(ch in v for ch in q[:3]):
                items.append(
                    {"from": "事实", "when": _fmt_day(f.get("updated_at")), "text": f"{k}：{v}"}
                )
    except Exception as exc:
        _dbg("recall_tool.facts: %s", exc)

    # 3) 摘要
    try:
        from session_store import store

        for s in (store.list_recent_summaries(_owner(), limit=8) or []):
            txt = str(s.get("text") or "")
            if not q or any(ch in txt for ch in q[:4]):
                items.append(
                    {"from": "摘要", "when": _fmt_day(s.get("created_at")), "text": txt[:400]}
                )
    except Exception as exc:
        _dbg("recall_tool.summaries: %s", exc)

    # 4) 她的日记
    try:
        import diary as _diary

        for d in (_diary.recent_summary(_owner(), n=6) and [{"text": _diary.recent_summary(_owner(), n=6)}]) or []:
            if d.get("text"):
                items.append({"from": "日记", "text": str(d["text"])[:600]})
    except Exception as exc:
        _dbg("recall_tool.diary: %s", exc)

    # 5) 收藏
    try:
        from session_store import store

        for f in (store.list_favorites(_owner(), limit=15) or []):
            txt = str(f.get("content") or "")
            if not q or any(ch in txt for ch in q[:4]):
                items.append(
                    {
                        "from": "收藏",
                        "when": _fmt_day(f.get("created_at")),
                        "text": txt[:160],
                    }
                )
    except Exception as exc:
        _dbg("recall_tool.favorites: %s", exc)

    if not items:
        return {
            "ok": True,
            "found": 0,
            "hint": "没翻到相关的旧事。可以老实说记不得了，或者反问他一句细节。",
            "items": [],
        }
    return {"ok": True, "found": len(items), "items": items[:12], "at": datetime.now().strftime("%H:%M")}


def _owner() -> str:
    try:
        from simple_agent.agent import _OWNER_VAR

        return _OWNER_VAR.get() or "local"
    except Exception:
        return "local"
