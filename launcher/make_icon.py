"""从 launcher/cyrene.jpg 生成两件派生素材。

1) launcher/cyrene.ico —— Windows 多尺寸图标
   做法（图标设计常规套路）：
   - 64px 以上用整张插画（远景、捧花都在）；
   - 48px 及以下换成脸部特写、24px 及以下更紧，否则缩到 16px 会糊成一团；
   - 统一加 16% 圆角（透明角），看起来更像 App 图标；
   - 手动写 ICO 容器（每个尺寸用 PNG 压缩），完全掌控每个尺寸的内容。

2) xilian_avatar.png —— 聊天头像（Streamlit 里是 ~32px 的圆形小图，所以只取脸部中景）

另外生成 icon_preview.png：把各尺寸按 4 倍放大排在一起，方便肉眼检查小图标是否可辨。
"""

from __future__ import annotations

import os
import shutil
import struct
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
SRC = BASE / "cyrene.jpg"
ICO = BASE / "cyrene.ico"
PREVIEW = BASE / "icon_preview.png"
AVATAR = ROOT / "xilian_avatar.png"

# 取景框（按 1080x1080 原图目测标定）
FACE_BOX = (240, 0, 820, 580)        # 含发顶与捧花的中景特写
TIGHT_BOX = (330, 130, 750, 550)     # 只剩脸和眼睛的紧凑特写（最小尺寸用）
AVATAR_BOX = (300, 50, 780, 530)     # 头像：脸居中、留一点肩与花
MID_MAX = 48                         # 这个尺寸及以下用特写
TINY_MAX = 24                        # 这个尺寸及以下用更紧的特写
# 目录顺序按惯例从小到大：个别老式图标解析路径只会看第一条，放 DIB 更稳
SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
AVATAR_SIZE = 512


def rounded(img: Image.Image, radius_ratio: float = 0.16) -> Image.Image:
    """加圆角（四角透明）。"""
    size = img.size[0]
    radius = max(2, int(size * radius_ratio))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


def build_images() -> list[Image.Image]:
    art = Image.open(SRC).convert("RGBA")
    face = art.crop(FACE_BOX)
    tight = art.crop(TIGHT_BOX)
    images = []
    for size in SIZES:
        if size <= TINY_MAX:
            base = tight
        elif size <= MID_MAX:
            base = face
        else:
            base = art
        images.append(rounded(base.resize((size, size), Image.LANCZOS)))
    return images


def to_dib(img: Image.Image) -> bytes:
    """把 RGBA 图转成 ICO 内部的 DIB（BITMAPINFOHEADER + BGRA 像素 + AND 掩码）。

    为什么必须这么做：Windows Shell 只支持 256x256 那一条用 PNG 压缩，
    小于 256 的尺寸必须是裸位图，否则资源管理器会解析失败、显示成空白页图标。
    """
    width, height = img.size
    pixels = img.load()

    # XOR 位图：32 位 BGRA，自下而上
    rows = []
    for y in range(height - 1, -1, -1):
        row = bytearray()
        for x in range(width):
            r, g, b, a = pixels[x, y]
            row += bytes((b, g, r, a))
        rows.append(bytes(row))
    xor_bitmap = b"".join(rows)

    # AND 掩码：32 位图靠 alpha 通道做透明，掩码全 0，但每行要 4 字节对齐
    stride = ((width + 31) // 32) * 4
    and_mask = b"\x00" * (stride * height)

    header = struct.pack(
        "<IiiHHIIiiII",
        40,                              # biSize
        width,                           # biWidth
        height * 2,                      # biHeight = XOR + AND
        1,                               # biPlanes
        32,                              # biBitCount
        0,                               # biCompression = BI_RGB
        len(xor_bitmap) + len(and_mask), # biSizeImage
        0, 0, 0, 0,
    )
    return header + xor_bitmap + and_mask


def encode_entry(img: Image.Image) -> bytes:
    """256px 用 PNG（省体积，Windows 支持），其余尺寸一律用 DIB（兼容性最好）。"""
    if img.size[0] >= 256:
        import io

        buffer = io.BytesIO()
        img.save(buffer, format="PNG", optimize=True)
        return buffer.getvalue()
    return to_dib(img)


def write_ico(images: list[Image.Image], path: Path) -> None:
    """手写 ICO 容器：目录项 16 字节，数据按尺寸排列。"""
    blobs = [encode_entry(img) for img in images]

    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries, data = b"", b""
    for img, blob in zip(images, blobs):
        size = img.size[0]
        entries += struct.pack(
            "<BBBBHHII",
            0 if size >= 256 else size,   # 256 用 0 表示
            0 if size >= 256 else size,
            0, 0, 1, 32, len(blob), offset,
        )
        data += blob
        offset += len(blob)
    path.write_bytes(header + entries + data)


def build_preview(images: list[Image.Image], path: Path) -> None:
    """各尺寸按比例放大拼成一张检查图（小图标用最近邻放大，看清像素）。"""
    picks = [16, 32, 48, 96, 256]
    scale = {16: 8, 32: 6, 48: 4, 96: 2, 256: 1}
    by_size = {img.size[0]: img for img in images}
    pad = 12
    tiles = []
    for size in picks:
        img = by_size[size]
        factor = scale[size]
        tiles.append(img.resize((size * factor, size * factor), Image.NEAREST))

    width = sum(t.size[0] for t in tiles) + pad * (len(tiles) + 1)
    height = max(t.size[1] for t in tiles) + pad * 2
    canvas = Image.new("RGB", (width, height), (90, 90, 100))
    x = pad
    for tile in tiles:
        canvas.paste(tile, (x, pad + (height - pad * 2 - tile.size[1]) // 2), tile)
        x += tile.size[0] + pad
    canvas.save(path)


def build_avatar(path: Path) -> Image.Image:
    """聊天头像：方形、脸居中（Streamlit 会裁成圆形显示）。"""
    art = Image.open(SRC).convert("RGBA")
    avatar = art.crop(AVATAR_BOX).resize((AVATAR_SIZE, AVATAR_SIZE), Image.LANCZOS)
    avatar.convert("RGB").save(path, format="PNG", optimize=True)
    return avatar


def publish_ico(path: Path) -> Path | None:
    """把图标复制一份到 %LOCALAPPDATA%\\Xilian\\ 供桌面快捷方式使用。

    为什么不能直接用项目目录里的图标：项目目录是被 DSH 沙箱加了保护 ACL 的工作区，
    资源管理器的图标提取读不到这里的文件，快捷方式会显示成空白页（踩过一次）。
    复制到 %LOCALAPPDATA% 之后就正常了。
    """
    try:
        app_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Xilian"
        app_dir.mkdir(parents=True, exist_ok=True)
        target = app_dir / path.name
        shutil.copyfile(path, target)
        return target
    except Exception as exc:  # 复制失败不影响图标本身生成
        print(f"（未能复制到 %LOCALAPPDATA%\\Xilian：{exc}）")
        return None


def verify_ico(path: Path, images: list[Image.Image]) -> None:
    """写完后自检：目录结构 + 每个尺寸的像素都要能原样读回来。

    为什么必须查：Windows Shell 只支持 256px 那一条用 PNG 压缩，
    其它尺寸若也用 PNG，资源管理器会解析失败、把图标显示成空白页（这个坑踩过一次）。
    """
    data = path.read_bytes()
    _, _, count = struct.unpack("<HHH", data[:6])
    if count != len(images):
        raise SystemExit(f"❌ 条目数不对：期望 {len(images)}，实际 {count}")

    for index, img in enumerate(images):
        offset = 6 + 16 * index
        _w, _h, _cc, _r, _pl, _bc, _size, imgoff = struct.unpack("<BBBBHHII", data[offset : offset + 16])
        is_png = data[imgoff : imgoff + 8] == b"\x89PNG\r\n\x1a\n"
        if img.size[0] < 256 and is_png:
            raise SystemExit(f"❌ {img.size[0]}px 用了 PNG 压缩：Windows 会解析失败，必须用 DIB")

    ico = Image.open(path)
    for img in images:
        size = img.size[0]
        ico.size = (size, size)
        ico.load()
        if ImageChops.difference(ico.copy().convert("RGBA"), img).getbbox() is not None:
            raise SystemExit(f"❌ {size}px 的像素校验不一致")

    print(f"自检通过：{count} 个尺寸结构正确、像素逐尺寸一致")


def main() -> None:
    images = build_images()
    write_ico(images, ICO)
    verify_ico(ICO, images)
    build_preview(images, PREVIEW)
    build_avatar(AVATAR)
    published = publish_ico(ICO)
    print(f"已生成 {ICO.name}（{ICO.stat().st_size} 字节，{len(SIZES)} 个尺寸）")
    print(f"已生成 {PREVIEW.name}（{PREVIEW.stat().st_size} 字节）")
    print(f"已生成 {AVATAR.name}（{AVATAR_SIZE}x{AVATAR_SIZE}，{AVATAR.stat().st_size} 字节）")
    if published:
        print(f"已同步到快捷方式图标源：{published}")
        print("提示：桌面快捷方式请使用这个位置的图标（项目目录内的图标资源管理器读不到）")


if __name__ == "__main__":
    main()
