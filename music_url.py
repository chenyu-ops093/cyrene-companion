"""让她自己听：给一个 B 站视频链接，她把音频流拉下来再"摸"。

不下载到你的下载文件夹，全部落在 music_cache/（可随时删）。

支持
    · https://www.bilibili.com/video/BVxxxx
    · https://b23.tv/xxxx
"""

from __future__ import annotations

import re
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent
CACHE = BASE_DIR / "music_cache"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


def _headers() -> dict:
    h = {"User-Agent": UA, "Referer": "https://www.bilibili.com/"}
    try:
        import config

        sess = config.env("BILI_SESSDATA") or ""
        if sess:
            h["Cookie"] = f"SESSDATA={sess}"
    except Exception:
        pass
    return h


def _bv_from(url: str) -> str:
    m = re.search(r"(BV[0-9A-Za-z]{10})", url or "")
    if m:
        return m.group(1)
    if "b23.tv" in (url or ""):
        try:
            r = requests.get(url, headers=_headers(), timeout=15, allow_redirects=True)
            m = re.search(r"(BV[0-9A-Za-z]{10})", r.url or "")
            if m:
                return m.group(1)
        except Exception:
            return ""
    return ""


def fetch_audio(url: str, max_mb: float = 30.0) -> tuple[Path | None, str]:
    """把 B 站视频的音轨拉到 music_cache/（走 bili_fetch 的指纹会话，避开 412）。"""
    import bili_fetch

    bv = bili_fetch.bvid(url)
    if not bv:
        return None, "没认出 B 站链接"
    try:
        aid, cid, title = bili_fetch.view(bv)
    except Exception as exc:
        return None, f"取视频信息失败：{type(exc).__name__}"
    if not cid:
        return None, "拿不到 cid"

    CACHE.mkdir(exist_ok=True)
    safe = re.sub(r"[^\w\u4e00-\u9fff]+", "_", title)[:30] or bv
    out = CACHE / f"{bv}_{safe}.m4a"
    if out.is_file() and out.stat().st_size > 4096:
        return out, title
    if bili_fetch.download_audio(bv, cid, out, max_mb=max_mb):
        return out, title
    return None, "音轨下载失败（可能被拦截）"


def listen(url: str) -> dict:
    """给链接 → 拉音轨 → 分析。"""
    import music_ear

    path, note = fetch_audio(url)
    if not path:
        return {"ok": False, "error": note}
    a = music_ear.analysis(path)
    if a.get("ok"):
        a["title"] = note
        a["source"] = "bilibili"
    return a


if __name__ == "__main__":
    import json
    import sys

    if len(sys.argv) < 2:
        print("用法：python music_url.py <B站视频链接>")
        raise SystemExit(2)
    print(json.dumps(listen(sys.argv[1]), ensure_ascii=False, indent=2))
