"""界面样式（从 app.py 里搬出来，规则顺序与原文件完全一致，视觉不变）。

原 app.py 里有两段 <style>，后一段会覆盖前一段的同名属性；
这里按「先 A 段、后 B 段」的原顺序拼成一份，浏览器计算结果与原来一致。
"""

from __future__ import annotations

import base64

import config
from ui import settings as _ui_settings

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

/* ===== 独立应用窗口模式：把"浏览器感"的东西全部收掉 =====
   （用 launcher/tray.pyw 以 Edge 的 --app 模式打开时，配合这些规则就像个桌面程序） */
/* 注意：不能整个隐藏 stToolbar —— 侧栏收起时「展开」按钮就住在里面。
   只藏它的菜单/状态/部署这些真正的"浏览器感"控件。 */
[data-testid="stToolbar"] {display: flex !important; background: transparent !important;}
[data-testid="stMainMenu"], [data-testid="stStatusWidget"],
.stDeployButton, [data-testid="stAppDeployButton"] {display: none !important;}
[data-testid="stDecoration"] {display: none !important;}    /* 顶部彩色装饰条 */
[data-testid="stStatusWidget"] {display: none !important;}  /* 右下角 Running 状态 */
.stDeployButton {display: none !important;}
#MainMenu {visibility: hidden;}
header[data-testid="stHeader"] {
    height: 0 !important;
    background: transparent !important;
    overflow: visible !important;   /* 高度 0 但别把里面的按钮裁掉 */
}

/* 顶栏高度收成 0 之后，Streamlit 自带的「展开侧栏」按钮也被一起剪掉了——
   侧栏一旦收起就再也点不回来（2026-12-09 用户踩到）。
   Streamlit 1.64 的实际 id 是 stExpandSidebarButton（在 stToolbar 里面），
   这里把它钉到左上角，保证永远有办法把侧栏收回来。 */
[data-testid="stExpandSidebarButton"] {
    position: fixed !important;
    top: 8px !important;
    left: 8px !important;
    z-index: 999999 !important;
    display: flex !important;
    visibility: visible !important;
    background: rgba(255, 255, 255, 0.75) !important;
    border-radius: 10px !important;
    padding: 0 4px !important;
    backdrop-filter: blur(8px);
}
[data-testid="stExpandSidebarButton"] svg {
    color: #b4556c !important;
}

/* 滚动条收窄一点，更像原生应用 */
::-webkit-scrollbar {width: 8px; height: 8px;}
::-webkit-scrollbar-thumb {background: rgba(255, 156, 172, 0.55); border-radius: 999px;}
::-webkit-scrollbar-track {background: transparent;}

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

/* ================= C 段：应用化增强（A+） =================
   目标：把"Streamlit 网页"打扮成"桌面聊天应用"。
   只动视觉，不动任何功能。 */

/* 顶部品牌栏（由 app.py 注入的 HTML） */
.app-topbar {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 10px 18px;
    margin: 0 0 14px 0;
    background: rgba(255, 255, 255, 0.72);
    backdrop-filter: blur(18px) saturate(1.25);
    border: 1px solid rgba(255, 182, 193, 0.5);
    border-radius: 18px;
    box-shadow: 0 8px 24px rgba(255, 156, 172, 0.18);
}
.app-topbar .app-avatar {
    width: 40px !important;
    height: 40px !important;
    border-radius: 50%;
    border: 2px solid rgba(255, 182, 193, 0.95);
    object-fit: cover;
    flex-shrink: 0;
}
.app-topbar .app-titles { display: flex; flex-direction: column; line-height: 1.25; }
.app-topbar .app-name { font-size: 17px; font-weight: 700; color: #d8465f; letter-spacing: 1px; }
.app-topbar .app-sub { font-size: 10px; color: #bda0a8; letter-spacing: 3.5px; }
.app-topbar .app-status {
    margin-left: auto;
    display: flex;
    align-items: center;
    gap: 7px;
    font-size: 12px;
    color: #8a6b73;
    background: rgba(255, 245, 248, 0.9);
    border: 1px solid rgba(255, 182, 193, 0.6);
    border-radius: 999px;
    padding: 5px 12px;
    max-width: 46%;
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
}
.app-topbar .app-dot {
    width: 8px; height: 8px; border-radius: 50%;
    background: #6fd39a;
    box-shadow: 0 0 8px rgba(111, 211, 154, 0.9);
    flex-shrink: 0;
}

/* 主区域：限宽居中（大屏上不再拉满），并收一点上边距 */
[data-testid="stAppViewBlockContainer"], .block-container {
    max-width: 940px !important;
    margin: 0 auto !important;
    padding-top: 1.4rem !important;
    padding-bottom: 6.5rem !important;
}

/* 侧边栏：像导航栏一样窄一些；展开项做成卡片 */
section[data-testid="stSidebar"] { width: 322px !important; }
section[data-testid="stSidebar"] [data-testid="stExpander"] {
    background: rgba(255, 255, 255, 0.62);
    border: 1px solid rgba(255, 182, 193, 0.55) !important;
    border-radius: 14px !important;
    overflow: hidden;
    margin-bottom: 9px;
}
section[data-testid="stSidebar"] [data-testid="stExpander"] summary {
    font-weight: 600;
    color: #c2415c;
    font-size: 14px;
}

/* 按钮：胶囊、紧凑、统一 */
.stButton > button, [data-testid="stFormSubmitButton"] > button, .stDownloadButton > button {
    border-radius: 999px !important;
    padding: 7px 18px !important;
    font-size: 13px !important;
    min-height: 36px !important;
    font-weight: 500 !important;
}

/* 文件上传区：明显的拖拽区 */
[data-testid="stFileUploaderDropzone"] {
    border: 2px dashed rgba(255, 156, 172, 0.8) !important;
    border-radius: 16px !important;
    background: rgba(255, 246, 249, 0.8) !important;
    min-height: 96px;
}

/* 聊天输入：更大更舒服 */
[data-testid="stChatInput"] textarea {
    font-size: 15.5px !important;
    min-height: 54px !important;
    line-height: 1.65 !important;
}

/* 收起底部的那层"底栏底色"，让输入框浮在背景上更干净 */
[data-testid="stBottom"] { background: linear-gradient(to top, rgba(255, 240, 245, 0.92), rgba(255, 240, 245, 0)) !important; }

/* 标题别再是网页那种巨大字号 */
h1 { font-size: 1.55rem !important; letter-spacing: 0.5px; }
h2 { font-size: 1.25rem !important; }

/* 表格/代码块在玻璃背景上也要看得清 */
[data-testid="stCode"] pre, .stCode pre { border-radius: 12px !important; }

/* 常驻悬浮按钮（切换「聊天 / 她的日记」）—— 不用再划回页面顶部 */
.st-key-fab_diary, .st-key-fab_back {
    position: fixed !important;
    right: 26px !important;
    bottom: 112px !important;
    z-index: 100000 !important;
    width: auto !important;
}
.st-key-fab_diary button, .st-key-fab_back button {
    width: 54px !important;
    height: 54px !important;
    min-height: 54px !important;
    border-radius: 50% !important;
    padding: 0 !important;
    font-size: 22px !important;
    line-height: 1 !important;
    background: linear-gradient(135deg, #ffb6c1, #ff8fab) !important;
    box-shadow: 0 10px 26px rgba(255, 120, 150, 0.45) !important;
    border: 2px solid rgba(255, 255, 255, 0.85) !important;
}
.st-key-fab_diary button:hover, .st-key-fab_back button:hover {
    transform: translateY(-2px) scale(1.04) !important;
    box-shadow: 0 14px 30px rgba(255, 120, 150, 0.6) !important;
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


# 背景图允许的文件名（按顺序找，找到哪个用哪个）
BACKGROUND_NAMES = ("background.png", "background.jpg", "background.jpeg", "background.webp")


def find_background_file():
    """在项目根目录找背景图；没有就返回 None。"""
    for name in BACKGROUND_NAMES:
        path = config.BASE_DIR / name
        if path.is_file():
            return path
    return None


def image_mime(path) -> str:
    """按文件头判断真实图片类型。

    为什么要这样：用户很可能把 jpg 直接改名成 .png，
    若声明成 image/png 却塞 jpg 数据，浏览器会渲染失败。
    """
    try:
        head = path.read_bytes()[:12]
    except Exception:
        return "image/png"
    if head[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return "image/png"


def background_declarations(settings: dict | None = None) -> tuple[str, str]:
    """返回 (A 段用的完整背景声明, B 段用的背景声明)。

    优先级：用户上传的背景 > 樱粉主题的根目录 background.* > 主题渐变。
    """
    current = settings or _ui_settings.load()
    theme = _ui_settings.THEMES.get(
        str(current.get("theme") or "sakura"), _ui_settings.THEMES["sakura"]
    )

    custom = _ui_settings.asset_url(current.get("background") or "")
    if custom:
        try:
            veil = max(0.0, min(0.8, float(current.get("bg_veil", 0.28))))
        except (TypeError, ValueError):
            veil = 0.28
        veil_rgb = theme.get("veil", "255, 255, 255")
        image_part = (
            "background-image: linear-gradient("
            f"rgba({veil_rgb}, {veil}), rgba({veil_rgb}, {veil})"
            f"), url('{custom}');"
        )
        style_part = (
            f"{image_part} background-size: cover; background-position: center; "
            f"background-attachment: fixed;"
        )
        return style_part, image_part

    path = find_background_file() if current.get("theme", "sakura") == "sakura" else None
    if path is not None:
        b64 = get_base64_image(path.name)
        if b64:
            mime = image_mime(path)
            try:
                veil = max(0.0, min(0.8, float(current.get("bg_veil", 0.28))))
            except (TypeError, ValueError):
                veil = 0.28
            veil_rgb = theme.get("veil", "255, 240, 245")
            image_part = (
                f"background-image: linear-gradient(rgba({veil_rgb}, {veil}), "
                f"rgba({veil_rgb}, {veil})), url('data:{mime};base64,{b64}');"
            )
            style_part = (
                f"{image_part} background-size: cover; background-position: center; "
                f"background-attachment: fixed;"
            )
            return style_part, image_part

    image_part = f"background: {theme['gradient']};"
    return image_part, image_part


def _theme_overrides(theme: dict, settings: dict) -> str:
    """主题色覆盖：追加在基础样式之后，用更晚的 !important 盖掉硬编码的粉色。"""
    try:
        font_size = max(14.0, min(18.0, float(settings.get("font_size", 15.5))))
    except (TypeError, ValueError):
        font_size = 15.5
    return f"""
/* ================= 外观主题：{theme['label']} ================= */
.stApp {{
    background-color: transparent !important;
    background-blend-mode: normal !important;
}}
.stApp p, .stApp li, .stApp label, .stApp h1, .stApp h2, .stApp h3,
.stApp [data-testid="stMarkdownContainer"] {{
    color: {theme['text']} !important;
}}
.stApp [data-testid="stCaptionContainer"] {{ color: {theme['muted']} !important; }}
h1, h2 {{ color: {theme['strong']} !important; }}

.stChatMessage {{
    background-color: {theme['card']} !important;
    border-color: {theme['border']} !important;
}}
.stChatMessage p, .stChatMessage li {{
    font-size: {font_size}px !important;
    line-height: 1.7 !important;
}}
section[data-testid="stSidebar"] {{ background-color: {theme['sidebar']} !important; }}
section[data-testid="stSidebar"] [data-testid="stExpander"] {{
    background: {theme['card']} !important;
    border-color: {theme['border']} !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] summary {{
    color: {theme['strong']} !important;
}}
[data-testid="stExpander"] {{
    background-color: {theme['card']} !important;
    border-color: {theme['border']} !important;
}}

.app-topbar {{
    background: {theme['card']} !important;
    border-color: {theme['border']} !important;
}}
.app-topbar .app-avatar {{ border-color: {theme['border']} !important; }}
.app-topbar .app-name {{ color: {theme['strong']} !important; }}
.app-topbar .app-sub {{ color: {theme['muted']} !important; }}
.app-topbar .app-status {{
    background: {theme['card']} !important;
    border-color: {theme['border']} !important;
    color: {theme['muted']} !important;
}}
.app-topbar .app-dot {{ background: {theme['accent']} !important; }}
.xilian-meta {{ color: {theme['accent']} !important; }}

.stButton > button, [data-testid="stFormSubmitButton"] > button,
.stDownloadButton > button {{
    background: linear-gradient(135deg, {theme['accent']}, {theme['accent2']}) !important;
    color: {theme['btn_text']} !important;
}}
[data-testid="stChatInputContainer"], [data-testid="stChatInput"] {{
    background: {theme['input']} !important;
    border-color: {theme['border']} !important;
}}
[data-testid="stChatInput"] textarea {{
    background: {theme['input']} !important;
    border-color: {theme['border']} !important;
    color: {theme['text']} !important;
    font-size: {font_size + 0.5}px !important;
}}
[data-testid="stChatInput"] textarea::placeholder {{ color: {theme['muted']} !important; }}
[data-testid="stBottom"] {{
    background: linear-gradient(to top, {theme['sidebar']}, transparent) !important;
}}
[data-testid="stFileUploaderDropzone"] {{
    background: {theme['card']} !important;
    border-color: {theme['border']} !important;
}}
.st-key-fab_diary button, .st-key-fab_back button {{
    background: linear-gradient(135deg, {theme['accent']}, {theme['accent2']}) !important;
}}
::-webkit-scrollbar-thumb {{ background: {theme['accent']} !important; }}
"""


def build_css(settings: dict | None = None) -> str:
    current = settings or _ui_settings.load()
    theme = _ui_settings.THEMES.get(
        str(current.get("theme") or "sakura"), _ui_settings.THEMES["sakura"]
    )
    style_part, image_part = background_declarations(current)
    css = CSS_TEMPLATE.replace("__BG_STYLE__", style_part).replace("__BG_IMAGE__", image_part)
    # 关掉实时毛玻璃：backdrop-filter 要显卡每帧重算，按音量键/弹窗重合成时会整页发糊甚至卡住
    css += """
/* XILIAN_NO_BLUR: 用半透明色块替代实时模糊，省显卡、避免重合成时发糊 */
* {
  backdrop-filter: none !important;
  -webkit-backdrop-filter: none !important;
}
/* 只给聊天卡片/折叠框加底色；别碰容器（否则会像盖了层雾） */
.stChatMessage, [data-testid="stExpander"] {
  background-color: rgba(255, 255, 255, 0.78) !important;
}
/* Streamlit 重跑时会把旧内容调暗（data-stale），看起来就是"蒙了一层雾"——这里抵消掉 */
[data-stale="true"], .stale-element {
  opacity: 1 !important;
  transition: none !important;
  filter: none !important;
}
"""
    css += _theme_overrides(theme, current)
    return css
