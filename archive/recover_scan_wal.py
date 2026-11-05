"""把 WAL 每一帧都试一遍，找"今天 18:08 之后"的消息还在不在。

为什么再挖一次
    上次恢复选了"消息条数最多"的帧位，拿到 997 条、最新 18:08。
    但如果 18:08 之后还聊过几句，那些可能落在别的帧位上（删除前的最后几次提交）。
    这次不按条数选，只找"最新时间戳最靠后"的帧位。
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

import shutil
import sqlite3
import struct
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parents[1]
SNAP = sorted(d for d in BASE.glob("recover_*") if d.is_dir())[-1]
DB = SNAP / "sessions.db"
WAL = SNAP / "sessions.db-wal"


def main() -> int:
    wal = WAL.read_bytes()
    page_size = struct.unpack(">I", wal[8:12])[0]
    frames = (len(wal) - 32) // (24 + page_size)
    print(f"   帧数 {frames} · 页大小 {page_size}")

    best = (0, -1, "")
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for n in range(1, frames + 1):
            db = tmp / "t.db"
            shutil.copy2(DB, db)
            (tmp / "t.db-wal").write_bytes(wal[: 32 + n * (24 + page_size)])
            for junk in ("t.db-shm",):
                p = tmp / junk
                if p.exists():
                    p.unlink()
            try:
                con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                cur = con.cursor()
                cur.execute("SELECT COUNT(*), MAX(created_at) FROM messages")
                cnt, last = cur.fetchone()
                con.close()
            except Exception:
                continue
            if last and str(last) > best[2]:
                best = (n, int(cnt or 0), str(last))
                print(f"   新最晚: 帧 {n} → {cnt} 条，最新 {last}")
    print(f"   结论：最晚出现在第 {best[0]} 帧，{best[1]} 条，最新 {best[2]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
