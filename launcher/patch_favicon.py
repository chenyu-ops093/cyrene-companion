"""把 Streamlit 首页里的 favicon 指向我们自己的 256 尺寸图标（幂等、可重复执行）。

为什么需要它
- Streamlit 的 `<head>` 里写死了 `href="./favicon.png"`，而它提供的那个文件永远是 32×32；
- 32×32 在高分屏/缩放屏的任务栏上会被拉伸 → 看起来糊；
- 在正文里用 st.markdown 插入 `<link rel="icon">` 浏览器**不理会**（实测 Edge 只存了 16/32）。

做法
- 把 `site-packages/streamlit/static/index.html` 里那一行改成指向 `/app/static/favicon.png`
  （由 `--server.enableStaticServing true` 提供，256×256），并补上 sizes 声明；
- 因为是**每次启动前**跑一遍，将来 `pip install -U streamlit` 覆盖了文件，下次启动会自动修回来；
- 改动可逆：文件里保留原始内容备份（index.html.streamlit.bak），随时能还原。
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ORIGINAL = '<link rel="shortcut icon" href="./favicon.png" />'
# 版本戳：图标换了以后，浏览器/Edge 不会一直吃旧缓存
def _favicon_version() -> str:
    import config
    try:
        png = config.BASE_DIR / "static" / "favicon.png"
        return str(int(png.stat().st_mtime)) if png.is_file() else "1"
    except Exception:
        return "1"


PATCHED = (
    '<link rel="icon" type="image/png" sizes="256x256" href="/app/static/favicon.png?v=__VER__" />'
    '<link rel="shortcut icon" href="/app/static/favicon.ico?v=__VER__" />'
)


def patch(verbose: bool = True) -> str:
    """返回状态：patched / already / missing / error:..."""
    try:
        import streamlit
    except Exception as exc:
        return f"error: 找不到 streamlit（{exc}）"

    index = Path(streamlit.__file__).parent / "static" / "index.html"
    if not index.is_file():
        return "missing: 找不到 index.html"

    try:
        html = index.read_text(encoding="utf-8")
    except Exception as exc:
        return f"error: 读取失败（{exc}）"

    # 目标 HTML：把 __VER__ 换成真实的版本戳（favicon.png 的修改时间）
    target = PATCHED.replace("__VER__", _favicon_version())

    import re

    # 已经是我们打过的（任意版本）：用正则整体替换成当前版本，保证图标换了能生效
    ours = re.compile(r'<link rel="icon"[^>]*>\s*<link rel="shortcut icon"[^>]*>')
    if ours.search(html):
        new_html = ours.sub(target, html, count=1)
        if new_html == html:
            return "already"
    elif ORIGINAL in html:
        new_html = html.replace(ORIGINAL, target, 1)
    else:
        # 版本不同：只要找得到 favicon 那一行就换掉
        pattern = re.compile(r'<link rel="shortcut icon" href="\.[^"]*" ?/?>')
        if not pattern.search(html):
            return "missing: 首页里没有 favicon 声明，跳过"
        new_html = pattern.sub(target, html, count=1)

    try:
        backup = index.with_suffix(".html.streamlit.bak")
        if not backup.is_file():
            shutil.copy2(index, backup)
        index.write_text(new_html, encoding="utf-8")
    except Exception as exc:
        return f"error: 写入失败（{exc}）"

    if verbose:
        print(f"[favicon] 已修补 {index}（版本 {_favicon_version()}）")
    return "patched"


if __name__ == "__main__":
    status = patch()
    print("状态:", status)
    sys.exit(0 if status in ("patched", "already") else 1)
