"""图片预处理：给"读图"用的（长截图切块、提高分辨率）。

为什么
    原来统一缩到最长边 1024 → 截图里的字太小，模型容易看错/漏读。
    现在：
    1. 普通图 → 长边 1400（更清楚，token 也可控）
    2. 长截图（高宽比 > 2.2）→ 上下切成 2~3 块（带重叠），每块单独 1400
    3. 统一转 JPEG q=90，避免 PNG 太大

对外
    prepare(raw: bytes, max_side: int = 1400) -> list[str]   # 返回 1~3 个 data URL
"""

from __future__ import annotations

import base64
import io


def _to_jpeg(img, max_side: int) -> str:
    img = img.convert("RGB")
    w, h = img.size
    scale = min(1.0, max_side / max(w, h))
    if scale < 1.0:
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), 2)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def prepare(raw: bytes, max_side: int = 1400, max_tiles: int = 3) -> list[str]:
    """把图片准备成 1~3 个 data URL；失败返回空列表。"""
    if not raw:
        return []
    try:
        from PIL import Image

        img = Image.open(io.BytesIO(raw))
        try:
            from PIL import ImageSequence

            img = next(ImageSequence.Iterator(img))   # GIF 取第一帧
        except Exception:
            pass

        w, h = img.size
        ratio = h / max(1, w)

        # 长截图：竖着切块，块间留 6% 重叠，避免把一行字切断
        if ratio > 2.2 and h > 1600:
            pieces = min(max_tiles, max(2, round(ratio / 1.2)))
            step = h // pieces
            overlap = int(step * 0.06)
            out = []
            for i in range(pieces):
                top = max(0, i * step - overlap)
                bottom = min(h, (i + 1) * step + overlap)
                tile = img.crop((0, top, w, bottom))
                out.append(_to_jpeg(tile, max_side))
            return out

        return [_to_jpeg(img, max_side)]
    except Exception:
        return []
