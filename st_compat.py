"""Streamlit 版本兼容小工具。

Streamlit 从 1.49 起用 `width="stretch"` 取代 `use_container_width=True`，
并提示旧参数会在 2025-12-31 之后移除。requirements.txt 没有锁版本，
所以这里做一次版本探测，保证新旧版本都不会因为参数改名而报错。
"""

from __future__ import annotations

import streamlit as st


def wide() -> dict:
    """返回「让元素撑满容器」在当前 Streamlit 版本下的正确参数。"""
    try:
        major, minor = (int(part) for part in str(getattr(st, "__version__", "0")).split(".")[:2])
    except Exception:
        return {"use_container_width": True}
    if (major, minor) >= (1, 49):
        return {"width": "stretch"}
    return {"use_container_width": True}
