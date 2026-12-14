"""QQ 链路的健康检查 / 拉起（3000 OneBot · 8790 桥 · 8501 她）。

为什么需要它
    "QQ 掉了"其实分三种，症状一样，处理完全不同：
        ① 账号掉线（最常见）：QQ 进程还活着、NapCat 的 WebUI(6099) 也在，
           但 OneBot(3000) 不再监听 —— 需要重新扫码
        ② NapCat 注入丢了：NapCat 进程没了，QQ 还在跑 —— 需要重新跑 launcher
        ③ 桥挂了：3000 正常，8790 没了 —— 重启 qq_bridge.py 就行

用法
    python tools/qq_up.py            # 体检 + 该拉的就拉
    python tools/qq_up.py --check    # 只看，不动
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

# QQ（NapCat）目录三级回退：XILIAN_QQ_HOME → 仓库内 qq_env/ → 找不到则提示退出
from _qq_common import require_qq_home

NAPCAT_DIR = require_qq_home(ROOT)
NAPCAT_BAT = NAPCAT_DIR / "launcher-user.bat"
QR = NAPCAT_DIR / "cache" / "qrcode.png"


def _port(port: int) -> bool:
    import socket

    s = socket.socket()
    s.settimeout(0.6)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def _login() -> dict | None:
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:3000/get_login_info",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=4) as r:
            return json.loads(r.read().decode("utf-8", "ignore")).get("data") or {}
    except Exception:
        return None


def _procs(name: str) -> int:
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH"],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout
        return sum(1 for line in out.splitlines() if name.lower() in line.lower())
    except Exception:
        return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    onebot = _port(3000)
    bridge = _port(8790)
    webui = _port(6099)
    qq = _procs("QQ.exe")
    napcat = _procs("NapCatWinBootMain.exe")

    print(f"   3000 OneBot : {'✅' if onebot else '❌'}")
    print(f"   8790 桥     : {'✅' if bridge else '❌'}")
    print(f"   6099 WebUI  : {'✅' if webui else '❌'}")
    print(f"   QQ 进程     : {qq}")
    print(f"   NapCat      : {napcat}")

    if onebot:
        info = _login() or {}
        print(f"   登录账号    : {info.get('user_id')} · {info.get('nickname')}")
        print("   → 链路正常")
        return 0

    # 3000 不通：判断是哪一种
    if webui and qq and napcat:
        print("\n   ⚠️  账号掉线（QQ 和 NapCat 都活着，但 OneBot 没监听）")
        print("      → 需要重新扫码")
        if QR.is_file():
            t = time.strftime("%H:%M:%S", time.localtime(QR.stat().st_mtime))
            print(f"      二维码：{QR}（{t} 生成）")
            if not args.check:
                subprocess.Popen(["cmd", "/c", "start", "", str(QR)], shell=False)
                print("      已打开二维码")
        return 2

    if not napcat:
        print("\n   ⚠️  NapCat 没在跑（注入丢了）")
        if args.check:
            print("      → 需要跑 launcher-user.bat")
            return 3
        if NAPCAT_BAT.is_file():
            print("      → 正在拉起 NapCat（会出二维码，需要扫码）")
            subprocess.Popen(
                ["cmd", "/c", str(NAPCAT_BAT)], cwd=str(NAPCAT_DIR), shell=False
            )
            for _ in range(20):
                time.sleep(3)
                if _port(3000):
                    print("      ✅ 起来了")
                    return 0
            print("      ⏳ 还没起来 —— 看新窗口里的二维码")
        return 3

    print("\n   ⚠️  未知状态：3000 不通，但进程都在 —— 建议重跑 launcher-user.bat")
    return 4


if __name__ == "__main__":
    raise SystemExit(main())
