"""生成全套图标与背景（从两张原图派生）。

用法：
    python assets_build.py

输入（放在 assets_src/ 或直接给路径）：
    assets_src/face.jpg      —— 她的脸部特写（做头像/图标）
    assets_src/keyart.jpg    —— 笼子那幅（做背景）

输出（覆盖现有文件，名字不变，其它代码不用改）：
    xilian_avatar.png        聊天头像（512）
    logo.png                 侧边栏大图（512）
    static/favicon.png       网页图标（64）
    static/favicon.ico       网页/任务栏图标（多尺寸）
    launcher/cyrene.ico      快捷方式图标（多尺寸）
    launcher/cyrene_avatar.ico
    launcher/logo.ico
    launcher/tray_icon.png   托盘小图标（64，锐化过）
    launcher/tray_icon_256.png
    background.jpg           页面背景（1920 宽，带一点白纱保证文字可读）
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

from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter

BASE = Path(__file__).resolve().parents[1]
SRC = BASE / "assets_src"
FACE = SRC / "face.jpg"
KEYART = SRC / "keyart.jpg"

ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def load(path: Path) -> Image.Image:
    image = Image.open(path).convert("RGB")
    return image


def face_square(image: Image.Image, focus: tuple[float, float] = (0.5, 0.46), zoom: float = 1.0) -> Image.Image:
    """裁成正方形：以脸部为中心。focus 是相对坐标（0~1）。"""
    w, h = image.size
    side = int(min(w, h) / max(zoom, 0.1))
    cx, cy = int(w * focus[0]), int(h * focus[1])
    left = max(0, min(w - side, cx - side // 2))
    top = max(0, min(h - side, cy - side // 2))
    return image.crop((left, top, left + side, top + side))


def rounded_icon(image: Image.Image, size: int, radius_ratio: float = 0.22) -> Image.Image:
    """做圆角方形图标（Windows 11 风格），透明角。"""
    from PIL import ImageDraw

    square = image.resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    radius = int(size * radius_ratio)
    draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(square, (0, 0), mask)
    return out


def build_face_assets() -> None:
    if not FACE.is_file():
        raise SystemExit(f"缺少 {FACE}（脸部特写）")
    face = load(FACE)
    square = face_square(face, focus=(0.5, 0.44), zoom=1.0)

    # 聊天头像 / 侧边栏大图：圆角方形，带一点锐度提升
    big = rounded_icon(square, 512, radius_ratio=0.24)
    big = big.filter(ImageFilter.UnsharpMask(radius=1.2, percent=60, threshold=2))
    big.save(BASE / "xilian_avatar.png", optimize=True)
    big.save(BASE / "logo.png", optimize=True)

    # 网页图标
    static = BASE / "static"
    static.mkdir(exist_ok=True)
    rounded_icon(square, 64, 0.22).save(static / "favicon.png", optimize=True)
    ico_img = rounded_icon(square, 256, 0.22)
    ico_img.save(static / "favicon.ico", sizes=ICO_SIZES)

    # 快捷方式 / 程序图标
    launcher = BASE / "launcher"
    for name in ("cyrene.ico", "cyrene_avatar.ico", "logo.ico"):
        ico_img.save(launcher / name, sizes=ICO_SIZES)

    # 托盘：小尺寸要单独锐化，否则 16~24px 糊
    tray64 = rounded_icon(square, 64, 0.22)
    tray64 = tray64.filter(ImageFilter.UnsharpMask(radius=1.0, percent=110, threshold=1))
    tray64 = ImageEnhance.Contrast(tray64).enhance(1.08)
    tray64.save(launcher / "tray_icon.png", optimize=True)
    rounded_icon(square, 256, 0.22).save(launcher / "tray_icon_256.png", optimize=True)

    print("   头像/图标已完成")


def build_background(veil: float = 0.14) -> None:
    if not KEYART.is_file():
        raise SystemExit(f"缺少 {KEYART}（背景原图）")
    art = load(KEYART)
    w, h = art.size
    target_w = 1920
    if w > target_w:
        art = art.resize((target_w, int(h * target_w / w)), Image.LANCZOS)

    # 轻微提亮 + 白纱（保证上面的文字读得清，又保留画面）
    art = ImageEnhance.Brightness(art).enhance(1.04)
    if veil > 0:
        overlay = Image.new("RGB", art.size, (255, 248, 250))
        art = Image.blend(art, overlay, veil)

    out = BASE / "background.jpg"
    art.save(out, quality=82, optimize=True, progressive=True)

    # 旧的 background.png 优先级更高，会盖住新的 → 挪走
    old_png = BASE / "background.png"
    if old_png.is_file():
        old_png.rename(BASE / "background_old.png")
        print("   旧的 background.png 已改名为 background_old.png")
    size_kb = out.stat().st_size / 1024
    print(f"   背景已完成：{out.name} {size_kb:.0f} KB（{art.size[0]}×{art.size[1]}）")


def main() -> int:
    build_face_assets()
    build_background()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
