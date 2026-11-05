"""界面资源：把图片变成能用的地址。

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


def _asset(name: str) -> str | None:
    """存在才返回路径，避免图片缺失时把页面搞崩。"""
    try:
        return name if (config.BASE_DIR / name).is_file() else None
    except Exception:
        return None


LOGO = _asset("logo.png")


USER_AVATAR = _asset("user.png") or "🧑"


AI_AVATAR = _asset("xilian_avatar.png") or _asset("xilian.png") or "🌸"


