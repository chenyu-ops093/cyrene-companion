"""B 站取数：带 buvid 指纹的会话（解决 412 风控）。

为什么需要
    直接 requests 请求 api.bilibili.com 会返回 412（风控）。
    先取 buvid3/buvid4（finger/spi）并带上 b_nut，和 SESSDATA 一起发，就正常了。

对外
    session()                   带指纹的 requests.Session
    view(bvid) -> (aid, cid, title)
    audio_url(bvid, cid) -> url
    download_audio(bvid, cid, out) -> bool
"""

from __future__ import annotations

import re
import time
from pathlib import Path

import requests

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

_SESSION: requests.Session | None = None
_STAMP: float = 0.0


def bvid(url: str) -> str:
    m = re.search(r"(BV[0-9A-Za-z]{10})", url or "")
    if m:
        return m.group(1)
    if "b23.tv" in (url or ""):
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=15, allow_redirects=True)
            m = re.search(r"(BV[0-9A-Za-z]{10})", r.url or "")
            return m.group(1) if m else ""
        except Exception:
            return ""
    return ""


def session(force_new: bool = False) -> requests.Session:
    """返回一个带 buvid 指纹的会话（1 小时内复用）。"""
    global _SESSION, _STAMP
    if _SESSION is not None and not force_new and (time.time() - _STAMP) < 3600:
        return _SESSION

    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": UA,
            "Referer": "https://www.bilibili.com/",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
    )
    try:
        import config

        sess = config.env("BILI_SESSDATA") or ""
        if sess:
            s.cookies.set("SESSDATA", sess, domain=".bilibili.com")
    except Exception:
        pass

    try:
        spi = s.get("https://api.bilibili.com/x/frontend/finger/spi", timeout=15).json()
        data = spi.get("data") or {}
        if data.get("b_3"):
            s.cookies.set("buvid3", data["b_3"], domain=".bilibili.com")
        if data.get("b_4"):
            s.cookies.set("buvid4", data["b_4"], domain=".bilibili.com")
        s.cookies.set("b_nut", str(int(time.time())), domain=".bilibili.com")
    except Exception:
        pass

    _SESSION = s
    _STAMP = time.time()
    return s


def _get_json(url: str, params: dict, retry: int = 2) -> dict:
    for attempt in range(retry + 1):
        s = session(force_new=(attempt > 0))
        try:
            r = s.get(url, params=params, timeout=20)
            if r.status_code == 412:
                continue
            return r.json()
        except Exception:
            continue
    return {}


def view(bv: str) -> tuple[int, int, str]:
    j = _get_json("https://api.bilibili.com/x/web-interface/view", {"bvid": bv})
    if j.get("code") != 0:
        raise RuntimeError(f"取视频信息失败：{j.get('message') or j.get('code')}")
    d = j.get("data") or {}
    pages = d.get("pages") or [{}]
    cid = int((pages[0] or {}).get("cid") or 0)
    return int(d.get("aid") or 0), cid, str(d.get("title") or bv)


def audio_url(bv: str, cid: int) -> str:
    j = _get_json(
        "https://api.bilibili.com/x/player/playurl",
        {"bvid": bv, "cid": cid, "fnval": 16, "fourk": 0},
    )
    dash = (j.get("data") or {}).get("dash") or {}
    audios = dash.get("audio") or []
    if not audios:
        return ""
    audios.sort(key=lambda a: int(a.get("bandwidth") or 0), reverse=True)
    return audios[0].get("baseUrl") or audios[0].get("base_url") or ""


def audio_candidates(bv: str, cid: int) -> list[str]:
    """所有可用音轨地址（含备用镜像；某个镜像 567 就换一个）。"""
    j = _get_json(
        "https://api.bilibili.com/x/player/playurl",
        {"bvid": bv, "cid": cid, "fnval": 16, "fourk": 0},
    )
    dash = (j.get("data") or {}).get("dash") or {}
    audios = dash.get("audio") or []
    audios.sort(key=lambda a: int(a.get("bandwidth") or 0), reverse=True)
    urls: list[str] = []
    for a in audios:
        for key in ("baseUrl", "base_url"):
            u = a.get(key)
            if u and u not in urls:
                urls.append(u)
        for u in (a.get("backupUrl") or a.get("backup_url") or []):
            if u and u not in urls:
                urls.append(u)
    return urls


def download_audio(bv: str, cid: int, out: Path, max_mb: float = 40.0) -> bool:
    urls = audio_candidates(bv, cid)
    if not urls:
        return False
    out.parent.mkdir(parents=True, exist_ok=True)
    headers = {"Referer": "https://www.bilibili.com/", "Origin": "https://www.bilibili.com"}
    for u in urls[:6]:
        try:
            with session().get(u, timeout=90, stream=True, headers=headers) as r:
                if r.status_code != 200:
                    continue
                size = 0
                with out.open("wb") as f:
                    for chunk in r.iter_content(1024 * 256):
                        if not chunk:
                            continue
                        f.write(chunk)
                        size += len(chunk)
                        if size > max_mb * 1024 * 1024:
                            break
            if out.is_file() and out.stat().st_size > 4096:
                return True
        except Exception:
            continue
    return False


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("用法：python bili_fetch.py <B站链接>")
        raise SystemExit(2)
    bv = bvid(sys.argv[1])
    aid, cid, title = view(bv)
    print("bvid:", bv, "| cid:", cid, "|", title[:40])
    print("audio:", (audio_url(bv, cid) or "拿不到")[:80])
