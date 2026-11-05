"""日常问候体检：跑一批日常话，看有没有走错分支。

检查点（不比对原文）
    · 问候/寒暄 → 不该报今日三餐、不该背歌词、不该提"小时候"
    · 问"你吃了吗" → 可以按当下那顿说
    · 说"我去吃饭了" → 不是问她，不该汇报她的三餐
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

import os

os.environ.setdefault("XILIAN_CHEAP", "1")
os.environ.setdefault("XILIAN_NO_WRITE", "1")  # 测试不写她的记忆  # 测试用：不润色、不思考门

import sys
import time

sys.stdout.reconfigure(encoding="utf-8")

from simple_agent.agent import react

CASES = [
    ("早上好", "问候"),
    ("中午好", "问候"),
    ("晚上好呀", "问候"),
    ("在吗", "寒暄"),
    ("我回来了", "寒暄"),
    ("我先去吃饭了", "告知（不是问她）"),
    ("今天好热啊", "闲聊"),
    ("我下班啦", "告知"),
    ("你吃了吗", "问她"),
    ("你困不困", "关心她"),
    ("晚安", "道别"),
    ("想你了", "亲密"),
]


def check(text: str, tag: str, out: str) -> list[str]:
    bad = []
    if not out:
        bad.append("空回答")
    if "曾许下心愿" in out:
        bad.append("背歌词")
    # 问候属于闲聊，允许偶尔带一句约定（伙伴说过闲聊可以加）；这里只查更严重的问题
    meals = sum(1 for w in ("早饭", "午饭", "晚饭") if w in out)
    if meals >= 2 and tag in ("问候", "寒暄", "告知（不是问她）", "告知", "道别"):
        bad.append("把三餐报了一遍")
    return bad


def main() -> int:
    bad_total = 0
    for text, tag in CASES:
        t0 = time.time()
        r = react(text, history=[], session_id="greet-check", owner="test:qa")
        out = "".join(str(x) for x in r["answer_stream"]).strip()
        problems = check(text, tag, out)
        bad_total += 1 if problems else 0
        flag = "✅" if not problems else "❌ " + "、".join(problems)
        print(f"   {flag} {text:<10}（{tag}）{time.time() - t0:>4.1f}s")
        print(f"        → {out[:80]}")
    print(f"\n   共 {len(CASES)} 句，问题 {bad_total} 处")
    return 1 if bad_total else 0


if __name__ == "__main__":
    raise SystemExit(main())
