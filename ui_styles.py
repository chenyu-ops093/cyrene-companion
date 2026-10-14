"""界面样式（从 app.py 里搬出来，规则顺序与原文件完全一致，视觉不变）。

原 app.py 里有两段 <style>，后一段会覆盖前一段的同名属性；
这里按「先 A 段、后 B 段」的原顺序拼成一份，浏览器计算结果与原来一致。
"""

from __future__ import annotations

import base64

import config

_IMG_CACHE: dict[str, str | None] = {}

DEFAULT_GRADIENT = "linear-gradient(135deg, #fff0f5 0%, #fce4ec 50%, #f3e5f5 100%)"

CSS_TEMPLATE = """
/* ================= A 段：原 app.py 上半部分 ================= */
.stApp {
    __BG_STYLE__
    background-blend-mode: overlay;
    background-color: rgba(255, 240, 245, 0.4);
}
/* 1. 【物理强拆】打破 Streamlit 页面居中限制，让整体靠左 */
.block-container, [data-testid="stAppViewBlockContainer"] {
    max-width: 100% !important;
    padding-left: 2rem !important;
    padding-right: 2rem !important;
    margin-left: 0 !important;
    margin-right: auto !important;
}
/* 2. 【找回靠左】聊天记录像微信一样乖乖贴在左边 */
.stChatMessage, [data-testid="stChatMessage"] {
    max-width: 900px !important;
    margin-left: 0 !important;
    margin-right: auto !important;
    width: 100% !important;
}
/* ================= 最终极：粉色彻底覆盖白色 ================= */
/* 1. 外层容器彻底透明，去掉所有内边距，不再露出任何白边 */
[data-testid="stBottomBlockContainer"],
[data-testid="stBottom"] {
    max-width: 900px !important;
    margin: 0 auto 20px auto !important;
    background: transparent !important;
    padding: 0 !important;
    border: none !important;
    box-shadow: none !important;
}
/* 2. 让内层容器（包着输入框的那层）变成粉色的胶囊本体 */
[data-testid="stChatInputContainer"],
[data-testid="stChatInput"] {
    background: rgba(255, 255, 255, 0.6) !important;
    border: 2px solid rgba(255, 182, 193, 0.9) !important;
    border-radius: 999px !important;
    box-shadow: 0 4px 15px rgba(255, 182, 193, 0.4) !important;
    width: 100% !important;
    padding: 0 !important;
    backdrop-filter: blur(15px) !important;
}
/* 3. 最内层的文字输入框保持透明，让外面粉色的胶囊显露 */
[data-testid="stChatInput"] textarea {
    background: transparent !important;
    border: none !important;
    border-radius: 999px !important;
    padding: 15px 25px !important;
    color: #555 !important;
}

/* ================= B 段：原 app.py 下半部分 ================= */
/* 隐藏默认工具栏 */
#MainMenu {visibility: hidden;}
footer {visibility: hidden;}
/* 让顶部栏保持透明，但千万不要隐藏它，否则侧边栏展开按钮会消失 */
header {
    background: transparent !important;
}

/* 设置专属背景图 */
.stApp {
    __BG_IMAGE__
    background-size: cover;
    background-position: center;
    background-attachment: fixed;
    background-blend-mode: overlay;
    background-color: rgba(255, 240, 245, 0.4);
}

/* 聊天框毛玻璃 */
.stChatMessage {
    background-color: rgba(255, 255, 255, 0.5) !important;
    backdrop-filter: blur(15px);
    border-radius: 20px;
    padding: 15px 20px;
    margin: 10px 0;
    box-shadow: 0 6px 12px rgba(255, 182, 193, 0.2);
    border: 1px solid rgba(255, 255, 255, 0.6);
}

/* 可爱的粉色输入框 */
[data-testid="stChatInput"] textarea {
    background: linear-gradient(135deg, rgba(255, 240, 245, 0.6) 0%, rgba(255, 255, 255, 0.4) 100%) !important;
    border: 2px solid rgba(255, 182, 193, 0.8) !important;
    backdrop-filter: blur(10px);
    border-radius: 30px !important;
    box-shadow: 0 4px 15px rgba(255, 182, 193, 0.4) !important;
    color: #555 !important;
    padding: 12px 24px !important;
}
[data-testid="stChatInput"] textarea::placeholder {
    color: #ff9cac !important;
}

/* 侧边栏毛玻璃和按钮 */
section[data-testid="stSidebar"] {
    background-color: rgba(255, 255, 255, 0.5) !important;
    backdrop-filter: blur(20px);
    border-right: 1px solid rgba(255, 255, 255, 0.5);
}
.stButton > button {
    background: linear-gradient(135deg, #ffb6c1, #ff9cac) !important;
    color: white !important;
    border: none !important;
    border-radius: 20px !important;
    box-shadow: 0 4px 10px rgba(255, 156, 172, 0.4) !important;
    transition: all 0.3s ease !important;
}
.stButton > button:hover {
    transform: translateY(-2px) !important;
    box-shadow: 0 6px 15px rgba(255, 156, 172, 0.6) !important;
}
[data-testid="stBottom"], [data-testid="stBottomBlockContainer"] {
    background-color: rgba(255, 240, 245, 0.8) !important;
    backdrop-filter: blur(15px) !important;
}

/* ================= 新增：轨迹/记忆面板的小样式（不覆盖上面的规则） ================= */
.xilian-meta {
    color: #ff9cac;
    font-size: 12px;
    font-style: italic;
}
"""


def get_base64_image(name: str) -> str | None:
    """读取项目根目录下的图片并转成 base64（进程内缓存，读不到就返回 None）。"""
    if name in _IMG_CACHE:
        return _IMG_CACHE[name]
    value: str | None = None
    try:
        path = config.BASE_DIR / name
        if path.is_file():
            value = base64.b64encode(path.read_bytes()).decode()
    except Exception:
        value = None
    _IMG_CACHE[name] = value
    return value


def background_declarations() -> tuple[str, str]:
    """返回 (A 段用的完整背景声明, B 段用的背景声明)；没有图就降级成粉色渐变。"""
    b64 = get_base64_image("background.png")
    if b64:
        image_part = f"background-image: url('data:image/png;base64,{b64}');"
        style_part = (
            f"{image_part} background-size: cover; background-position: center; "
            f"background-attachment: fixed;"
        )
    else:
        image_part = f"background: {DEFAULT_GRADIENT};"
        style_part = image_part
    return style_part, image_part


def build_css() -> str:
    style_part, image_part = background_declarations()
    return CSS_TEMPLATE.replace("__BG_STYLE__", style_part).replace("__BG_IMAGE__", image_part)
