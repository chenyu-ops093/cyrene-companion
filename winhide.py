"""Windows：让子进程不要弹控制台窗口（黑框）。

背景
    pythonw 自己没有控制台；它去启动 curl.exe / taskkill.exe / ffmpeg.exe 这类
    **控制台程序**时，Windows 会给子进程新建一个控制台窗口 → 屏幕上一闪一个黑框。
    加 creationflags=CREATE_NO_WINDOW（0x08000000）就不会有窗口。

用法
    from winhide import quiet
    subprocess.run([...], **quiet())
"""

from __future__ import annotations

import os
import subprocess
import sys

CREATE_NO_WINDOW = 0x08000000


def quiet(**extra) -> dict:
    """返回一组"静默运行"的 subprocess 关键字参数。"""
    kwargs: dict = dict(extra)
    if os.name != "nt":
        return kwargs

    flags = int(kwargs.pop("creationflags", 0)) | CREATE_NO_WINDOW
    kwargs["creationflags"] = flags

    if "startupinfo" not in kwargs:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0  # SW_HIDE
        kwargs["startupinfo"] = si

    kwargs.setdefault("stdin", subprocess.DEVNULL)
    return kwargs


def hide_console() -> None:
    """把当前进程自己的控制台窗口藏起来（被 cmd 直接启动时用）。"""
    if os.name != "nt":
        return
    try:
        import ctypes

        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:
        pass


if __name__ == "__main__":
    print("quiet():", quiet())
    print("python:", sys.version.split()[0])
