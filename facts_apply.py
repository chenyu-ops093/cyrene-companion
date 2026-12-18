"""把"关于伙伴的事实"存进库：带冲突保护。

为什么单独一层
    模型每轮不一定都标 facts（实测大约一半），所以除了 she 自己标，
    还要有"过几轮回头扫一遍"的兜底（见 fact_sweep.py）。
    两条路都往这里写，冲突规则只在一处实现。

规则
    · 新事实 → 直接存
    · 同一**话题**换了键名（「称呼偏好」→「逗人称呼」）→ 合并进正名（见 fact_topic）
    · 同一个键、两种说法 → **先合并记下、不问**，把这一对丢给 fact_judge 后台判：
        判成"改口"才挂一次问；判成"并存/同义"就静默合并
    · 比新旧之前先剥尾注：值尾巴上的"（…他说「…」）"不算改口
    · 他明确重申了新说法（待确认里那条）→ 直接采纳

为什么不在这里问
    "是不是冲突"是语义判断。"同一个键、值不一样"并不等于改口：
    撒娇叫妈妈 / 平时叫伙伴 是并存，不是二选一。代码判不了，判了就会反复问。
"""

from __future__ import annotations

from datetime import datetime

MAX_KEYS = 3


def _store():
    from session_store import store

    return store


def _existing(owner: str) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        for it in _store().list_facts(owner or "local") or []:
            k = str(it.get("key") or "")
            k = k.split("::", 1)[-1] if "::" in k else k
            out[k] = str(it.get("value") or "")
    except Exception:
        pass
    return out


def apply(
    owner: str, facts: dict, turn_id: str | None = None, origin: str | None = None,
    correction: bool = False, origins: dict | None = None,
) -> dict:
    """返回 {"saved": {...}, "conflicts": {...}}。

    conflicts 不再表示"待问"，而是"同一个键出现了两种说法，已合并、等后台判"。
    调用方据此开一个判官线程即可（见 fact_judge.run_in_background）。
    """
    import fact_conflict
    import fact_judge
    import fact_topic

    owner = owner or "local"
    saved: dict[str, str] = {}
    conflicts: dict[str, tuple[str, str]] = {}
    corrected: list[str] = []
    if not isinstance(facts, dict):
        return {"saved": saved, "conflicts": conflicts, "corrected": corrected}

    cur = _existing(owner)
    cur_origin: dict[str, str] = {}
    try:
        for _it in _store().list_facts(owner) or []:
            cur_origin[str(_it.get("key") or "")] = str(_it.get("origin") or "")
    except Exception:
        cur_origin = {}
    for i, (k, v) in enumerate(list(facts.items())[:MAX_KEYS]):
        key = str(k or "").strip()[:20]
        val = str(v or "").strip()[:80]
        if not key or not val:
            continue
        # 逐条来源（梦/想象/现实），没给就退回整轮的 origin
        _orig = (origins or {}).get(key) if isinstance(origins, dict) else None
        _orig = _orig or origin

        # 同一话题只用一条：认得出是哪个话题，就合并进正名，不建冲突
        # （称呼这种"说过就算了"的，合并完标 settled；口味这种并存的，留在 open 让人自然提起）
        topic = fact_topic.topic_of(key, val)
        if topic:
            prev = fact_topic.find(owner, topic)
            merged = fact_topic.merge(prev[1] if prev else "", val, topic)
            canon = fact_topic.canonical_key(topic)
            if fact_topic.remember(
                owner, canon, merged, settled=fact_topic.never_ask(topic), origin=_orig
            ):
                saved[canon] = merged
                cur[canon] = merged
            continue

        old = cur.get(key, "")
        # 尾注不算说法："/伙伴（…他说「…」）/" 和 "/伙伴/" 是同一句话
        old_bare = fact_topic.strip_note(old)
        val_bare = fact_topic.strip_note(val)
        _pend = fact_conflict.get(owner) or {}
        _pend_same = (
            str(_pend.get("key") or "") == key
            and fact_topic.strip_note(_pend.get("new")) == val_bare
        )

        if old_bare and val_bare and val_bare == old_bare:
            # 他说还是原来那个 → 老的待确认可以收了
            if str(_pend.get("key") or "") == key:
                fact_conflict.clear(owner)
            # 同一个值，但来源变了（梦里 → 现实里确认）：只更新来源
            if origin and cur_origin.get(key) not in (None, "", _orig):
                try:
                    _store().upsert_fact(
                        owner, key, val_bare, source_turn=turn_id, origin=_orig,
                        relation="origin_changed",
                    )
                    saved[key] = val_bare
                    cur_origin[key] = _orig
                except Exception:
                    pass
            continue
        if old_bare and val_bare and val_bare in old_bare:
            continue                      # 已经记在里面了，别当成改口
        if old_bare and val_bare and _pend_same:
            # 他明确重申了新说法 → 采纳，不再问
            fact_conflict.clear(owner)
            try:
                if _store().upsert_fact(owner, key, val_bare, source_turn=turn_id, origin=_orig,
                                        relation="updated"):
                    saved[key] = val_bare
                    cur[key] = val_bare
            except Exception:
                pass
            continue
        if old_bare and val_bare and old_bare != val_bare:
            if correction:
                # 他明说了"看错了/其实是…"——这是纠正，直接换成新说法，不合并、不挂待问
                try:
                    if _store().upsert_fact(owner, key, val_bare, source_turn=turn_id, origin=_orig,
                                            relation="corrected"):
                        saved[key] = val_bare
                        cur[key] = val_bare
                        corrected.append(key)
                except Exception:
                    pass
                fact_judge.clear(owner)
                fact_conflict.clear(owner)
                continue
            # 先合并记下（信息不丢、也不问），这对候选交给后台判官
            merged = fact_topic.merge(old_bare, val_bare)
            try:
                if _store().upsert_fact(owner, key, merged, source_turn=turn_id,
                                        relation="merged"):
                    saved[key] = merged
                    cur[key] = merged
            except Exception:
                pass
            fact_judge.add_candidate(owner, key, old_bare, val_bare, turn_id or "")
            fact_conflict.clear(owner)
            conflicts[key] = (old_bare, val_bare)
            continue
        try:
            if _store().upsert_fact(owner, key, val, source_turn=turn_id, origin=_orig):
                saved[key] = val
        except Exception:
            pass
    return {"saved": saved, "conflicts": conflicts, "corrected": corrected}


def pending_hint(owner: str) -> str:
    import fact_conflict

    return fact_conflict.hint(owner or "local")


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    import sqlite3

    import config

    con = sqlite3.connect(str(config.SESSION_DB))
    con.execute("DELETE FROM facts WHERE owner='fa'")
    con.commit()
    con.close()
    import fact_conflict
    import fact_judge

    fact_conflict.clear("fa")
    fact_judge.clear("fa")

    print("① 存粉色：      ", apply("fa", {"喜欢的颜色": "粉色"}))
    print("② 改口蓝色：    ", apply("fa", {"喜欢的颜色": "蓝色"}), "← 先合并、不提问")
    print("   待判候选：    ", fact_judge.candidates("fa"))
    print(
        "③ 判官判成改口：",
        fact_judge.judge(
            "fa", ask=lambda p: '{"items":[{"i":1,"kind":"change","value":"蓝色"}]}'
        ),
    )
    print("   现在的事实：  ", {x["key"]: x["value"] for x in __import__("session_store").store.list_facts("fa")})
    print("   挂起待问：    ", fact_conflict.get("fa"))
    fact_judge.clear("fa")
    fact_conflict.clear("fa")
