"""测"识别人物"：给她几张图，看她认不认得出。"""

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

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

import image_prep
from simple_agent.agent import react

CASES = [
    ("stickers/bashful.png", "图里这个人是谁？"),
    ("stickers/happy.png", "你认得图里这个角色吗？她叫什么名字？"),
]

for path, q in CASES:
    p = Path(path)
    if not p.is_file():
        print(f"   跳过（没有 {path}）")
        continue
    urls = image_prep.prepare(p.read_bytes())
    if not urls:
        print(f"   {path}: 预处理失败")
        continue
    r = react(q, history=[], session_id=f"who-{p.stem}", owner="local", image=urls[0])
    ans = "".join(str(x) for x in r["answer_stream"]).strip()
    print(f"   [{p.name}] {q}")
    print(f"      → {ans[:220]}")
    print()
