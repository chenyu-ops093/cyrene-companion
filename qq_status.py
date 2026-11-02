"""看 QQ 这条线现在通不通：NapCat / OneBot / 桥接 / 登录状态。

用法
    python qq_status.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

import requests

WEBUI_CFG = Path(r"D:\XilianQQ\NapCat\config\webui.json")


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
    log = Path(__file__).resolve().parent / "logs" / "qq_bridge.log"
    if log.is_file():
        for line in log.read_text(encoding="utf-8", errors="ignore").splitlines()[-4:]:
            print("      " + line[:110])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
