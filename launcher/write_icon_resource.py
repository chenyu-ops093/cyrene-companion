"""把一个 .ico 写进一个二进制文件（DLL/EXE）的资源里，作为快捷方式的图标源。

为什么要这么做：这台机器上「快捷方式图标指向 .ico 文件」不可靠（多次实测时好时坏），
但「图标来自 exe/dll 的内嵌资源」是稳定的——桌面上能正常显示图标的快捷方式都是后者。

做法：拷一个小的 PE 文件当载体，用 Win32 资源 API 写入 RT_ICON / RT_GROUP_ICON。

用法：
    python launcher/write_icon_resource.py <源.ico> <输出.dll> [载体.exe或dll]
"""

from __future__ import annotations

import ctypes
import shutil
import struct
import sys
from ctypes import wintypes
from pathlib import Path

RT_ICON = 3
RT_GROUP_ICON = 14
LOAD_LIBRARY_AS_DATAFILE = 0x2

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.BeginUpdateResourceW.restype = wintypes.HANDLE
kernel32.BeginUpdateResourceW.argtypes = [wintypes.LPCWSTR, wintypes.BOOL]
kernel32.UpdateResourceW.restype = wintypes.BOOL
kernel32.UpdateResourceW.argtypes = [
    wintypes.HANDLE,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.WORD,
    ctypes.c_void_p,
    wintypes.DWORD,
]
kernel32.EndUpdateResourceW.restype = wintypes.BOOL
kernel32.EndUpdateResourceW.argtypes = [wintypes.HANDLE, wintypes.BOOL]


def _res_id(value: int):
    """MAKEINTRESOURCE：把整数 ID 当成指针传。"""
    return ctypes.cast(ctypes.c_void_p(value), wintypes.LPCWSTR)


def parse_ico(path: Path) -> list[dict]:
    data = path.read_bytes()
    if data[:4] != b"\x00\x00\x01\x00":
        raise SystemExit("不是标准 ICO 文件")
    _, _, count = struct.unpack_from("<HHH", data, 0)
    images = []
    for index in range(count):
        off = 6 + 16 * index
        width, height, colors, _res, planes, bitcount, size, offset = struct.unpack_from("<BBBBHHII", data, off)
        images.append(
            {
                "width": width or 256,
                "height": height or 256,
                "colors": colors,
                "planes": planes,
                "bitcount": bitcount,
                "blob": data[offset : offset + size],
            }
        )
    return images


def build_group(images: list[dict]) -> bytes:
    """GRPICONDIR + GRPICONDIRENTRY[]（RT_GROUP_ICON 的数据，不含 ICO 头）。"""
    out = struct.pack("<HHH", 0, 1, len(images))
    for index, img in enumerate(images, start=1):
        out += struct.pack(
            "<BBBBHHIH",
            0 if img["width"] >= 256 else img["width"],
            0 if img["height"] >= 256 else img["height"],
            img["colors"],
            0,
            img["planes"],
            img["bitcount"],
            len(img["blob"]),
            index,
        )
    return out


def write_resources(target: Path, images: list[dict]) -> None:
    handle = kernel32.BeginUpdateResourceW(str(target), False)
    if not handle:
        raise SystemExit(f"BeginUpdateResource 失败：{ctypes.get_last_error()}")

    ok = True
    for index, img in enumerate(images, start=1):
        buffer = ctypes.create_string_buffer(img["blob"], len(img["blob"]))
        if not kernel32.UpdateResourceW(handle, _res_id(RT_ICON), _res_id(index), 0, buffer, len(img["blob"])):
            ok = False
            print(f"  写入 RT_ICON {index} 失败：{ctypes.get_last_error()}")

    group = build_group(images)
    buffer = ctypes.create_string_buffer(group, len(group))
    if not kernel32.UpdateResourceW(handle, _res_id(RT_GROUP_ICON), _res_id(1), 0, buffer, len(group)):
        ok = False
        print(f"  写入 RT_GROUP_ICON 失败：{ctypes.get_last_error()}")

    if not kernel32.EndUpdateResourceW(handle, not ok):
        raise SystemExit(f"EndUpdateResource 失败：{ctypes.get_last_error()}")


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2

    ico = Path(sys.argv[1])
    output = Path(sys.argv[2])
    carrier = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(r"C:\Windows\System32\winver.exe")

    if not ico.is_file():
        raise SystemExit(f"找不到 {ico}")
    if not carrier.is_file():
        raise SystemExit(f"找不到载体文件 {carrier}")

    shutil.copyfile(carrier, output)
    images = parse_ico(ico)
    print(f"载体：{carrier.name} -> {output.name}（{output.stat().st_size} 字节）")
    print(f"图标：{len(images)} 个尺寸 -> " + " ".join(f"{i['width']}px" for i in images))
    write_resources(output, images)
    print(f"完成：{output}（{output.stat().st_size} 字节）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
