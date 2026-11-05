"""检查 B 站登录（SESSDATA）有没有生效：能拿到昵称就说明登录成功。

用法
    python bili_login_check.py          # 检查当前 .env / 环境变量里的 cookie
    python bili_login_check.py <SESSDATA>   # 临时测一个值（不会写入文件）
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

import sys
from pathlib import Path

import requests

BASE = Path(__file__).resolve().parents[1]
H = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Referer": "https://www.bilibili.com/",
}


def load_cookie() -> str:
    import os

    raw = (os.getenv("BILI_SESSDATA") or os.getenv("BILI_COOKIE") or "").strip()
    if raw:
        return raw
    env = BASE / ".env"
    if env.is_file():
        for line in env.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s.startswith(("BILI_SESSDATA", "BILI_COOKIE")) and "=" in s:
                return s.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def main() -> int:
    sess = sys.argv[1].strip() if len(sys.argv) > 1 else load_cookie()
    if not sess:
        print("   还没配置 SESSDATA（.env 里没有 BILI_SESSDATA）")
        print("   当前状态：未登录 → 长视频只能拿到前 3.5 分钟")
        return 1

    cookie = sess if "=" in sess else f"SESSDATA={sess}"
    try:
        r = requests.get(
            "https://api.bilibili.com/x/web-interface/nav",
            headers={**H, "Cookie": cookie},
            timeout=15,
        ).json()
    except Exception as exc:
        print(f"   请求失败：{type(exc).__name__} {exc}")
        return 1

    code = r.get("code")
    data = r.get("data") or {}
    if code == 0 and data.get("isLogin"):
        print("   ✅ 登录成功")
        print(f"      昵称：{data.get('uname')}")
        print(f"      UID：{data.get('mid')}")
        print(f"      等级：{data.get('level_info', {}).get('current_level')}")
        print(f"      会员：{'是' if data.get('vipStatus') else '否'}")
        return 0

    print(f"   ❌ 未登录或 cookie 失效（code={code}，{r.get('message')}）")
    print("      去 bilibili.com 重新复制 SESSDATA")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
