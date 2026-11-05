"""会话小工具：标签、切换、解析当前 session id。

2026-11 从 app.py 搬出来；行为逐字未改。
"""
from __future__ import annotations

import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
if str(_p) not in _sys.path:
    _sys.path.insert(0, str(_p))
del _sys, _pathlib, _p

import config
import streamlit as st
from session_store import store


def _session_label(session: dict) -> str:
    title = (session.get("title") or "未命名会话").strip()
    count = session.get("message_count", 0)
    updated = (session.get("updated_at") or "")[5:16]
    return f"{title}（{count} 条 · {updated}）"


def _switch_session(session_id: str) -> None:
    st.session_state["session_id"] = session_id
    st.session_state["session_gen"] = st.session_state.get("session_gen", 0) + 1
    st.session_state.pop("last_trace", None)
    st.session_state.pop("last_turn_id", None)
    if not config.IS_CLOUD:
        try:
            st.query_params["s"] = session_id
        except Exception:
            pass


def _resolve_session_id() -> str:
    """URL 深链 -> 本浏览器会话 -> 新建/最近一个。"""
    if not config.IS_CLOUD:
        try:
            wanted = st.query_params.get("s")
        except Exception:
            wanted = None
        if isinstance(wanted, list):
            wanted = wanted[0] if wanted else None
        if wanted and store.session_exists(wanted):
            st.session_state["session_id"] = wanted
            return wanted

    sid = st.session_state.get("session_id")
    if sid and store.session_exists(sid):
        return sid

    # 云端：每个浏览器会话各自一个（互不偷看）；本地：接着最近更新的那个
    sid = store.create_session() if config.IS_CLOUD else store.ensure_default_session()
    st.session_state["session_id"] = sid
    if not config.IS_CLOUD:
        try:
            st.query_params["s"] = sid
        except Exception:
            pass
    return sid


