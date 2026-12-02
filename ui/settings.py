"""外观设置：主题、头像、背景、字号。

存 `ui_settings.json`；上传的图片存 `static/user_assets/`，
页面里走 `/app/static/...` 直链（和现有头像一样，避免每次重跑都重编码）。

为什么单独一个文件
    - 不碰人设 / 记忆 / 会话库；换主题不该影响她是谁。
    - 交接时 `ui_settings.json` 可以直接不带，让对方自己选。
"""

from __future__ import annotations

import io
from pathlib import Path

import config
import json_store

SETTINGS_FILE = Path(config.BASE_DIR) / "ui_settings.json"
ASSET_DIR = Path(config.BASE_DIR) / "static" / "user_assets"
ASSET_REL = "static/user_assets"

# 四套主题：都是浅色底，避免 Streamlit 默认组件在深色下对比度崩掉。
# accent / accent2 用于按钮和输入框，strong 用于标题，text 用于正文。
THEMES: dict[str, dict] = {
    "sakura": {
        "label": "樱粉（默认）",
        "gradient": "linear-gradient(135deg, #fff0f5 0%, #fce4ec 50%, #f3e5f5 100%)",
        "accent": "#ff9cac",
        "accent2": "#ffb6c1",
        "strong": "#d8465f",
        "text": "#555555",
        "muted": "#8a6b73",
        "card": "rgba(255, 255, 255, 0.78)",
        "sidebar": "rgba(255, 255, 255, 0.50)",
        "input": "rgba(255, 255, 255, 0.60)",
        "border": "rgba(255, 182, 193, 0.80)",
        "btn_text": "#ffffff",
        "veil": "255, 240, 245",
    },
    "mist": {
        "label": "雾蓝",
        "gradient": "linear-gradient(135deg, #eef6fb 0%, #e3f0f7 50%, #eef0fa 100%)",
        "accent": "#7aa7d9",
        "accent2": "#9fc3e8",
        "strong": "#3f6d9e",
        "text": "#3f4a5a",
        "muted": "#6b7a8c",
        "card": "rgba(255, 255, 255, 0.82)",
        "sidebar": "rgba(255, 255, 255, 0.55)",
        "input": "rgba(255, 255, 255, 0.66)",
        "border": "rgba(150, 190, 225, 0.80)",
        "btn_text": "#ffffff",
        "veil": "255, 255, 255",
    },
    "warm": {
        "label": "暖杏",
        "gradient": "linear-gradient(135deg, #fff8ef 0%, #fdeede 50%, #f7e8dc 100%)",
        "accent": "#d99a6c",
        "accent2": "#e8b98f",
        "strong": "#a86a3f",
        "text": "#5a4a3f",
        "muted": "#8c7668",
        "card": "rgba(255, 255, 255, 0.82)",
        "sidebar": "rgba(255, 255, 255, 0.55)",
        "input": "rgba(255, 255, 255, 0.66)",
        "border": "rgba(225, 190, 160, 0.80)",
        "btn_text": "#ffffff",
        "veil": "255, 248, 239",
    },
    "ink": {
        "label": "墨白",
        "gradient": "linear-gradient(135deg, #f7f8fa 0%, #eef0f3 50%, #f4f5f7 100%)",
        "accent": "#6b7280",
        "accent2": "#9aa3af",
        "strong": "#3f4652",
        "text": "#333a45",
        "muted": "#6b7280",
        "card": "rgba(255, 255, 255, 0.90)",
        "sidebar": "rgba(255, 255, 255, 0.65)",
        "input": "rgba(255, 255, 255, 0.76)",
        "border": "rgba(200, 205, 215, 0.80)",
        "btn_text": "#ffffff",
        "veil": "247, 248, 250",
    },
}

DEFAULTS: dict = {
    "theme": "sakura",
    "background": "",
    "bg_veil": 0.28,
    "avatar_ai": "",
    "avatar_user": "",
    "font_size": 15.5,
}

_VEIL_MIN, _VEIL_MAX = 0.0, 0.8
_FONT_MIN, _FONT_MAX = 14.0, 18.0

# 设置读得很频繁（每条消息都会问一次头像），用 mtime 做一层缓存。
_cache: dict = {"mtime": None, "data": None}


def _asset_name(rel: str) -> str:
    rel = str(rel or "").replace("\\", "/").strip()
    if not rel.startswith(ASSET_REL + "/"):
        return ""
    name = Path(rel).name
    if not name or name in (".", ".."):
        return ""
    return name


def asset_url(rel: str | None) -> str:
    """把 `static/user_assets/x.png` 变成带版本戳的直链；文件不在就返回空串。"""
    name = _asset_name(rel or "")
    if not name:
        return ""
    path = ASSET_DIR / name
    if not path.is_file():
        return ""
    try:
        version = int(path.stat().st_mtime_ns)
    except OSError:
        version = 0
    return f"/app/static/{ASSET_REL[len('static/'):]}/{name}?v={version}"


def _clamp(value, low: float, high: float, default: float) -> float:
    try:
        return max(low, min(high, float(value)))
    except (TypeError, ValueError):
        return default


def _validate(raw: dict) -> dict:
    out = dict(DEFAULTS)
    if isinstance(raw, dict):
        for key in DEFAULTS:
            if key in raw:
                out[key] = raw[key]

    theme = str(out.get("theme") or "sakura")
    out["theme"] = theme if theme in THEMES else "sakura"
    out["bg_veil"] = round(_clamp(out.get("bg_veil"), _VEIL_MIN, _VEIL_MAX, DEFAULTS["bg_veil"]), 2)
    out["font_size"] = round(_clamp(out.get("font_size"), _FONT_MIN, _FONT_MAX, DEFAULTS["font_size"]), 1)

    for key in ("avatar_ai", "avatar_user", "background"):
        name = _asset_name(out.get(key) or "")
        out[key] = f"{ASSET_REL}/{name}" if name and (ASSET_DIR / name).is_file() else ""
    return out


def load() -> dict:
    """读设置；文件坏了/没有就用默认值。"""
    try:
        mtime = SETTINGS_FILE.stat().st_mtime if SETTINGS_FILE.is_file() else 0
    except OSError:
        mtime = 0
    if _cache.get("mtime") == mtime and isinstance(_cache.get("data"), dict):
        return dict(_cache["data"])

    raw = json_store.load(SETTINGS_FILE, {})
    data = _validate(raw if isinstance(raw, dict) else {})
    _cache["mtime"] = mtime
    _cache["data"] = data
    return dict(data)


def save(patch: dict | None = None) -> dict:
    """合并保存；返回保存后的完整设置。"""
    data = load()
    if isinstance(patch, dict):
        data.update(patch)
    data = _validate(data)
    ok = json_store.save(SETTINGS_FILE, data)
    if ok:
        try:
            _cache["mtime"] = SETTINGS_FILE.stat().st_mtime
        except OSError:
            _cache["mtime"] = 0
        _cache["data"] = data
    else:
        _cache["mtime"] = None
        _cache["data"] = None
    return dict(data)


def reset() -> dict:
    """恢复默认外观（不删已上传的图片，只把引用清空）。"""
    return save(dict(DEFAULTS))


def save_image(kind: str, data: bytes) -> str:
    """保存用户上传的图片，返回相对路径（`static/user_assets/...`）。

    kind: avatar_ai / avatar_user / background
    头像缩到 256，背景缩到 1920；都做真实图片校验，改后缀的假图会被拒绝。
    """
    if kind not in ("avatar_ai", "avatar_user", "background"):
        raise ValueError("未知的图片类型")
    if not data:
        raise ValueError("图片是空的")
    if len(data) > 12 * 1024 * 1024:
        raise ValueError("图片太大（上限 12MB）")

    try:
        from PIL import Image
    except Exception as exc:  # pragma: no cover - Pillow 在 requirements 里
        raise ValueError("没有安装 Pillow，暂时不能上传图片") from exc

    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as exc:
        raise ValueError("这不是一张能识别的图片") from exc

    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    for old in ASSET_DIR.glob(kind + ".*"):
        try:
            old.unlink()
        except OSError:
            pass

    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
    if kind == "background":
        if img.mode in ("RGBA", "LA"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img, mask=img.split()[-1])
            img = bg
        else:
            img = img.convert("RGB")
        img.thumbnail((1920, 1920), resample)
        name = "background.jpg"
        img.save(ASSET_DIR / name, "JPEG", quality=88, optimize=True)
    else:
        img = img.convert("RGBA")
        img.thumbnail((256, 256), resample)
        name = f"{kind}.png"
        img.save(ASSET_DIR / name, "PNG", optimize=True)

    return f"{ASSET_REL}/{name}"


def clear_image(kind: str) -> str:
    """删掉某类图片，返回空串（给设置面板的「清除」用）。"""
    if kind not in ("avatar_ai", "avatar_user", "background"):
        return ""
    for old in ASSET_DIR.glob(kind + ".*"):
        try:
            old.unlink()
        except OSError:
            pass
    return ""
