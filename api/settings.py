"""后端 API 的配置：监听地址、令牌密钥、微信小程序凭证、静态资源目录。

全部通过环境变量可覆盖，默认值保证「本机跑起来就能用」。
不写入 .env（那是隐私文件），密钥单独存 api_secret.key（已加入 .gitignore）。
"""

from __future__ import annotations

import hashlib
import os
import secrets
from pathlib import Path

import config

API_HOST = os.getenv("XILIAN_API_HOST", "127.0.0.1")
API_PORT = int(os.getenv("XILIAN_API_PORT", "8787"))
TOKEN_TTL_SECONDS = int(os.getenv("XILIAN_TOKEN_TTL", str(30 * 24 * 3600)))  # 默认 30 天

SECRET_FILE = config.BASE_DIR / "api_secret.key"
STATIC_DIR = Path(  # 云端可指到持久化卷，避免重启后语音缓存丢失
    config.env("XILIAN_STATIC_DIR") or str(config.BASE_DIR / "static_api")
)
AUDIO_DIR = STATIC_DIR / "audio"
ICON_DIR = STATIC_DIR / "icons"  # PWA 图标

# 微信小程序（没配就先走 device_id 的开发模式）
WECHAT_APPID = os.getenv("WECHAT_APPID", "").strip()
WECHAT_SECRET = os.getenv("WECHAT_SECRET", "").strip()

# 管理密钥：只有配了它，才能查看「客户端错误上报」。
# 不配 = 那些接口直接 404（默认什么都不暴露）。
ADMIN_KEY = os.getenv("XILIAN_ADMIN_KEY", "").strip()


def token_secret() -> bytes:
    """签名密钥：优先取环境变量，其次读文件，都没有就生成一个并存下来。"""
    env = os.getenv("XILIAN_API_SECRET", "").strip()
    if env:
        return env.encode("utf-8")
    try:
        if SECRET_FILE.is_file():
            value = SECRET_FILE.read_text(encoding="utf-8").strip()
            if value:
                return value.encode("utf-8")
        value = secrets.token_urlsafe(48)
        SECRET_FILE.write_text(value, encoding="utf-8")
        try:
            os.chmod(SECRET_FILE, 0o600)
        except OSError:
            pass
        config.get_logger().info("已生成 API 签名密钥：%s", SECRET_FILE.name)
        return value.encode("utf-8")
    except Exception as exc:  # 极端情况下也不让服务起不来
        config.get_logger().warning("读取/生成 API 密钥失败，改用临时密钥：%s", exc)
        return secrets.token_urlsafe(48).encode("utf-8")


def ensure_dirs() -> None:
    for path in (STATIC_DIR, AUDIO_DIR, ICON_DIR, config.UPLOAD_DIR, config.AVATAR_DIR):
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            config.get_logger().warning("创建目录 %s 失败：%s", path, exc)


def ensure_icons() -> None:
    """缺什么补什么地生成 PWA 图标（素材优先用她的头像）。

    放在启动时做，是为了「克隆下来就能用」——图标属于运行产物，不放进仓库。
    """
    try:
        from PIL import Image
    except Exception as exc:  # 没有 Pillow 就跳过，不影响服务
        config.get_logger().warning("没装 Pillow，跳过 PWA 图标生成：%s", exc)
        return

    source = config.BASE_DIR / "xilian_avatar.png"
    if not source.is_file():
        source = config.BASE_DIR / "xilian.png"
    if not source.is_file():
        return

    try:
        art = Image.open(source).convert("RGBA")
    except Exception as exc:
        config.get_logger().warning("读取头像失败，跳过 PWA 图标：%s", exc)
        return

    targets = {
        "icon-192.png": (192, False),
        "icon-512.png": (512, False),
        "apple-touch-icon.png": (180, False),
        "maskable-512.png": (512, True),
    }
    for name, (size, maskable) in targets.items():
        path = ICON_DIR / name
        if path.is_file():
            continue
        try:
            if maskable:
                # 给圆形/异形裁切留安全边距，底色用她的粉
                inner = int(size * 0.72)
                canvas = Image.new("RGBA", (size, size), (255, 240, 245, 255))
                canvas.paste(art.resize((inner, inner), Image.LANCZOS), ((size - inner) // 2, (size - inner) // 2))
                canvas.convert("RGB").save(path, "PNG", optimize=True)
            else:
                art.resize((size, size), Image.LANCZOS).convert("RGB").save(path, "PNG", optimize=True)
        except Exception as exc:
            config.get_logger().warning("生成图标 %s 失败：%s", name, exc)


def owner_from_device(device_id: str) -> str:
    """开发/自用模式：把设备标识哈希成一个稳定的 owner。"""
    digest = hashlib.sha1((device_id or "").encode("utf-8")).hexdigest()[:16]
    return f"dev:{digest}"


def owner_from_wechat(code: str) -> str | None:
    """用小程序 wx.login 的 code 换 openid；未配置凭证或失败时返回 None。"""
    if not (WECHAT_APPID and WECHAT_SECRET):
        return None
    try:
        import requests

        response = requests.get(
            "https://api.weixin.qq.com/sns/jscode2session",
            params={
                "appid": WECHAT_APPID,
                "secret": WECHAT_SECRET,
                "js_code": code,
                "grant_type": "authorization_code",
            },
            timeout=8,
        )
        data = response.json()
        openid = data.get("openid")
        if not openid:
            config.get_logger().warning("微信登录失败：%s", data)
            return None
        return f"wx:{openid}"
    except Exception as exc:
        config.get_logger().warning("微信登录异常：%s", exc)
        return None


def audio_path_for(text: str) -> Path:
    """TTS 文件按文本哈希命名，相同文本自动复用。"""
    import hashlib as _hashlib

    digest = _hashlib.sha1((text or "").encode("utf-8")).hexdigest()
    return AUDIO_DIR / f"{digest}.mp3"
