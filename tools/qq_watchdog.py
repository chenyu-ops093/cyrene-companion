"""QQ 掉线看门狗：OneBot 3000 挂了就尝试拉 NapCat 回来。

为什么要有它
    伙伴说 QQ 很容易掉，而且每次都要自己扫码。
    现在：webui.json 里已写 autoLoginAccount=<账号>（有凭据可免扫码），
    再加一个看门狗定时检查，掉了就自动拉起来。

行为
    · 每 60 秒看一次 127.0.0.1:3000
    · 连续 2 次（约 2 分钟）都不通 → 尝试启动 NapCat（launcher-user.bat）
    · 10 分钟内只尝试一次，避免疯狂刷启动
    · 全程写 logs/qq_watchdog.log

用法
    python qq_watchdog.py          # 前台跑（调试用）
    pythonw qq_watchdog.py         # 后台跑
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
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parents[1]
LOG = BASE / "logs" / "qq_watchdog.log"
from _qq_common import require_qq_home
NAPcat_DIR = require_qq_home(BASE)
LAUNCHER = NAPcat_DIR / "launcher-user.bat"
COOLDOWN = 600  # 秒
CHECK_EVERY = 60

_last_try = 0.0


def log(msg: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n"
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass
    print(line.strip(), flush=True)


def napcat_alive() -> bool:
    """NapCat 进程还在不在。"""
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq NapCatWinBootMain.exe"],
            capture_output=True, text=True, timeout=10,
        ).stdout
        return "NapCatWinBootMain" in (out or "")
    except Exception:
        return False


def webui_alive() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 6099), timeout=2):
            return True
    except Exception:
        return False


def onebot_up() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 3000), timeout=2):
            return True
    except Exception:
        return False


def try_start() -> bool:
    global _last_try
    now = time.time()
    if now - _last_try < COOLDOWN:
        log("冷却中，先不重复启动")
        return False
    _last_try = now

    if not LAUNCHER.is_file():
        log(f"找不到 {LAUNCHER}")
        return False

    # 先把可能卡住的 QQ / NapCat 清掉（只杀进程名，不动用户数据）
    for name in ("NapCatWinBootMain", "QQ"):
        try:
            subprocess.run(["taskkill", "/F", "/IM", f"{name}.exe"], capture_output=True, timeout=15)
        except Exception as exc:
            log(f"清理 {name} 失败：{exc}")

    try:
        subprocess.Popen(
            ["cmd", "/c", str(LAUNCHER)],
            cwd=str(NAPcat_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            close_fds=True,
        )
        log("已尝试启动 NapCat（如果没自动登录，需要手动扫一次码）")
        return True
    except Exception as exc:
        log(f"启动 NapCat 失败：{exc}")
        return False


def main() -> int:
    log("QQ 看门狗启动（每 60 秒检查 3000）")
    misses = 0
    while True:
        if onebot_up():
            if misses:
                log("OneBot 已恢复")
            misses = 0
        else:
            misses += 1
            alive = napcat_alive()
            if not alive and (misses == 2 or misses % 10 == 0):
                log("NapCat 进程不在，尝试拉起")
                try_start()
            elif alive and misses == 2:
                if webui_alive():
                    log("NapCat 在、WebUI 也通，但 QQ 没登录 → 需要扫码（不杀进程）")
                else:
                    log("NapCat 进程在但 WebUI 不通 → 尝试重启")
                    try_start()
            elif alive and misses % 30 == 0:
                if webui_alive():
                    log(f"仍未登录（已 {misses} 次）→ 需要你扫一次码："
                        "http://127.0.0.1:6099/webui?token=0c37545afa47")
                else:
                    log("WebUI 仍不通，再试一次重启")
                    try_start()
        time.sleep(CHECK_EVERY)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("停止")
