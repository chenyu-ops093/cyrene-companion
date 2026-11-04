"""把「昔涟」窗口的图标换成她的头像（Edge --app 窗口默认是 Edge 的图标）。

原理
    Edge 用 `--app=` 开的窗口，任务栏/Alt-Tab 用的是 Edge 的图标。
    这里用 Win32 直接给那个窗口塞 HICON：
        SendMessageW(hwnd, WM_SETICON, ICON_BIG/ICON_SMALL, hicon)
        SetClassLongPtrW(hwnd, GCLP_HICON / GCLP_HICONSM, hicon)
    并起一个轻量看护线程，隔几秒补一次（Edge 重绘时可能覆盖）。

用法
    python launcher/window_icon.py            # 立刻设一次
    python launcher/window_icon.py --watch    # 常驻补设（启动器里用这个）
"""

from __future__ import annotations

import ctypes
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
ICO = Path(__file__).resolve().parent / "cyrene.ico"

WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040
GCLP_HICON = -14
GCLP_HICONSM = -34

user32 = ctypes.WinDLL("user32", use_last_error=True)

user32.EnumWindows.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
user32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
kernel32.OpenProcess.restype = ctypes.c_void_p
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
kernel32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_ulong)]
psapi = ctypes.WinDLL("psapi", use_last_error=True)
psapi.GetModuleBaseNameW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint]

# 只改这两个窗口的图标（别碰别的程序）
TITLES = ("与昔涟的频道", "昔涟 · ")
BROWSERS = ("msedge.exe", "chrome.exe", "msedgewebview2.exe")


def _proc_name(hwnd: int) -> str:
    """取窗口所属进程名（用 QueryFullProcessImageName，稳）。"""
    pid = ctypes.c_ulong(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)
    if not h:
        return ""
    try:
        size = ctypes.c_ulong(260)
        buf = ctypes.create_unicode_buffer(260)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return str(buf.value).replace("\\", "/").split("/")[-1].lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def _windows() -> list[tuple[int, str]]:
    """枚举可见窗口，先按标题粗筛，再按进程名精筛（回调里别做重活）。"""
    raw: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(hwnd, _lparam):
        try:
            if user32.IsWindowVisible(hwnd):
                n = user32.GetWindowTextLengthW(hwnd)
                if n > 0:
                    buf = ctypes.create_unicode_buffer(n + 1)
                    user32.GetWindowTextW(hwnd, buf, n + 1)
                    title = buf.value or ""
                    if any(t in title for t in TITLES):
                        raw.append((int(hwnd), title))
        except Exception:
            pass
        return True

    user32.EnumWindows(cb, 0)
    out: list[tuple[int, str]] = []
    for hwnd, title in raw:
        try:
            if _proc_name(hwnd) in BROWSERS:
                out.append((hwnd, title))
        except Exception:
            continue
    return out


def apply_once(verbose: bool = True) -> int:
    if not ICO.is_file():
        if verbose:
            print(f"   找不到图标文件：{ICO}")
        return 0
    wins = _windows()
    if not wins:
        if verbose:
            print("   没找到「昔涟」窗口（可能还没打开）")
        return 0

    big = user32.LoadImageW(None, str(ICO), IMAGE_ICON, 256, 256, LR_LOADFROMFILE)
    small = user32.LoadImageW(None, str(ICO), IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
    if not big:
        if verbose:
            print("   图标加载失败（.ico 可能损坏）")
        return 0

    done = 0
    for hwnd, title in wins:
        try:
            if big:
                user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, big)
                user32.SetClassLongPtrW(hwnd, GCLP_HICON, big)
            if small:
                user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, small)
                user32.SetClassLongPtrW(hwnd, GCLP_HICONSM, small)
            done += 1
            if verbose:
                print(f"   已设图标：{title[:30]}")
        except Exception as exc:
            if verbose:
                print(f"   设置失败（{title[:20]}）：{exc}")
    return done


def watch(interval: float = 3.0, rounds: int = 400) -> None:
    """轻量看护：先密集补几次，之后慢慢补（Edge 有时会重绘覆盖）。"""
    for i in range(rounds):
        try:
            apply_once(verbose=(i == 0))
        except Exception:
            pass
        time.sleep(interval if i > 6 else 0.8)


if __name__ == "__main__":
    if "--watch" in sys.argv:
        watch()
    else:
        n = apply_once()
        sys.exit(0 if n else 1)
