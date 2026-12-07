"""语义相似度：拿 zh_embedding 的模型算向量，带磁盘缓存。

为什么单独一层
    heavy.py 原来的去重比的是"开头 24 个字一样"——换个说法就绕过去了
    （"等会儿讲小时候的事" / "欠你一场小时候的故事" 会被当成两句）。
    这里用向量比语义，把换个说法的同一件事收成一个。

对外
    vec(text) -> list[float] | None        单个向量（带缓存）
    cosine(a, b) -> float
    best(text, items) -> tuple[int, float]  跟 items 里最像的第几条、分数
"""

from __future__ import annotations

import hashlib
import json
import math
import threading
from pathlib import Path

import config

CACHE_FILE = config.BASE_DIR / "semantic_cache.json"
MAX_CACHE = 3000

_lock = threading.Lock()
_cache: dict[str, list[float]] | None = None


def _load() -> dict[str, list[float]]:
    global _cache
    if _cache is not None:
        return _cache
    data: dict[str, list[float]] = {}
    try:
        if CACHE_FILE.is_file():
            raw = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data = {k: v for k, v in raw.items() if isinstance(v, list) and v}
    except Exception:
        data = {}
    _cache = data
    return data


def _save() -> None:
    try:
        data = _load()
        if len(data) > MAX_CACHE:
            for k in list(data)[: len(data) - MAX_CACHE]:
                data.pop(k, None)
        CACHE_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _key(text: str) -> str:
    return hashlib.sha1(text.strip().encode("utf-8")).hexdigest()


def vec(text: str) -> list[float] | None:
    t = (text or "").strip()
    if not t:
        return None
    data = _load()
    k = _key(t)
    if k in data:
        return data[k]
    try:
        from zh_embedding import ZhEmbeddingFunction

        v =ZhEmbeddingFunction().embed_documents([t])[0]
    except Exception:
        return None
    with _lock:
        data = _load()
        data[k] = v
        _save()
    return v


def cosine(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def best(text: str, items: list[str]) -> tuple[int, float]:
    """返回 (下标, 分数)；items 为空返回 (-1, 0.0)。"""
    if not items:
        return -1, 0.0
    q = vec(text)
    if q is None:
        return -1, 0.0
    best_i, best_s = -1, 0.0
    for i, it in enumerate(items):
        s = cosine(q, vec(it))
        if s > best_s:
            best_i, best_s = i, s
    return best_i, best_s


def similar(text: str, items: list[str], threshold: float = 0.87) -> int:
    """最像且超过阈值的那条的**下标**；没有就 -1。"""
    i, s = best(text, items)
    return i if s >= threshold else -1
