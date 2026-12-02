"""和风天气 Key / Host 的本地读写。

QWeather 的 Key 和「专属 API Host」是一对：换账号时两个都要换。
写在项目根目录 `.env`，只在本机；不会上传。
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import config

ENV_FILE = Path(config.BASE_DIR) / ".env"
KEY_NAME = "QWEATHER_API_KEY"
HOST_NAME = "QWEATHER_API_HOST"
_ALLOWED = (KEY_NAME, HOST_NAME)


def _lines() -> list[str]:
    try:
        if ENV_FILE.is_file():
            return ENV_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        pass
    return []


def read_env() -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in _lines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        out[name.strip()] = value.strip().strip('"').strip("'")
    return out


def mask(value: str | None) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if len(text) <= 8:
        return text[:2] + "****" + text[-2:]
    return text[:4] + "****" + text[-4:]


def get_key() -> str:
    return (os.getenv(KEY_NAME) or read_env().get(KEY_NAME) or "").strip()


def get_host() -> str:
    value = (os.getenv(HOST_NAME) or read_env().get(HOST_NAME) or "").strip()
    return value or config.weather_host()


def status() -> dict:
    key = get_key()
    return {
        "configured": bool(key),
        "masked": mask(key),
        "host": get_host(),
        "key": key,
    }


def _write(lines: list[str]) -> None:
    ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = ENV_FILE.with_name(".env.tmp")
    tmp.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    os.replace(tmp, ENV_FILE)


def _matches(line: str, name: str) -> bool:
    return re.match(rf"^\s*{re.escape(name)}\s*=", line) is not None


def set_env(name: str, value: str) -> None:
    if name not in _ALLOWED:
        raise ValueError("不认识的配置项")
    value = str(value or "").strip()
    lines = _lines()
    out: list[str] = []
    done = False
    for line in lines:
        if _matches(line, name):
            out.append(f"{name}={value}")
            done = True
        else:
            out.append(line)
    if not done:
        out.append(f"{name}={value}")
    _write(out)
    os.environ[name] = value


def clear_key() -> None:
    lines = [line for line in _lines() if not _matches(line, KEY_NAME)]
    _write(lines)
    os.environ.pop(KEY_NAME, None)
