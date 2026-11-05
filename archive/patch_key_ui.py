"""前端填 API Key：没有 key 时，直接在页面上粘，保存后自动重载（幂等）。

伙伴的要求
    "解压 → 输入 API Key → 直接用，不需要命令框"

做法
    · app 启动时若 config.api_key() 为空 → 显示一个卡片：
        把 Key 粘在这里 → [保存]  → 写入 .env（MINIMAX_API_KEY / OPENAI_API_KEY）
    · 保存后 st.rerun()，页面自己就活了
    · 有 key 时完全不显示这块
"""

from __future__ import annotations

# ===== 目录调整补丁（2026-11 整理）：本文件原在项目根，现移入子目录 =====
# 作用：找到项目根（有 config.py 的那一层），保证 import 本地模块、以及所有
# "相对项目根"的路径照样能用。跟本文件在几层目录里无关——别再改成写死的 parents[N]。
import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
del _sys, _pathlib, _p
# ===== 补丁结束 =====

from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app.py"

BLOCK = '''
# ---------- 首次运行：在页面上填 API Key（不用碰命令行） ----------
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
        "这个 Key 存在你本机的 .env 里，不会上传。\\n\\n"
        "MiniMax：platform.minimaxi.com → 控制台 → API 密钥 → 新建\\n\\n"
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
        env_path.write_text("\\n".join(out) + "\\n", encoding="utf-8")
        st.success("保存好了，正在启动…")
        st.rerun()
    return True


if _key_setup_panel():
    st.stop()

'''


def main() -> int:
    t = APP.read_text(encoding="utf-8")
    if "_key_setup_panel" in t:
        print("   已经加过")
        return 0
    anchor = '# ---------- 第二 / 三层：导入项目模块并核对关键接口 ----------'
    assert anchor in t, "找不到模块导入位置"
    t = t.replace(anchor, BLOCK.strip("\n") + "\n\n\n" + anchor, 1)
    APP.write_text(t, encoding="utf-8")
    print("   已加：页面填 Key")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
