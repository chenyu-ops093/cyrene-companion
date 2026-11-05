"""从 sessions.db / -wal 的原始字节里把被删掉的聊天文本捞出来。

背景：我清理测试数据时把两个真实会话的所有 messages 一起删了。
DELETE 只把页面标成空闲，文本还躺在文件里 —— 所以按"连续的中文串"扫一遍，
能捞回多少算多少。丢掉的是结构（谁说的、什么时候），文字本身尽量留住。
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

sys.stdout.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parents[1]
SRC = sorted(d for d in BASE.glob("recover_*") if d.is_dir())
OUT = BASE / "recovered_messages.txt"

CJK = re.compile(r"[\u4e00-\u9fff\uff00-\uffef\u3000-\u303f0-9A-Za-z，。！？、；：「」『』（）…—～·♪\s]{6,}")


def scan(path: Path) -> list[str]:
    try:
        raw = path.read_bytes()
    except Exception:
        return []
    text = raw.decode("utf-8", "ignore")
    hits: list[str] = []
    for m in CJK.finditer(text):
        s = " ".join(m.group(0).split())
        if len(s) >= 8 and not s.isdigit():
            hits.append(s)
    return hits


def main() -> int:
    if not SRC:
        print("   没找到 recover_* 快照目录")
        return 1
    d = SRC[-1]
    all_hits: list[str] = []
    for name in ("sessions.db", "sessions.db-wal"):
        p = d / name
        if p.is_file():
            hits = scan(p)
            print(f"   {name}: 扫到 {len(hits)} 段")
            all_hits.extend(hits)

    # 去重（长句优先），去掉明显是 SQL/表结构/元数据的东西
    seen: set[str] = set()
    out: list[str] = []
    noise = ("CREATE TABLE", "sqlite", "session_id", "created_at", "turn_id",
             "PRAGMA", "INDEX", "SELECT", "spice:", "proactive", "meta", "cover")
    for s in sorted(set(all_hits), key=len, reverse=True):
        if any(n in s for n in noise):
            continue
        key = s[:60]
        if key in seen:
            continue
        seen.add(key)
        out.append(s)

    out.sort(key=len, reverse=True)
    OUT.write_text("\n\n".join(out), encoding="utf-8")
    print(f"   去重后 {len(out)} 段 → {OUT.name}")
    total_chars = sum(len(x) for x in out)
    print(f"   合计 {total_chars:,} 字")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
