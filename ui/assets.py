"""界面资源：把图片变成能用的地址。

2026-11 从 app.py 搬出来；行为逐字未改。

2026-11-21：头像改成 `/app/static/...` 直链（性能）。
    Streamlit 每次重跑都会把「本地图片路径」重新读一遍、重新编码一遍
    （image_to_url）；user.png 其实是 1080×1237 的 JPEG 改了后缀，
    一条消息要 13ms——一屏 60 条消息光头像就 0.8 秒，页面会明显发卡。
    小图（160×160）放在 static/ 里走直链：服务端零开销，浏览器自己缓存。
    生成/更新：python launcher/make_chat_avatars.py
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


def _asset(name: str) -> str | None:
    """存在才返回路径，避免图片缺失时把页面搞崩。"""
    try:
        return name if (config.BASE_DIR / name).is_file() else None
    except Exception:
        return None


def _static(name: str) -> str | None:
    """static/ 里有这张图就给直链（浏览器缓存，服务端不用每次重编码）。"""
    try:
        if (config.BASE_DIR / "static" / name).is_file():
            return f"/app/static/{name}"
    except Exception:
        pass
    return None


LOGO = _asset("logo.png")


USER_AVATAR = _static("avatar_user.png") or _asset("user.png") or "🧑"


AI_AVATAR = _static("avatar_ai.png") or _asset("xilian_avatar.png") or _asset("xilian.png") or "🌸"
