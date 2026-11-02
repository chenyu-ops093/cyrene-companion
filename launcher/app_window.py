"""把昔涟开成一个"独立应用窗口"（不是浏览器里的一页）。

原理
- 用系统自带的 Edge（Chromium）以 `--app=` 模式启动：没有地址栏、没有标签页、没有书签栏，
  任务栏上是一个独立图标，Alt+Tab 里也是一个独立窗口。
- 每个应用给一个**独立的用户数据目录**，这样它和日常浏览器完全隔离（也不会顶掉你的浏览器标签）。
- 窗口图标取网页的 favicon（app.py 里 page_icon="logo.png"），所以任务栏看到的就是她的头像。

不依赖任何第三方库；即便 pywebview 之类的装不上也能用。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import config

# Edge / Chrome 的常见安装位置（先 Edge，Windows 一定有）
_BROWSERS = [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
]

# 应用窗口的独立数据目录 + 进程号记录（放在项目里，便于清理）
PROFILE_DIR = config.BASE_DIR / "app_window_profile"
PID_FILE = config.BASE_DIR / "app_window.pid"


def find_browser() -> Path | None:
    for path in _BROWSERS:
        if path.is_file():
            return path
    return None


def open_window(url: str = "http://127.0.0.1:8501", width: int = 1200, height: int = 860) -> dict:
    """打开（或聚焦）应用窗口。返回 {"ok", "pid", "error"}。"""
    browser = find_browser()
    if browser is None:
        return {"ok": False, "error": "没找到 Edge/Chrome，无法打开应用窗口"}

    try:
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "error": f"创建窗口数据目录失败：{exc}"}

    args = [
        str(browser),
        f"--app={url}",
        f"--user-data-dir={PROFILE_DIR}",
        f"--window-size={int(width)},{int(height)}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate,msEdgeSidebarV2",
        "--disable-sync",
        "--no-service-autorun",
    ]
    try:
        # 用 DETACHED_PROCESS，让窗口独立于启动器（启动器退出窗口也还在）
        creationflags = 0
        if sys.platform == "win32":
            creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        proc = subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            creationflags=creationflags,
            close_fds=True,
        )
    except Exception as exc:
        return {"ok": False, "error": f"启动窗口失败：{exc}"}

    try:
        PID_FILE.write_text(str(proc.pid), encoding="utf-8")
    except OSError:
        pass
    return {"ok": True, "pid": proc.pid, "browser": str(browser)}


def is_running() -> bool:
    """上次开的窗口还活着吗（只做个粗略判断：进程还在就认为在）。"""
    try:
        pid = int(PID_FILE.read_text(encoding="utf-8").strip() or 0)
    except Exception:
        return False
    if pid <= 0:
        return False
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            capture_output=True,
            text=True,
            timeout=8,
        )
        return str(pid) in (out.stdout or "")
    except Exception:
        return False


def _edge_running_with_profile() -> bool:
    """兜底判断：有没有 msedge 进程在用我们的数据目录。"""
    try:
        out = subprocess.run(
            ["wmic", "process", "where", "name='msedge.exe'", "get", "CommandLine"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return str(PROFILE_DIR).lower() in (out.stdout or "").lower()
    except Exception:
        return False


def open_or_focus(url: str = "http://127.0.0.1:8501") -> dict:
    """已经有窗口就再开一个（Chromium 会复用同一个 profile，表现为聚焦/新窗口）。"""
    return open_window(url)


if __name__ == "__main__":
    print(open_window())
