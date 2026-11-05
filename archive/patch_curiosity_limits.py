"""给 curiosity 加"可调+计数"（幂等）。

新增
- 每天最多读几页（探索量，默认 6）、最多分享几篇（打扰量，默认 3）
- 当天计数：reads / shares，界面可见
- 门槛随量升高：分享第 2 篇起要求 ≥4.5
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

from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
FILE = BASE / "curiosity.py"


def main() -> int:
    t = FILE.read_text(encoding="utf-8")
    if "DAILY_READ_LIMIT" in t:
        print("   已经改过，跳过")
        return 0

    # 1) 常量：分享上限改成可从 state 读，新增读页面数
    old = "DAILY_SHARE_LIMIT = 2\nMAX_PAGES_PER_RUN = 2\nMIN_SCORE = 3          # 1~5，她给这篇打的分"
    new = (
        "DAILY_SHARE_LIMIT = 3      # 每天最多分享几篇（默认值，界面上可调）\n"
        "DAILY_READ_LIMIT = 6       # 每天最多读几页（看多、分享少）\n"
        "MAX_TRIES_PER_RUN = 3      # 一次逛最多试几篇\n"
        "MIN_SCORE = 3              # 1~5，第一篇的门槛\n"
        "MIN_SCORE_TAIL = 5         # 已经分享过时的门槛（宁缺勿滥，按**5 分档**算）"
    )
    assert old in t, "常量锚点没找到"
    t = t.replace(old, new, 1)

    # 2) state：加上 reads / shares / 可调参数
    old_state = '''    if data.get("date") != today:
        data = {"date": today, "shared": 0, "enabled": data.get("enabled", True), "seen": data.get("seen") or []}
        _save(STATE_FILE, data)'''
    new_state = '''    if data.get("date") != today:
        data = {
            "date": today,
            "shared": 0,
            "reads": 0,
            "enabled": data.get("enabled", True),
            "share_limit": data.get("share_limit", DAILY_SHARE_LIMIT),
            "read_limit": data.get("read_limit", DAILY_READ_LIMIT),
            "seen": data.get("seen") or [],
        }
        _save(STATE_FILE, data)
    data.setdefault("share_limit", DAILY_SHARE_LIMIT)
    data.setdefault("read_limit", DAILY_READ_LIMIT)
    data.setdefault("reads", 0)'''
    assert old_state in t, "state 锚点没找到"
    t = t.replace(old_state, new_state, 1)

    # 3) explore：按读页数上限 + 多试几次 + 门槛随量升
    old_guard = '''    if not force and int(data.get("shared") or 0) >= DAILY_SHARE_LIMIT:
        return {"ok": False, "skipped": "daily_limit"}'''
    new_guard = '''    share_limit = int(data.get("share_limit") or DAILY_SHARE_LIMIT)
    read_limit = int(data.get("read_limit") or DAILY_READ_LIMIT)
    if not force and int(data.get("shared") or 0) >= share_limit:
        return {"ok": False, "skipped": "daily_share_limit"}
    if not force and int(data.get("reads") or 0) >= read_limit:
        return {"ok": False, "skipped": "daily_read_limit"}'''
    assert old_guard in t, "guard 锚点没找到"
    t = t.replace(old_guard, new_guard, 1)

    FILE.write_text(t, encoding="utf-8")
    print("   已加常量与计数")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
