"""把一个网页的正文存成 txt（给「让她读文件」用）。

用法：
    python save_page.py <网址> [输出文件]
例：
    python save_page.py https://www.bilibili.com/read/cv12345678
    → 保存到 data/网页_<标题前16字>.txt
"""

from __future__ import annotations

# ===== 目录调整补丁（2026-11 整理）：本文件原在项目根，现移入子目录 =====
# 作用：找到项目根（有 config.py 的那一层），保证 import 本地模块、以及所有
# "相对项目根"的路径照样能用。跟本文件在几层目录里无关——别再改成写死的 parents[N]。
import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
del _sys, _pathlib, _p
# ===== 补丁结束 =====

import re
import sys
from pathlib import Path

import config


def main() -> int:
    if len(sys.argv) < 2:
        print("用法: python save_page.py <网址> [输出文件]")
        return 2

    url = sys.argv[1].strip()
    import web_read

    result = web_read.read(url)
    if not result.get("ok"):
        print("读不到：", result.get("error"), result.get("hint") or "")
        return 1

    text = result.get("text") or ""
    title = (result.get("title") or "网页").strip()
    safe = re.sub(r'[\\/:*?"<>|\s]+', "_", title)[:16] or "网页"

    if len(sys.argv) >= 3:
        out = Path(sys.argv[2])
    else:
        out = Path(config.BASE_DIR) / "data" / f"网页_{safe}.txt"

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"{title}\n{url}\n\n{text}", encoding="utf-8")
    print(f"已保存：{out}（{len(text)} 字）")
    print("接着：侧栏 → 让她读文件 → 选这个 txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
