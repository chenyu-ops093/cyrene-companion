"""API 鉴权：HMAC 签名的自包含令牌（不依赖第三方 JWT 库）。

- 令牌内容：{"o": owner, "e": 过期时间戳}，用 api_secret.key 做 HMAC-SHA256 签名。
- 客户端带令牌的方式：`Authorization: Bearer <token>`，或 `?token=<token>`
  （EventSource / 小程序某些场景不方便带 header，所以两种都支持）。
- FastAPI 依赖 current_owner 会把令牌换成 owner，路由里所有读写都用它做隔离。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from fastapi import Header, HTTPException, Query, status

from api.settings import TOKEN_TTL_SECONDS, token_secret


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def issue_token(owner: str, ttl_seconds: int | None = None) -> str:
    if not owner:
        raise ValueError("owner 不能为空")
    payload = {"o": owner, "e": int(time.time()) + int(ttl_seconds or TOKEN_TTL_SECONDS)}
    body = _b64encode(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    signature = _b64encode(hmac.new(token_secret(), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{signature}"


def verify_token(token: str | None) -> str | None:
    """校验令牌，返回 owner；无效/过期返回 None。"""
    if not token or "." not in token:
        return None
    body, _, signature = token.partition(".")
    expected = _b64encode(hmac.new(token_secret(), body.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        payload = json.loads(_b64decode(body).decode("utf-8"))
    except Exception:
        return None
    if int(payload.get("e", 0)) < time.time():
        return None
    owner = payload.get("o")
    return str(owner) if owner else None


def _extract(authorization: str | None, token: str | None) -> str | None:
    if token:
        return token
    if authorization:
        parts = authorization.split()
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1]
        return authorization.strip()
    return None


async def current_owner(
    authorization: str | None = Header(default=None),
    token: str | None = Query(default=None),
) -> str:
    """FastAPI 依赖：把请求里的令牌换成 owner。"""
    owner = verify_token(_extract(authorization, token))
    if not owner:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少或无效的令牌，请先调用 /api/login",
        )
    return owner
