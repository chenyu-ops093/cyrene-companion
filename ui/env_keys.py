"""`.env` 里联网服务 Key 的统一读写（本机、明文、不参与人设/记忆）。

只负责"读/写/掩码"，不负责判断某个 Key 怎么用。
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import config

ENV_FILE = Path(config.BASE_DIR) / ".env"
_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


def _lines(path: Path | None = None) -> list[str]:
    file = path or ENV_FILE
    try:
        if file.is_file():
            return file.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        pass
    return []


def read_env(path: Path | None = None) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in _lines(path):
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


def get(name: str, path: Path | None = None) -> str:
    return (os.getenv(name) or read_env(path).get(name) or "").strip()


def _matches(line: str, name: str) -> bool:
    return re.match(rf"^\s*{re.escape(name)}\s*=", line) is not None


def _write(lines: list[str], path: Path | None = None) -> None:
    file = path or ENV_FILE
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_name(".env.tmp")
    tmp.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    os.replace(tmp, file)


def set_env(name: str, value: str, path: Path | None = None) -> None:
    if not _NAME_RE.match(name):
        raise ValueError("配置项名字不合法")
    value = str(value or "").strip()
    lines = _lines(path)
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
    _write(out, path)
    os.environ[name] = value


def remove(name: str, path: Path | None = None) -> None:
    lines = [line for line in _lines(path) if not _matches(line, name)]
    _write(lines, path)
    os.environ.pop(name, None)
