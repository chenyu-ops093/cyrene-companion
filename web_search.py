"""搜索的备用链路：博查挂了也能搜（Bing → 360，360 的跳转链接会还原）。

对外：
    search(query, count=3) -> list[{"title","url","summary"}]
"""

from __future__ import annotations

import re

H = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}

_SKIP_HOSTS = (
    "bing.com",
    "microsoft.com",
    "msn.com",
    "so.com",
    "360.cn",
    "baidu.com/link",
    "go.microsoft.com",
)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text or "")).strip()


def _ok_url(url: str) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        return False
    return not any(bad in url for bad in _SKIP_HOSTS)


def _resolve(url: str) -> str:
    """so.com/link?… 这类跳转，跟一次拿到真实地址。"""
    if "so.com/link" not in url and "baidu.com/link" not in url:
        return url
    try:
        import requests

        resp = requests.get(url, headers=H, timeout=10, allow_redirects=True, stream=True)
        final = resp.url or url
        resp.close()
        return final
    except Exception:
        return ""


def _bing(query: str, count: int) -> list[dict]:
    import requests
    from bs4 import BeautifulSoup

    resp = requests.get(
        "https://www.bing.com/search",
        params={"q": query, "setlang": "zh-CN"},
        headers=H,
        timeout=15,
    )
    soup = BeautifulSoup(resp.text, "lxml")
    out: list[dict] = []
    blocks = soup.select("li.b_algo") or soup.select("div.b_algo") or soup.select("li.b_ans")
    for block in blocks:
        a = block.select_one("h2 a") or block.select_one("a")
        if not a:
            continue
        url = a.get("href") or ""
        if not _ok_url(url):
            continue
        cap = block.select_one(".b_caption p") or block.select_one("p")
        out.append(
            {
                "title": _clean(a.get_text()),
                "url": url,
                "summary": _clean(cap.get_text()) if cap else "",
            }
        )
        if len(out) >= count:
            break
    return out


def _so(query: str, count: int) -> list[dict]:
    import requests
    from bs4 import BeautifulSoup

    resp = requests.get("https://www.so.com/s", params={"q": query}, headers=H, timeout=15)
    soup = BeautifulSoup(resp.text, "lxml")
    out: list[dict] = []
    for block in soup.select("li.res-list"):
        a = block.select_one("h3 a") or block.select_one("a")
        if not a:
            continue
        raw = a.get("href") or ""
        url = _resolve(raw) if raw.startswith("http") else ""
        if not _ok_url(url):
            continue
        desc = block.select_one(".res-desc") or block.select_one("p")
        out.append(
            {
                "title": _clean(a.get_text()),
                "url": url,
                "summary": _clean(desc.get_text()) if desc else "",
            }
        )
        if len(out) >= count:
            break
    return out


def search(query: str, count: int = 3) -> list[dict]:
    """先用 Bing，不行再换 360。失败返回空列表，绝不抛异常。"""
    q = (query or "").strip()
    if not q:
        return []
    for backend in (_bing, _so):
        try:
            results = backend(q, count)
            if results:
                return results
        except Exception:
            continue
    return []
