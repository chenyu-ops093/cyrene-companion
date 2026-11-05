"""参数密钥面板：没有 API Key 时在页面上直接填。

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

from pathlib import Path
import streamlit as st


def _key_setup_panel() -> bool:
    """没有 Key 时显示填写卡片；已保存返回 True。"""
    try:
        import config as _cfg

        if _cfg.api_key():
            return False
    except Exception:
        return False

    st.markdown("### 还差最后一步：填一个 API Key")
    st.caption(
        "这个 Key 存在你本机的 .env 里，不会上传。\n\n"
        "MiniMax：platform.minimaxi.com → 控制台 → API 密钥 → 新建\n\n"
        "OpenAI：platform.openai.com/api-keys"
    )
    _c1, _c2 = st.columns([4, 1])
    _k = _c1.text_input("API Key", type="password", placeholder="把 Key 粘在这里（sk-... 或 MiniMax 的 key）",
                        label_visibility="collapsed")
    _which = st.radio("这是哪个平台的 Key？", ["MiniMax", "OpenAI"], horizontal=True)
    if _c2.button("保存并开始", type="primary", use_container_width=True) and _k.strip():
        env_path = Path(__file__).resolve().parents[1] / ".env"
        lines = []
        if env_path.is_file():
            lines = env_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        name = "MINIMAX_API_KEY" if _which == "MiniMax" else "OPENAI_API_KEY"
        out, done = [], False
        for ln in lines:
            if ln.strip().startswith(f"{name}="):
                out.append(f"{name}={_k.strip()}")
                done = True
            else:
                out.append(ln)
        if not done:
            out.append(f"{name}={_k.strip()}")
        if _which == "OpenAI" and not any(l.startswith("MODEL_BASE_URL=") for l in out):
            out.append("MODEL_BASE_URL=https://api.openai.com/v1")
        if _which == "MiniMax" and not any(l.startswith("MODEL_BASE_URL=") for l in out):
            out.append("MODEL_BASE_URL=https://api.minimaxi.com/v1")
            out.append("MODEL=MiniMax-M3")
        env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
        # 立刻生效：config 读的是环境变量，这里同步一份，免得非要重启
        import os as _os

        _os.environ[name] = _k.strip()
        for _ln in out:
            if _ln.startswith("MODEL_BASE_URL="):
                _os.environ["MODEL_BASE_URL"] = _ln.split("=", 1)[1]
            elif _ln.startswith("MODEL="):
                _os.environ["MODEL"] = _ln.split("=", 1)[1]
        st.success("保存好了，正在启动…")
        st.rerun()
    return True


