"""跨重跑的小缓存：Streamlit 每次交互都会重跑整页，贵的东西别每次都算。

为什么不用 st.cache_data
    - 这里缓存的值很小（几十条 dict / 两个整数），不需要序列化；
    - 要跨会话共享、按秒过期，不想被参数哈希、UI 上下文这些东西牵着走；
    - app.py 的模块级变量每次重跑都会重建，所以缓存必须放在一个被 import 的模块里
      （import 过的模块留在 sys.modules 里，跨重跑是同一份）。

用法
    from ui.rerun_cache import cached, drop
    counts = cached("rag_counts", 60.0, rag.counts)
    ...
    drop("reading_notes")     # 改完数据想让下次重跑立刻重新读
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, Any]] = {}


def cached(key: str, ttl: float, fn: Callable[[], Any]) -> Any:
    """key 在 ttl 秒内命中就直接返回，否则调用 fn() 并记下来。

    fn() 抛异常不会写缓存，异常照常抛给调用方（调用方自己决定要不要吞）。
    """
    now = time.time()
    with _LOCK:
        hit = _CACHE.get(key)
        if hit is not None and (now - hit[0]) < ttl:
            return hit[1]
    value = fn()
    with _LOCK:
        _CACHE[key] = (now, value)
    return value


def drop(prefix: str = "") -> None:
    """丢掉某个前缀的缓存；不传 prefix 就全清。"""
    with _LOCK:
        if not prefix:
            _CACHE.clear()
            return
        for key in [k for k in _CACHE if k.startswith(prefix)]:
            _CACHE.pop(key, None)
