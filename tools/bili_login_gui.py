"""用「临时 Edge 窗口 + 调试协议」拿 B 站 SESSDATA（不用关浏览器、不用 F12）。

流程
    1. 起一个独立的 Edge 窗口（临时配置目录，不碰你原来的）
    2. 你在这个窗口里扫码登录 bilibili.com
    3. 脚本通过 CDP 读 cookie，把 SESSDATA 写进 .env，然后关掉这个窗口

用法
    python bili_login_gui.py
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
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests
import websocket

BASE = Path(__file__).resolve().parents[1]
ENV_FILE = BASE / ".env"
PORT = 9223
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def launch(profile: Path) -> subprocess.Popen:
    args = [
        EDGE,
        f"--remote-debugging-port={PORT}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--remote-allow-origins=*",
        "--no-default-browser-check",
        "--disable-features=msEdgeFirstRunExperience",
        "https://www.bilibili.com",
    ]
    return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def cdp_cookies() -> dict[str, str]:
    """连上调试口，取所有 cookie。"""
    info = requests.get(f"http://127.0.0.1:{PORT}/json/version", timeout=5).json()
    ws_url = info["webSocketDebuggerUrl"]
    ws = websocket.create_connection(ws_url, timeout=20, suppress_origin=True)
    try:
        ws.send(json.dumps({"id": 1, "method": "Network.getAllCookies"}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == 1:
                cookies = (msg.get("result") or {}).get("cookies") or []
                out: dict[str, str] = {}
                for c in cookies:
                    if "bilibili" in (c.get("domain") or ""):
                        out[c.get("name")] = c.get("value")
                return out
    finally:
        ws.close()


def main() -> int:
    if not Path(EDGE).is_file():
        print(f"   找不到 Edge：{EDGE}")
        return 1

    profile = Path(tempfile.mkdtemp(prefix="bili_login_"))
    print("   正在打开登录窗口（这是临时的，退出后会自动删）…")
    proc = launch(profile)

    print("   👉 请在弹出的窗口里扫码登录 bilibili.com（用手机 B站 App 扫）")
    print("   登录好后，脚本会自动读取 cookie —— 你不用做别的，等它就行。")

    sess = ""
    deadline = time.time() + 300
    while time.time() < deadline:
        time.sleep(3)
        try:
            cookies = cdp_cookies()
        except Exception:
            continue
        sess = cookies.get("SESSDATA") or ""
        if sess:
            print("   ✅ 拿到 SESSDATA 了")
            break
        print("   …还没检测到登录，继续等（最多 5 分钟）")

    try:
        proc.terminate()
    except Exception:
        pass

    if not sess:
        print("   ❌ 超时，没拿到登录态")
        return 1

    text = ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.is_file() else ""
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith("BILI_SESSDATA=")]
    lines.append(f"BILI_SESSDATA={sess}")
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"   已写入 {ENV_FILE.name}")
    print("   接下来跑：python bili_login_check.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
