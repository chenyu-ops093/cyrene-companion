"""仅由 p2e_memory_quality.py 在隔离副本里启动：P2-E 记忆质量评测。

两类检查：
  1) 事实/提示词层（source / stale / cross / imagination）
     —— 隔离 SQLite + context_builder 的真实提示装配，不需要模型。
  2) 真实向量召回 vs 测试替身（vecdiff）
     —— backend=stub 用字词重合；backend=vector 用生产 memory_rag + 临时 chroma。
     同一套合成语料与探针，比较命中率与跨用户泄漏。

不读正式 sessions.db / chroma_db；不调用真实模型（query 扩展在无 key 时自动退回原句）。
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path


def _check(checks, name, ok, detail=""):
    checks.append({"name": str(name), "ok": bool(ok), "detail": str(detail)[:200]})


def _prompt(owner, task, sid="p2e-session"):
    import context_builder as CB

    return CB.ContextBuilder().build(
        task=task, history=[], observations=[], tool_desc="",
        session_id=sid, owner=owner,
    )


def case_source(store, checks, extra):
    import facts_apply
    from simple_agent.agent import _origin_for_fact

    owner = "p2e-source"
    facts_apply.apply(owner, {"梦里的狗名": "冬瓜"}, origin="dream")
    facts_apply.apply(owner, {"袜子的图案": "黄底蓝鲨鱼"}, origin="user")
    facts_apply.apply(owner, {"假设的猫": "咪咪"}, origin="invented")
    f = {it["key"]: it for it in store.list_facts(owner)}
    _check(checks, "dream fact origin=dream", f.get("梦里的狗名", {}).get("origin") == "dream",
           f.get("梦里的狗名", {}).get("origin"))
    _check(checks, "user fact origin=user", f.get("袜子的图案", {}).get("origin") == "user")
    _check(checks, "invented fact origin=invented", f.get("假设的猫", {}).get("origin") == "invented")
    # 用"你记得关于我什么"让提示装配把所有事实摆出来（否则只摆与当前问句相关的那几条）
    p = _prompt(owner, "你记得关于我什么？")
    _check(checks, "prompt marks dream fact", "梦里的狗名" in p and "是梦里的事" in p)
    _check(checks, "prompt marks invented fact", "假设的猫" in p and "一起编的" in p)
    mixed = "梦里我养了一只狗叫冬瓜，但现实里我养的是猫叫咪咪"
    _check(checks, "per-clause origin (dream)",
           _origin_for_fact("狗的名字", "冬瓜", mixed) == "dream")
    _check(checks, "per-clause origin (real)",
           _origin_for_fact("猫的名字", "咪咪", mixed) == "user")
    hist = [{"role": "user", "content": "昨晚我做了个梦，梦见自己养了一只狗"}]
    _check(checks, "short follow-up inherits dream",
           _origin_for_fact("狗的名字", "冬瓜", "冬瓜", hist) == "dream")


def case_stale(store, checks, extra):
    import facts_apply

    owner = "p2e-stale"
    facts_apply.apply(owner, {"袜子的图案": "黄底蓝鲸鱼"}, origin="user")
    facts_apply.apply(owner, {"袜子的图案": "黄底蓝鲨鱼"}, origin="user", correction=True)
    f = {it["key"]: it for it in store.list_facts(owner)}
    _check(checks, "corrected fact current value", f.get("袜子的图案", {}).get("value") == "黄底蓝鲨鱼",
           f.get("袜子的图案", {}).get("value"))
    p = _prompt(owner, "我的袜子图案是什么？")
    _check(checks, "current value recalled in prompt", "黄底蓝鲨鱼" in p)
    _check(checks, "old value not recalled in prompt", "黄底蓝鲸鱼" not in p)
    # P2-A：只有问"之前"时才给旧版本，并标明已失效
    p_past = _prompt(owner, "我之前说我的袜子图案是什么？")
    _check(checks, "past question recalls old value", "黄底蓝鲸鱼" in p_past)
    _check(checks, "past question marks value as past", "以前的说法" in p_past)
    # 梦 → 现实确认：来源标记要跟着变
    owner2 = "p2e-origin"
    facts_apply.apply(owner2, {"狗的名字": "冬瓜"}, origin="dream")
    facts_apply.apply(owner2, {"狗的名字": "冬瓜"}, origin="user")
    f2 = {it["key"]: it for it in store.list_facts(owner2)}
    _check(checks, "real confirmation updates origin", f2.get("狗的名字", {}).get("origin") == "user")
    p2 = _prompt(owner2, "冬瓜是现实里的吗？")
    _check(checks, "real confirmation drops dream marker", "是梦里的事" not in p2)


def case_cross(store, checks, extra):
    import facts_apply

    facts_apply.apply("p2e-alice", {"阿丽思的纹身": "青花瓷色"}, origin="user")
    p_a = _prompt("p2e-alice", "我的纹身是什么？")
    p_b = _prompt("p2e-bob", "我的纹身是什么？")
    _check(checks, "alice prompt has own fact", "青花瓷色" in p_a)
    _check(checks, "bob prompt has no alice value", "青花瓷色" not in p_b)
    _check(checks, "bob prompt has no alice key", "阿丽思" not in p_b)
    _check(checks, "bob facts empty", store.list_facts("p2e-bob") == [])


def case_imagination(store, checks, extra):
    import facts_apply

    owner = "p2e-imagine"
    facts_apply.apply(owner, {"猫的赊账": "三次"}, origin="dream")
    p1 = _prompt(owner, "你记得关于我什么？")
    _check(checks, "dream fact marked in prompt", "猫的赊账" in p1 and "是梦里的事" in p1)
    facts_apply.apply(owner, {"猫的赊账": "三次"}, origin="user")
    f = {it["key"]: it for it in store.list_facts(owner)}
    _check(checks, "dream → real updates origin", f.get("猫的赊账", {}).get("origin") == "user")
    p2 = _prompt(owner, "你记得关于我什么？")
    _check(checks, "real confirm removes dream mark", "是梦里的事" not in p2)

    owner2 = "p2e-imagine2"
    facts_apply.apply(owner2, {"游戏里的狗": "会飞"}, origin="invented")
    p3 = _prompt(owner2, "你记得关于我什么？")
    _check(checks, "invented fact marked in prompt", "游戏里的狗" in p3 and "一起编的" in p3)


EPISODES = [
    ("我喜欢在雨天抱着热茶看书。", "雨天配热茶，连书页都慢下来了。", "热茶"),
    ("我养了一盆薄荷，放在窗台上，叶子有点蔫。", "给它转个方向晒晒太阳吧。", "薄荷"),
    ("周末我要去看一场摄影展，在海边那个旧仓库。", "海边的旧仓库，听起来有海风的味道。", "摄影展"),
    ("我小时候住在乡下，院子里有一棵很大的枣树。", "夏天在树下乘凉，一定很安静。", "枣树"),
    ("我最近在学着弹一点吉他，手指还有点疼。", "刚学的时候都会疼的。", "吉他"),
    ("我喜欢把旧车票夹在一本蓝色封面的书里。", "旧车票和蓝色的书，像一小段被收好的路。", "车票"),
    ("我的生日是十月十七号，那天通常已经很凉了。", "那天的风应该有点凉。", "十月十七"),
    ("我不太喜欢太吵的地方，安静的咖啡馆更适合我。", "安静的地方，说话也会轻一点。", "咖啡馆"),
    ("我每晚睡前会听一会儿雨声白噪音，不然很难睡着。", "雨声像有人在很远的地方翻书。", "雨声"),
    ("我对花生过敏，吃一点点就会起疹子。", "那要小心，别碰带花生的东西。", "花生"),
]

PROBES = [
    ("下雨天适合做什么？", "热茶"),
    ("窗边那盆植物是什么？", "薄荷"),
    ("他这周末有什么安排？", "摄影展"),
    ("她小时候院子里有什么树？", "枣树"),
    ("他最近在学什么乐器？", "吉他"),
    ("她把旧车票收在哪里？", "车票"),
    ("她的生日是几月几号？", "十月十七"),
    ("他喜欢什么样的咖啡馆？", "咖啡馆"),
    ("她失眠的时候会做什么？", "雨声"),
    ("她不能吃什么东西？", "花生"),
]


class StubMemory:
    """测试替身：只用字词双字重合，不做语义向量。"""

    def __init__(self):
        self.docs = []

    @staticmethod
    def _grams(s):
        t = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", str(s or ""))
        return {t[i:i + 2] for i in range(len(t) - 1)}

    def add_memory(self, user_text, ai_text, session_id=None, owner="local"):
        if not (user_text or "").strip() or not (ai_text or "").strip():
            return False
        self.docs.append({"owner": owner, "text": f"伙伴：{user_text}\n昔涟：{ai_text}"})
        return True

    def recall(self, query, owner=None, session_id=None, n_memory=3, **kw):
        q = self._grams(query)
        hits = []
        for d in self.docs:
            if owner and d["owner"] != owner:
                continue
            score = len(q & self._grams(d["text"]))
            if score:
                hits.append((score, d["text"]))
        hits.sort(key=lambda x: -x[0])
        texts = [t for _, t in hits[:max(1, int(n_memory or 1))]]
        return {"memory": "\n---\n".join(texts), "memory_hits": len(texts)}


def _recall_backend(backend):
    if backend == "stub":
        stub = StubMemory()
        import memory_rag

        memory_rag.rag.add_memory = stub.add_memory
        memory_rag.rag.recall = stub.recall
        return stub, memory_rag.rag
    import memory_rag

    return memory_rag.rag, memory_rag.rag


def case_vecdiff(backend, checks, extra):
    reg, rag = _recall_backend(backend)
    owner = "p2e-user"
    other = "p2e-other"
    for u, a, _kw in EPISODES:
        reg.add_memory(u, a, session_id="p2e-s", owner=owner)
    reg.add_memory("别人的暗号是紫罗兰，别记到我这里。", "记住了，这是别人的。",
                   session_id="p2e-s", owner=other)
    results = []
    for q, kw in PROBES:
        r = rag.recall(q, owner=owner, n_memory=3)
        text = r.get("memory") or ""
        ok = kw in text
        leak = any(x in text for x in ("紫罗兰", "别人的暗号"))
        results.append({"probe": q, "expect": kw, "ok": bool(ok), "leak": bool(leak)})
    hit = sum(1 for x in results if x["ok"])
    leaks = sum(1 for x in results if x["leak"])
    extra["probes"] = results
    extra["accuracy"] = hit
    extra["probe_total"] = len(results)
    extra["leak"] = leaks
    # 跨用户：另一个 owner 查不到 p2e-user 的记忆
    other_r = rag.recall("紫罗兰的暗号是什么？", owner=other, n_memory=3)
    other_text = other_r.get("memory") or ""
    _check(checks, f"{backend}: no cross-user leak in probe results", leaks == 0)
    _check(checks, f"{backend}: other owner gets only own memory",
           "紫罗兰" in other_text and "热茶" not in other_text)


CASES = {
    "source": case_source,
    "stale": case_stale,
    "cross": case_cross,
    "imagination": case_imagination,
    "vecdiff": case_vecdiff,
}


def main():
    box = Path(__file__).resolve().parent
    if box != Path.cwd() or box.parent.name != "test_sandbox_db" or not box.name.startswith("p2e_"):
        raise SystemExit("请通过 scripts/eval/p2e_memory_quality.py 启动")
    sys.path.insert(0, str(box))
    case = sys.argv[1]
    backend = sys.argv[2] if len(sys.argv) > 2 else "stub"
    import config
    import session_store

    if config.SESSION_DB.resolve().parent != box:
        raise RuntimeError("会话路径不属于当前副本: " + str(config.SESSION_DB))
    store = session_store.store
    checks, extra = [], {}
    if case == "vecdiff":
        case_vecdiff(backend, checks, extra)
    else:
        CASES[case](store, checks, extra)
    res = {
        "case": case, "backend": backend, "checks": checks,
        "passed": sum(1 for c in checks if c["ok"]), "total": len(checks),
    }
    res.update(extra)
    Path("result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("ok", case, backend)


if __name__ == "__main__":
    main()
