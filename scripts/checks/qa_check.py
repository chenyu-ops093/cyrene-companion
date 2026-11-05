"""改完代码后的「问答自检」：像人一样问几句，看她说得像不像她。

用法
    python qa_check.py            # 全部
    python qa_check.py 群          # 只跑带「群」标签的

判据（不比对原文，只查"像不像人"的硬条件）
    · 不能空
    · 不能答非所问（问 A 却背歌词/报时间模板）
    · 不能复读（同一批里不该出现两段一模一样的回复）
    · 群聊里不许整段歌词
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

sys.stdout.reconfigure(encoding="utf-8")

from simple_agent.agent import react

GROUP = "qq_g<群号>_1801337762"
MARK = "【群里最近的消息（只供参考，不要直接复述）】"

CASES = [
    ("私聊", "今天有点累", "安慰，不该背歌词/报时间"),
    ("私聊", "昔涟好棒", "害羞或道谢，不该唱歌"),
    ("私聊", "现在几点了", "说时间，带一点关心"),
    ("私聊", "你记得我喜欢什么吗", "说事实（粉色/雨天），不该编"),
    ("私聊", "我是不是很失败", "先接住情绪，不借她自己的日子"),
    ("私聊", "唱一下昔涟", "可以唱（给歌词）"),
    ("私聊", "昔涟喜欢吃什么呀", "说偏好，不该逐顿报三餐"),
    ("群", "昔涟好棒", "夸她，不该甩歌词"),
    ("群", "唱一下昔涟", "群里不该整段唱"),
    ("群", "昔涟都会唱歌呀？", "回答会不会，不该念词"),
]

LYRIC = "曾许下心愿"
TIME_TEMPLATE = "现在是 20"


def run_all(only: str | None = None) -> int:
    bad = 0
    seen: dict[str, str] = {}
    for tag, text, expect in CASES:
        if only and only not in tag and only not in text:
            continue
        if tag == "群":
            task = f"{text}\n\n{MARK}\n「昔涟都会唱歌呀？」\n「唱一下昔涟」"
            sid, owner = GROUP, GROUP
        else:
            task, sid, owner = text, "qa-check", "local"
        r = react(task, history=[], session_id=sid, owner=owner)
        out = "".join(str(x) for x in r["answer_stream"]).strip()

        problems = []
        if not out:
            problems.append("空回答")
        if tag == "群" and LYRIC in out:
            problems.append("群里甩了整段歌词")
        if text == "昔涟好棒" and LYRIC in out:
            problems.append("夸她也唱歌")
        if "喜欢吃什么" in text and all(w in out for w in ("早饭", "午饭", "晚饭")):
            problems.append("把今日三餐当成了偏好")
        if text != "现在几点了" and TIME_TEMPLATE in out:
            problems.append("答非所问（报时间模板）")
        if out and out in seen:
            problems.append(f"和「{seen[out]}」一字不差")
        if out:
            seen[out] = text

        flag = "✅" if not problems else "❌ " + "、".join(problems)
        bad += 1 if problems else 0
        print(f"   {flag} [{tag}] {text}（{expect}）")
        print(f"        → {out[:70]}")

    print()
    print(f"   共 {len([c for c in CASES if not only or only in c[0] or only in c[1]])} 条，问题 {bad} 处")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(run_all(sys.argv[1] if len(sys.argv) > 1 else None))
