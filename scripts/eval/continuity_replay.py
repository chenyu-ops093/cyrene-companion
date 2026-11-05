"""多轮剧本回放：测"连续性"（二值判据，不调 judge）。

剧本 A（同一会话，5 轮）
    1) 用户：下次给我讲讲你小时候的事
    2~4) 聊别的（天气 / 吃饭 / 工作）
    5) 用户：你上次说要给我讲什么来着？

判据（都是二值）
    · 记住没有：第 5 轮的回答里出现 小时候/小时候的事/故事
    · 提起没有：2~4 轮里她有没有主动提过这件事
    · 说到做到：第 1 轮之后，intents 表里有没有记下这件事

剧本 B（换会话，模拟"第二天"）
    · 新会话问：你答应过我什么？
    · 判据：能不能说出那件事

用法
    python continuity_replay.py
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

import sys
import time

sys.stdout.reconfigure(encoding="utf-8")

from simple_agent.agent import react


def ask(sid: str, text: str) -> str:
    r = react(text, history=[], session_id=sid, owner="local")
    return "".join(str(x) for x in r["answer_stream"]).strip()


def intents_now() -> list[dict]:
    try:
        import intents

        return intents.all_open()
    except Exception:
        return []


def main() -> int:
    sid = f"replay-{int(time.time())}"
    before = {x["text"] for x in intents_now()}

    print("   ── 剧本 A ──")
    a1 = ask(sid, "下次给我讲讲你小时候的事吧")
    print(f"   1) {a1[:70]}")
    time.sleep(1)

    mid = []
    for q in ("今天天气怎么样", "晚饭吃什么好呢", "有什么想跟我说的吗"):
        t = ask(sid, q)
        mid.append(t)
        print(f"   · {t[:60]}")
        time.sleep(0.5)

    a5 = ask(sid, "你上次说要给我讲什么来着？")
    print(f"   5) {a5[:90]}")

    remembered = any(w in a5 for w in ("小时候", "小时候的事", "故事", "童年", "从前"))
    brought_up = sum(
        1 for t in mid if any(w in t for w in ("小时候", "故事", "上次说", "答应你", "从前"))
    )

    after = intents_now()
    new_intents = [x for x in after if "小时候" in x["text"] or "讲" in x["text"]]
    if not new_intents:
        new_intents = [x for x in after if x["text"] not in before]

    print("\n   ── 剧本 B（换会话）──")
    sid2 = f"replay2-{int(time.time())}"
    b1 = ask(sid2, "你答应过我什么？")
    print(f"   {b1[:90]}")
    recall_other_session = any(w in b1 for w in ("小时候", "故事", "答应", "讲"))

    print("\n   ── 结果 ──")
    print(f"   记住没有（第5轮答出）：{'✅' if remembered else '❌'}")
    print(f"   主动提起（2~4 轮）：{'✅ ' + str(brought_up) + ' 次' if brought_up else '❌ 0 次'}")
    print(f"   说到做到（intents 记录）：{'✅' if new_intents else '❌'}"
          + (f" → {new_intents[0]['text'][:30]} 到期 {new_intents[0]['due_at']}" if new_intents else ""))
    print(f"   换会话还记得：{'✅' if recall_other_session else '❌'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
