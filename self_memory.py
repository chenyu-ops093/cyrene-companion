"""她自己的记忆层：从她**自己刚说的话**里，抽出最多 1 条"关于她自己"的东西。

三条硬规矩
1. 必须能对应到她原话里的一个子串（对不上就丢弃）→ 不可能编造
2. 只收"稳定的东西"：承诺 / 偏好 / 想做的事 / 不喜欢的事
3. 每轮固定注入 2~3 条（走 facts 那种"不检索"的路）

对外
    maybe_extract(user_text, answer, session_id=None) -> dict | None
    cards(n=3) -> list[str]
    render(n=3) -> str          （给 context_builder 用）
"""

from __future__ import annotations
import json_store

import json
import re
import time
from datetime import date, timedelta
from pathlib import Path

import config

BASE = Path(config.BASE_DIR)
COLLECTION = "xilian_self"
TRIGGERS = (
    "下次", "以后", "等下", "等", "上次", "昨天", "回头", "之后",
    "答应", "约定", "说好", "一定", "一定不会忘", "等你",
    "喜欢", "不喜欢", "讨厌", "想要", "想给你", "特别想", "舍不得",
)
KINDS = ("promise", "preference", "wish", "dislike", "interest")
# 卡片不是永久的：偏好可以留久一点，答应过的事和一时兴起的念头会过期。
TTL_DAYS = {"preference": 365, "dislike": 365, "promise": 30, "wish": 60, "interest": 60}


def _expires(kind: str, day: date | None = None) -> str:
    base = day or date.today()
    return (base + timedelta(days=int(TTL_DAYS.get(kind, 180)))).isoformat()


def _expired(meta: dict | None, today: date | None = None) -> bool:
    exp = str((meta or {}).get("expires_at") or "")[:10]
    if not exp:
        return False
    return exp < (today or date.today()).isoformat()


def _owner_ok(meta: dict | None, owner: str) -> bool:
    """老卡片没有 owner：只让 local 看，避免群友/访客串味。"""
    m = str((meta or {}).get("owner") or "")
    owner = owner or "local"
    return m == owner or (not m and owner == "local")

PROMPT = """下面是你（昔涟）刚刚对伙伴说的一句话：

「{answer}」

请判断：这句话里有没有一句**关于你自己**的、值得留存的东西？
只可能是这四类：
- promise：你答应、或说"下次/以后/等你…"要做的事
- preference：你明确喜欢什么
- wish：你自己想做的事
- dislike：你明确不喜欢什么
- interest：你自己忽然对某个话题生出兴趣（「这个人家想再看看」）

严格输出 JSON（不要多余文字）：
{{"found": true, "quote": "……", "kind": "promise|preference|wish|dislike"}}
或
{{"found": false}}

要求：
- quote 必须是上面那段话里**原文连续的一句话**（可以只取其中一小段，但一个字都不能改）
- 没有就 found:false，别硬凑
- 只在"关于你自己"时才算；你在哄他、安慰他、复述他的话，都不算
"""


def _strip_codes(text: str) -> str:
    """去掉 [happy] 这类贴纸代码和多余空白。"""
    text = re.sub(r"\[[a-zA-Z_]{2,20}\]", "", text or "")
    return re.sub(r"\s+", " ", text).strip()


def _norm(s: str) -> str:
    s = re.sub(r"[\s\u3000]+", "", s or "")
    return re.sub(r"[，。！？、；：「」『』（）()~～♪…·,.!?;:\"'`]", "", s)


def _coll():
    import chromadb

    from zh_embedding import ZhEmbeddingFunction

    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    return client.get_or_create_collection(COLLECTION, embedding_function=ZhEmbeddingFunction())


def _load_extra() -> dict:
    """少量需要"可关闭/已失效"标记的卡片信息。"""
    f = BASE / "self_memory.json"
    try:
        if f.is_file():
            return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {"dropped": []}


def _save_extra(data: dict) -> None:
    try:
        json_store.save(BASE / "self_memory.json", data)
    except Exception:
        pass


def drop_card(text: str) -> None:
    data = _load_extra()
    data.setdefault("dropped", []).append(_norm(text)[:80])
    _save_extra(data)


def maybe_extract(
    user_text: str, answer: str, session_id: str | None = None, owner: str = "local"
) -> dict | None:
    """试着记一条"关于她自己"的东西；成功返回卡片，失败/不值得返回 None。"""
    answer = (answer or "").strip()
    if len(answer) < 12:
        return None
    if not any(t in answer for t in TRIGGERS):
        return None

    try:
        from simple_agent.agent import plain_completion

        raw = plain_completion(PROMPT.format(answer=answer[:800]), temperature=0.2, max_tokens=200).strip()
    except Exception:
        return None

    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except Exception:
        return None
    if not obj.get("found"):
        return None

    quote = str(obj.get("quote") or "").strip()
    kind = str(obj.get("kind") or "").strip()
    if kind not in KINDS:
        kind = "wish"

    # === 硬校验：必须是原话子串 ===
    if len(_norm(quote)) < 4:
        return None
    if _norm(quote) not in _norm(answer):
        return None

    text = _strip_codes(quote)[:60]
    dropped = set(_load_extra().get("dropped") or [])
    if _norm(text)[:80] in dropped:
        return None

    try:
        col = _coll()
        # 去重只跟同一个人的卡片比（不然群友一句相似的话会把你的卡挡住）
        existing = list(
            zip(
                (got := col.get(include=["documents", "metadatas"]) or {}).get("documents") or [],
                got.get("metadatas") or [],
            )
        )
        for old, old_meta in existing:
            if not _owner_ok(old_meta, owner):
                continue
            a, b = _norm(str(old or "")), _norm(text)
            if a and (a == b or a in b or b in a) and len(b) >= 4:
                return None
        col.add(
            ids=[f"self_{int(time.time() * 1000)}"],
            documents=[text],
            metadatas=[
                {
                    "kind": kind,
                    "day": date.today().isoformat(),
                    "session": str(session_id or "")[:40],
                    "owner": owner or "local",
                    "expires_at": _expires(kind),
                }
            ],
        )
    except Exception:
        return None

    # promise 类 → 进"未完成的事"，到期会提醒她去做
    try:
        if kind == "promise":
            import intents as _it

            _it.add(text, source=f"self_memory:{session_id or ''}")
    except Exception:
        pass

    return {"text": text, "kind": kind}


def cards(n: int = 3, owner: str = "local") -> list[str]:
    """最近 n 条（跳过被丢弃的、过期的、别人的）。"""
    try:
        col = _coll()
        got = col.get(include=["documents", "metadatas"])
    except Exception:
        return []
    docs = list(zip(got.get("documents") or [], got.get("metadatas") or []))
    dropped = set(_load_extra().get("dropped") or [])
    out: list[str] = []
    for doc, meta in reversed(docs):
        if _expired(meta) or not _owner_ok(meta, owner):
            continue
        text = str(doc or "").strip()
        if not text or _norm(text)[:80] in dropped:
            continue
        out.append(text)
        if len(out) >= n:
            break
    return out


def _cards_with_kind(n: int = 6, owner: str = "local") -> list[tuple[str, str]]:
    try:
        col = _coll()
        got = col.get(include=["documents", "metadatas"])
    except Exception:
        return []
    docs = list(zip(got.get("documents") or [], got.get("metadatas") or []))
    dropped = set(_load_extra().get("dropped") or [])
    out: list[tuple[str, str]] = []
    for doc, meta in reversed(docs):
        if _expired(meta) or not _owner_ok(meta, owner):
            continue
        text = _strip_codes(str(doc or "")).strip()
        if not text or _norm(text)[:80] in dropped:
            continue
        out.append((text, str((meta or {}).get("kind") or "")))
        if len(out) >= n:
            break
    return out


def render(n: int = 6, owner: str = "local") -> str:
    """按类型分组注入，且每轮去重（最近 3 小时注入过的不再重复）。"""
    rows = _cards_with_kind(n * 3, owner)
    if not rows:
        return ""
    try:
        import inject_dedupe

        allowed = set(inject_dedupe.pick([{"text": t, "kind": k} for t, k in rows], n=len(rows)) if False else
                      inject_dedupe.pick([{"text": t, "kind": k} for t, k in rows]))
    except Exception:
        allowed = {t for t, _ in rows}
    if not allowed:
        return ""

    buckets: dict[str, list[str]] = {"promise": [], "preference": [], "dislike": [], "wish": [], "interest": []}
    for text, kind in rows:
        if text not in allowed:
            continue
        key = kind if kind in buckets else "preference"
        if len(buckets[key]) < 3:
            buckets[key].append(text)

    # 自动提起每天最多 2 次：额度用满就把答应过的事这段收起来
    try:
        import promise_limit as _pl4

        if not _pl4.may_mention():
            buckets["promise"] = []
    except Exception:
        pass

    parts = []
    # 「答应过的事」现在由 promise_ledger 统一管（带 open/settled）。
    # 这里再注入一份会有两个来源，容易一边说"记着呢"一边还在欠着。
    said = buckets["preference"] + buckets["wish"] + buckets["dislike"]
    if said:
        parts.append(
            "【你自己说过的话 / 你的偏好】（你亲口说过的；他问起、或正好接到这个话题时再提，"
            "**别自己当新话题往外倒**——「顺带说件小事」那种不要；不用每轮都提）\n"
            + "\n".join(f"- {x[:40]}" for x in said[:3])
        )
    if buckets["interest"]:
        parts.append(
            "【你最近生出兴趣的方向】（聊到相关话题可以说「人家最近在想这个」）\n"
            + "\n".join(f"- {x}" for x in buckets["interest"])
        )
    if not parts:
        return ""
    return "\n<her_self>\n" + "\n\n".join(parts) + "\n</her_self>\n"


INTEREST_PROMPT = """你刚读完一段内容，留下了这段笔记：

「{note}」

请判断：这段内容有没有让你（昔涟）对**某个方向**生出想继续了解的兴趣？
如果有，用你自己的语气写一句（第一人称，15~30 字），并且：
- 必须是**你自己**的兴趣，不是总结作者观点
- 话题要具体（例如「哲学里关于时间的部分」，而不是「哲学」）
- 严格输出 JSON：{{"found": true, "quote": "……", "topic": "不超过 10 字的领域名"}}
- 没有就输出 {{"found": false}}
"""


def maybe_extract_interest(
    note: str, source: str = "", session_id: str | None = None, owner: str = "local"
) -> dict | None:
    """从她刚写的读书/阅读笔记里，抽一条"她由此生出的兴趣"。"""
    note = (note or "").strip()
    if len(note) < 20:
        return None
    try:
        from simple_agent.agent import plain_completion

        raw = plain_completion(
            INTEREST_PROMPT.format(note=note[:900]), temperature=0.5, max_tokens=220
        ).strip()
    except Exception:
        return None

    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except Exception:
        return None
    if not obj.get("found"):
        return None

    text = _strip_codes(str(obj.get("quote") or "")).strip()[:60]
    topic = str(obj.get("topic") or "").strip()[:12]
    if len(_norm(text)) < 4:
        return None

    # 落地校验：兴趣的话题词必须能在笔记里找到（防止凭空编兴趣）
    note_norm = _norm(note)
    grams = [topic[i : i + 2] for i in range(max(1, len(topic) - 1)) if len(topic) >= 2]
    if grams and not any(g in note_norm for g in grams):
        return None

    dropped = set(_load_extra().get("dropped") or [])
    if _norm(text)[:80] in dropped:
        return None

    try:
        col = _coll()
        got = col.get(include=["documents", "metadatas"]) or {}
        existing = list(zip(got.get("documents") or [], got.get("metadatas") or []))
        for old, old_meta in existing:
            if not _owner_ok(old_meta, owner):
                continue
            a, b = _norm(str(old or "")), _norm(text)
            if a and (a == b or a in b or b in a) and len(b) >= 4:
                return None
        col.add(
            ids=[f"self_{int(time.time() * 1000)}"],
            documents=[text],
            metadatas=[
                {
                    "kind": "interest",
                    "topic": topic or "",
                    "source": str(source)[:60],
                    "day": date.today().isoformat(),
                    "session": str(session_id or "")[:40],
                    "owner": owner or "local",
                    "expires_at": _expires("interest"),
                }
            ],
        )
    except Exception:
        return None
    return {"text": text, "kind": "interest", "topic": topic}
