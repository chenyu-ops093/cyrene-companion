"""把恢复版里的消息合并回线上库（不替换文件，避免跟正在运行的进程抢锁）。

为什么不用替换
    sessions.db-wal 一直有进程持有，删掉就会被重建，替换本体后 WAL 一重放又变回删除后的状态。
    所以改成"合并"：从 _restored.db 里把线上库没有的消息补进去。

去重口径
    同一个会话 + 同一个创建时间 + 同一段内容 → 视为同一条。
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

import sqlite3
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parents[1]
LIVE = BASE / "sessions.db"
REST = BASE / "_restored.db"


def main() -> int:
    if not REST.is_file():
        print("   没有 _restored.db")
        return 1
    con = sqlite3.connect(str(LIVE), timeout=15)
    con.execute("PRAGMA busy_timeout=15000")
    cur = con.cursor()
    cur.execute("ATTACH DATABASE ? AS r", (str(REST),))

    cur.execute("SELECT COUNT(*) FROM messages")
    before = cur.fetchone()[0]

    # 1) 会话表：缺的补上
    added_sessions = 0
    try:
        cur.execute(
            "INSERT INTO sessions (id, owner, title, created_at, updated_at) "
            "SELECT id, owner, title, created_at, updated_at FROM r.sessions "
            "WHERE id NOT IN (SELECT id FROM main.sessions)"
        )
        added_sessions = cur.rowcount
    except Exception as exc:
        print("   会话表跳过：", exc)

    # 2) 消息：按 (session_id, created_at, content) 去重后补
    cur.execute(
        "INSERT INTO messages (session_id, role, content, created_at) "
        "SELECT m.session_id, m.role, m.content, m.created_at FROM r.messages m "
        "WHERE NOT EXISTS ("
        "  SELECT 1 FROM main.messages x WHERE x.session_id = m.session_id "
        "    AND x.created_at = m.created_at AND x.content = m.content"
        ")"
    )
    added_msgs = cur.rowcount
    con.commit()

    cur.execute("SELECT COUNT(*), MAX(created_at) FROM messages")
    after, last = cur.fetchone()
    con.close()

    print(f"   消息 {before} → {after}（补进 {added_msgs} 条）")
    print(f"   会话补进 {added_sessions} 个")
    print(f"   最新时间：{last}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
