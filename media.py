"""图片处理：校验、缩放、落盘（识图的图片和用户头像都用它）。

设计要点
- 一律用 Pillow **真正解码一次**：既校验了图片有效性，也顺手统一成 JPEG（省流量、省 token）。
- 自动缩到最长边 max_side（默认 1024）：手机原图动辄 4000px，不缩会又慢又贵。
- 只返回"可以直接访问的相对地址"，具体域名由客户端拼（本地/云端都适用）。
"""

from __future__ import annotations

import base64
import io
import uuid
from pathlib import Path

import config


def _decode(raw: bytes, max_side: int, quality: int) -> bytes | None:
    """解码 → 校正方向 → 缩放 → 转 JPEG 字节。失败返回 None。"""
    try:
        from PIL import Image, ImageOps
    except Exception as exc:  # 没装 Pillow 时优雅跳过
        config.get_logger().warning("没有安装 Pillow，无法处理图片：%s", exc)
        return None

    try:
        with Image.open(io.BytesIO(raw)) as opened:
            image = ImageOps.exif_transpose(opened)  # 手机照片常带旋转信息，这里校正
            if image.mode not in ("RGB", "L"):
                image = image.convert("RGB")
            elif image.mode == "L":
                image = image.convert("RGB")

            if max_side and max(image.size) > max_side:
                scale = max_side / float(max(image.size))
                image = image.resize(
                    (max(1, int(image.width * scale)), max(1, int(image.height * scale))),
                    Image.LANCZOS,
                )

            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=quality, optimize=True)
            return buffer.getvalue()
    except Exception as exc:
        config.get_logger().warning("图片解码失败：%s", exc)
        return None


def save_raw(
    raw: bytes,
    directory: Path,
    url_prefix: str,
    max_side: int = 1024,
    quality: int = 82,
) -> str | None:
    """把图片字节存成文件，返回相对地址（如 /static/uploads/ab12.jpg）。"""
    if not raw:
        return None
    processed = _decode(raw, max_side, quality)
    if not processed:
        return None
    try:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        name = f"{uuid.uuid4().hex[:16]}.jpg"
        (directory / name).write_bytes(processed)
        return f"{url_prefix.rstrip('/')}/{name}"
    except Exception as exc:
        config.get_logger().warning("图片落盘失败：%s", exc)
        return None


def save_data_url(
    data_url: str,
    directory: Path,
    url_prefix: str,
    max_side: int = 1024,
    quality: int = 82,
) -> str | None:
    """把 data URL（或纯 base64）里的图片存下来，返回相对地址。"""
    if not data_url:
        return None
    payload = data_url.split(",", 1)[-1] if data_url.strip().startswith("data:") else data_url
    try:
        raw = base64.b64decode(payload, validate=False)
    except Exception as exc:
        config.get_logger().warning("base64 解码失败：%s", exc)
        return None
    return save_raw(raw, directory, url_prefix, max_side=max_side, quality=quality)


def to_data_url(raw: bytes, mime: str = "image/jpeg") -> str:
    """把图片字节转成 data URL（发给模型用）。"""
    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"


def guess_mime(raw: bytes) -> str:
    """按文件头判断图片类型。"""
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return "image/jpeg"
