"""把 stickers/ 复制到 static/stickers（Streamlit 只认真文件，junction 会被 400）。

什么时候跑
    app 启动时（每次 rerun 都跑，但只复制缺失/变过的文件，很便宜）

对外
    sync() -> int   # 返回新复制的数量
"""

from __future__ import annotations

import shutil
from pathlib import Path

BASE = Path(__file__).resolve().parent
SRC = BASE / "stickers"
DST = BASE / "static" / "stickers"


def sync() -> int:
    if not SRC.is_dir():
        return 0
    DST.mkdir(parents=True, exist_ok=True)
    copied = 0
    for p in SRC.glob("*.png"):
        target = DST / p.name
        try:
            if target.is_file() and target.stat().st_size == p.stat().st_size:
                continue
            shutil.copy2(p, target)
            copied += 1
        except Exception:
            continue
    # 删掉源里已经没有的
    try:
        names = {p.name for p in SRC.glob("*.png")}
        for old in DST.glob("*.png"):
            if old.name not in names:
                old.unlink(missing_ok=True)
    except Exception:
        pass
    return copied


if __name__ == "__main__":
    print("   复制了", sync(), "张")
