"""博查搜索的 curl 兜底（Python 的 SSL 栈连不上这个域名，curl 可以）。

对外：
    bocha(query, count=3) -> (list[dict] | None)
"""

from __future__ import annotations

import json
import os
import subprocess

from winhide import quiet


def _curl_available() -> bool:
    try:
        subprocess.run(["curl.exe", "--version"], capture_output=True, timeout=8, check=False, **quiet())
        return True
    except Exception:
        try:
            subprocess.run(["curl", "--version"], capture_output=True, timeout=8, check=False, **quiet())
            return True
        except Exception:
            return False


def _curl_bin() -> str:
    for name in ("curl.exe", "curl"):
        try:
            subprocess.run([name, "--version"], capture_output=True, timeout=8, check=False, **quiet())
            return name
        except Exception:
            continue
    return ""


def bocha(query: str, count: int = 3) -> list[dict] | None:
    """用 curl 调博查。成功返回结果列表（可能为空），失败返回 None。"""
    key = os.getenv("BOCHA_API_KEY")
    if not key:
        try:
            from pathlib import Path

            env = Path(__file__).resolve().parent / ".env"
            if env.is_file():
                for line in env.read_text(encoding="utf-8").splitlines():
                    if line.strip().startswith("BOCHA_API_KEY"):
                        key = line.split("=", 1)[1].strip().strip('"').strip("'")
                        break
        except Exception:
            pass
    if not key:
        return None

    curl = _curl_bin()
    if not curl:
        return None

    body = json.dumps({"query": query, "summary": True, "count": count}, ensure_ascii=False)
    cmd = [
        curl,
        "-s",
        "--max-time",
        "20",
        "-X",
        "POST",
        "https://api.bochaai.com/v1/web-search",
        "-H",
        f"Authorization: Bearer {key}",
        "-H",
        "Content-Type: application/json",
        "--data-binary",
        body,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=30, **quiet())
    except Exception:
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    try:
        data = json.loads(proc.stdout.decode("utf-8", "replace"))
    except Exception:
        return None

    values = (((data or {}).get("data") or {}).get("webPages") or {}).get("value") or []
    out: list[dict] = []
    for item in values[:count]:
        out.append(
            {
                "title": item.get("name") or "",
                "url": item.get("url") or "",
                "summary": item.get("summary") or item.get("snippet") or "",
            }
        )
    return out
