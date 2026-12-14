"""看 QQ 这条线现在通不通：NapCat / OneBot / 桥接 / 登录状态。

用法
    python qq_status.py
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

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

import requests

# QQ（NapCat）目录三级回退：XILIAN_QQ_HOME → 仓库内 qq_env/ → 找不到则提示退出
from _qq_common import require_qq_home as _require_qq_home

QQ_HOME = _require_qq_home(_ROOT)
WEBUI_CFG = QQ_HOME / "config" / "webui.json"


def port_up(port: int) -> str:
    import socket

    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.5):
            return "✅"
    except Exception:
        return "❌"


def token() -> str:
    try:
        return json.loads(WEBUI_CFG.read_text(encoding="utf-8")).get("token", "")
    except Exception:
        return ""


def main() -> int:
    print("   端口")
    for name, p in (("NapCat WebUI", 6099), ("OneBot HTTP", 3000), ("QQ 桥接", 8790), ("她的桌面", 8501)):
        print(f"      {name:14} {p:5} {port_up(p)}")

    print("\n   OneBot 状态")
    ok = False
    for act in ("get_login_info", "get_status"):
        try:
            r = requests.post(f"http://127.0.0.1:3000/{act}", json={}, timeout=4)
            data = r.json() if r.text.startswith("{") else {}
            if act == "get_login_info":
                d = data.get("data") or {}
                if d.get("user_id"):
                    print(f"      已登录：{d.get('nickname')}（{d.get('user_id')}）{ok}")
                    ok = True
            else:
                print(f"      get_status → {data.get('status', data.get('message', '?'))}")
        except Exception as exc:
            print(f"      {act}: 连不上（{type(exc).__name__}）")

    if not ok:
        t = token()
        print("\n   没登上。打开下面这个地址，扫码/密码登录 QQ：")
        print(f"      http://127.0.0.1:6099/webui?token={t}")
        print("      登录成功后 OneBot 3000 会起来，桥接会自动开始工作。")

    print("\n   桥接日志（最近 4 行）")
    log = Path(__file__).resolve().parents[1] / "logs" / "qq_bridge.log"
    if log.is_file():
        for line in log.read_text(encoding="utf-8", errors="ignore").splitlines()[-4:]:
            print("      " + line[:110])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
