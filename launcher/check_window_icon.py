"""诊断：读出 Edge 应用窗口真实使用的图标，存成 PNG 检查。

用法：python launcher/check_window_icon.py
输出：logs/window_icon_big.png / window_icon_small.png
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
from pathlib import Path

from PIL import Image

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

# 64 位下句柄是 8 字节，必须显式声明，否则 OverflowError
user32.SendMessageW.restype = ctypes.c_void_p
user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
user32.GetClassLongPtrW.restype = ctypes.c_void_p
user32.GetClassLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
user32.GetIconInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.GetDC.restype = ctypes.c_void_p
user32.GetDC.argtypes = [ctypes.c_void_p]
user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.DrawIconEx.argtypes = [
    ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
    ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint,
]
gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
gdi32.CreateCompatibleBitmap.restype = ctypes.c_void_p
gdi32.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.restype = ctypes.c_void_p
gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
gdi32.GetObjectW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
gdi32.GetDIBits.argtypes = [
    ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint,
    ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint,
]
gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
gdi32.PatBlt.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
WM_GETICON = 0x007F
ICON_BIG = 1
ICON_SMALL = 0
ICON_SMALL2 = 2

OUT = Path(__file__).resolve().parent.parent / "logs"


GCLP_HICON = -14
GCLP_HICONSM = -34


def get_icon(hwnd, kind):
    """先问窗口自己的图标；没有再退到窗口类的图标（常量必须用 GCLP_*，不能直接用 kind）。"""
    icon = user32.SendMessageW(hwnd, WM_GETICON, kind, 0)
    if icon:
        return icon
    return user32.GetClassLongPtrW(hwnd, GCLP_HICON if kind == ICON_BIG else GCLP_HICONSM)


def hicon_to_image(hicon: int) -> Image.Image | None:
    if not hicon:
        return None

    class ICONINFO(ctypes.Structure):
        _fields_ = [
            ("fIcon", wt.BOOL),
            ("xHotspot", wt.DWORD),
            ("yHotspot", wt.DWORD),
            ("hbmMask", wt.HBITMAP),
            ("hbmColor", wt.HBITMAP),
        ]

    info = ICONINFO()
    if not user32.GetIconInfo(hicon, ctypes.byref(info)):
        return None

    class _BITMAP(ctypes.Structure):
        _fields_ = [
            ("bmType", wt.LONG),
            ("bmWidth", wt.LONG),
            ("bmHeight", wt.LONG),
            ("bmWidthBytes", wt.LONG),
            ("bmPlanes", wt.WORD),
            ("bmBitsPixel", wt.WORD),
            ("bmBits", ctypes.c_void_p),
        ]

    # 取颜色位图尺寸
    bmp = _BITMAP()
    gdi32.GetObjectW(info.hbmColor, ctypes.sizeof(bmp), ctypes.byref(bmp))
    w, h = bmp.bmWidth, bmp.bmHeight
    if w <= 0 or h <= 0:
        return None

    # 用 DrawIconEx 画到一个 32bit DIB 上
    hdc = user32.GetDC(0)
    memdc = gdi32.CreateCompatibleDC(hdc)
    hbmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(memdc, hbmp)
    gdi32.PatBlt(memdc, 0, 0, w, h, 0x00FF0062)  # WHITENESS
    user32.DrawIconEx(memdc, 0, 0, hicon, w, h, 0, None, 0x0003)

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wt.DWORD),
            ("biWidth", wt.LONG),
            ("biHeight", wt.LONG),
            ("biPlanes", wt.WORD),
            ("biBitCount", wt.WORD),
            ("biCompression", wt.DWORD),
            ("biSizeImage", wt.DWORD),
            ("biXPelsPerMeter", wt.LONG),
            ("biYPelsPerMeter", wt.LONG),
            ("biClrUsed", wt.DWORD),
            ("biClrImportant", wt.DWORD),
        ]

    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth = w
    bi.biHeight = -h
    bi.biPlanes = 1
    bi.biBitCount = 32
    bi.biCompression = 0
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(memdc, hbmp, 0, h, buf, ctypes.byref(bi), 0)

    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1)
    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(memdc)
    user32.ReleaseDC(0, hdc)
    return img


def main() -> int:
    OUT.mkdir(exist_ok=True)
    targets = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def enum_proc(hwnd, _):
        length = user32.GetWindowTextLengthW(hwnd)
        if length:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value
            if "昔涟" in title or "CYRENE" in title.upper():
                targets.append((hwnd, title))
        return True

    user32.EnumWindows(enum_proc, 0)
    print(f"   找到窗口 {len(targets)} 个")
    for hwnd, title in targets:
        print(f"   窗口: {title!r} hwnd={hwnd}")
        for kind, name in ((ICON_BIG, "big"), (ICON_SMALL, "small"), (ICON_SMALL2, "small2")):
            img = hicon_to_image(get_icon(hwnd, kind))
            if img is not None:
                path = OUT / f"window_icon_{name}.png"
                img.save(path)
                print(f"      {name}: {img.size[0]}x{img.size[1]} → {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
