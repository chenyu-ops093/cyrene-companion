"""测"识别人物"：给她几张图，看她认不认得出。"""

from __future__ import annotations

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
