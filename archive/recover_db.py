"""从 base 文件 + WAL 里恢复被误删的消息。

原理
    sessions.db 本体停在 11-03 22:37（959 条消息都在里面，包括被我删掉的那两个会话）；
    11-04 的写入（包括我的 DELETE）都还在 -wal 里。
    所以：拿 base 当底，再把 WAL 的帧**截断到删除之前**重放一遍 —— 
    既拿回老消息，也保住今天的新消息。

做法
    逐帧试：取前 N 帧写成一个新的 wal，喂给 base 的副本，看消息数和最新时间。
    N 从大到小找"消息最多、且包含今天"的那个 N。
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


def parse_wal(wal: bytes):
    if len(wal) < 32:
        return 0, 0
    magic, version, page_size, _ckpt, _salt1, _salt2, c1, c2 = struct.unpack(">8I", wal[:32])
    return page_size, (len(wal) - 32) // (24 + page_size)


def build(n_frames: int, page_size: int, wal: bytes) -> bytes:
    return wal[:32] + wal[32 : 32 + n_frames * (24 + page_size)]


def try_frames(tmpdir: Path, n_frames: int, page_size: int, wal: bytes) -> tuple[int, str]:
    db = tmpdir / "t.db"
    shutil.copy2(DB, db)
    for extra in ("t.db-wal", "t.db-shm"):
        p = tmpdir / extra
        if p.exists():
            p.unlink()
    if n_frames > 0:
        (tmpdir / "t.db-wal").write_bytes(build(n_frames, page_size, wal))
    try:
        con = sqlite3.connect(str(db))
        cur = con.cursor()
        cur.execute("SELECT COUNT(*), MAX(created_at) FROM messages")
        n, last = cur.fetchone()
        con.close()
        return int(n or 0), str(last or "")
    except Exception as exc:
        return -1, f"err:{exc}"


def main() -> int:
    if not DB.is_file() or not WAL.is_file():
        print("   快照不完整")
        return 1
    wal = WAL.read_bytes()
    page_size, frames = parse_wal(wal)
    print(f"   页大小 {page_size} · 共 {frames} 帧")
    if frames <= 0:
        return 1

    best = None
    with tempfile.TemporaryDirectory() as td:
        tmpdir = Path(td)
        # 从最后往前找：第一个"消息数最多"的 N 就是删除之前
        lo, hi = 0, frames
        # 先看全量（含删除）
        n_all, last_all = try_frames(tmpdir, frames, page_size, wal)
        print(f"   全量重放：{n_all} 条，最新 {last_all}")
        # 二分找最大消息数（删除会减少条数，所以是单调的）
        while lo < hi:
            mid = (lo + hi) // 2
            n, last = try_frames(tmpdir, mid, page_size, wal)
            if last.startswith("2026-11-04") or mid == 0:
                hi = mid
            else:
                lo = mid + 1
        for cand in range(max(0, lo - 40), min(frames, lo + 40) + 1):
            n, last = try_frames(tmpdir, cand, page_size, wal)
            if n > (best[1] if best else -1):
                best = (cand, n, last)
        cand, n, last = best
        print(f"   选中 {cand} 帧：{n} 条，最新 {last}")
        if n < 900:
            print("   [warn] 条数偏少，先别覆盖，看看下面输出")
        # 把结果落成一个干净的 db
        shutil.copy2(DB, BASE / "_restored.db")
        (BASE / "_restored.db-wal").write_bytes(build(cand, page_size, wal))
        con = sqlite3.connect(str(BASE / "_restored.db"))
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.close()
        (BASE / "_restored.db-wal").unlink(missing_ok=True)
        (BASE / "_restored.db-shm").unlink(missing_ok=True)
        print("   已生成 _restored.db")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
