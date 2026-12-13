"""每轮注入的去重器：用向量比较重复度，决定要不要重复注入。

问题
    <her_self>、<her_intents> 每轮都注入同一批卡片 → 她会反复提同一件事，
    看起来像复读；而不同主题的东西又该被捞出来。

做法
    · 候选条目 → 用本地 embedding 算向量
    · 跟"最近 N 小时内已注入过的"比；余弦相似度 >= 0.92 就跳过
    · 候选之间也互相去重（同一批里别塞两条几乎一样的）
    · 选中的写回 memory_state.json，供下次判断

对外
    pick(items, ttl_hours=3.0, threshold=0.92) -> list[str]
        items: [{"text": ..., "kind": ...}, ...]
"""

from __future__ import annotations

import math
import os
import time
from pathlib import Path

import config
import json_store

STATE_FILE = Path(__file__).resolve().parent / "inject_state.json"
TTL_HOURS = 3.0
THRESHOLD = 0.92


def _embed(texts: list[str]) -> list[list[float]] | None:
    if not texts:
        return []
    # 测试/离线：不要为了去重去下载 fastembed 模型（会卡住整个发布门）
    if os.getenv("XILIAN_NO_EMBED", "").strip().lower() in ("1", "true", "yes", "on"):
        return None
    try:
        from zh_embedding import ZhEmbeddingFunction

        ef = ZhEmbeddingFunction()
        vecs = ef(list(texts))
        return [list(map(float, v)) for v in vecs]
    except Exception:
        return None


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def _recent_state() -> dict:
    st = json_store.load(STATE_FILE, {}) or {}
    now = time.time()
    items = st.get("items") or []
    items = [x for x in items if isinstance(x, dict) and (now - float(x.get("ts") or 0)) < TTL_HOURS * 3600]
    return {"items": items}


def pick(items: list[dict], ttl_hours: float = TTL_HOURS, threshold: float = THRESHOLD) -> list[str]:
    """返回这轮真正该注入的条目文本（已去重）。"""
    cands = [str((x or {}).get("text") or "").strip() for x in (items or [])]
    cands = [c for c in cands if c]
    if not cands:
        return []

    st = _recent_state()
    recent_texts = [str(x.get("text") or "") for x in st.get("items") or []]

    vecs = _embed(cands + recent_texts)
    if vecs is None:
        # embedding 不可用：退回"完全相同的字符串"去重（候选之间也要去）
        seen = set(recent_texts)
        out = []
        for c in cands:
            if c in seen:
                continue
            out.append(c)
            seen.add(c)
    else:
        cand_vecs = vecs[: len(cands)]
        recent_vecs = vecs[len(cands):]
        out = []
        chosen_vecs: list[list[float]] = []
        for text, v in zip(cands, cand_vecs):
            if any(_cos(v, rv) >= threshold for rv in recent_vecs):
                continue
            if any(_cos(v, cv) >= threshold for cv in chosen_vecs):
                continue
            out.append(text)
            chosen_vecs.append(v)

    if out:
        now = time.time()
        merged = st.get("items") or []
        merged += [{"text": t, "ts": now} for t in out]
        merged = merged[-60:]
        json_store.save(STATE_FILE, {"items": merged})
    return out


def reset() -> None:
    json_store.save(STATE_FILE, {"items": []})
