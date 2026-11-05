"""从 keyart 里裁出头像候选（立绘感）。

输出到 assets_src/ 下的候选图，供挑选：
    cand_xi_xilian.png   左侧那位（小昔涟）半身
    cand_wide.png        整幅构图（含笼中身影）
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

from PIL import Image, ImageDraw, ImageEnhance

BASE = Path(__file__).resolve().parents[1]
SRC = BASE / "assets_src"
KEYART = SRC / "keyart.jpg"


def rounded(image: Image.Image, size: int, radius_ratio: float = 0.22) -> Image.Image:
    square = image.resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, size - 1, size - 1], radius=int(size * radius_ratio), fill=255
    )
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(square, (0, 0), mask)
    return out


def main() -> int:
    art = Image.open(KEYART).convert("RGB")
    w, h = art.size
    print(f"   原图 {w}×{h}")

    # 左侧小昔涟大致在画面 x 26%~40%、y 38%~78% 的区域；给足空间做成半身立绘感
    left = int(w * 0.17)
    right = int(w * 0.47)
    top = int(h * 0.30)
    bottom = int(h * 0.86)
    side = min(right - left, bottom - top)
    cx = (left + right) // 2
    cy = (top + bottom) // 2
    box = (cx - side // 2, cy - side // 2, cx + side // 2, cy + side // 2)
    box = (
        max(0, box[0]),
        max(0, box[1]),
        min(w, box[2]),
        min(h, box[3]),
    )
    crop = art.crop(box)
    crop = ImageEnhance.Brightness(crop).enhance(1.03)
    rounded(crop, 512).save(SRC / "cand_xi_xilian.png", optimize=True)
    print(f"   已生成 cand_xi_xilian.png（裁切框 {box}）")

    # 整幅构图（正方形中心裁）
    side2 = min(w, h)
    box2 = ((w - side2) // 2, (h - side2) // 2, (w + side2) // 2, (h + side2) // 2)
    rounded(art.crop(box2), 512).save(SRC / "cand_wide.png", optimize=True)
    print("   已生成 cand_wide.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
