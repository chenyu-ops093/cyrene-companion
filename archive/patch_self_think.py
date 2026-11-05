"""让她自己决定"要不要思考"（幂等）。

做法：每轮开头先做一次极短的自我判断（关思考、只要 yes/no），
然后按她的回答决定后续两步（决策 / 说话）用不用"思考"。

- 判断失败/超时 → 默认不思考（保底不卡）
- 结果写进 trace（event=self_think），侧栏能看到她的选择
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
FILE = BASE / "simple_agent" / "agent.py"

GATE = '''

_SELF_THINK_PROMPT = """伙伴刚说了一句：
{task}

要不要为这句话认真想一想再回答？

判断标准（你自己定）：
- 只是想聊两句、问候、开玩笑、说句晚安 → 不用想，直接答更自然
- 遇到了需要认真对待的事（他的情绪、难题、关于故事和你自己的问题、要写东西）→ 想一想更好
- 拿不准时，宁可不想（先自然地说，不行再补）

只输出一个词：YES 或 NO
"""


def self_think_gate(task: str, image: str | None = None) -> tuple[bool, str]:
    """她自己的判断：这一轮要不要"思考"。返回 (要不要, 她的理由)。"""
    text = (task or "").strip()
    if not text:
        return False, "空消息"
    # 带了图 / 长消息 → 多半要认真看，先按"想"处理
    if image or len(text) > 120:
        return True, "带图或长消息"
    try:
        answer = plain_completion(
            _SELF_THINK_PROMPT.format(task=text[:400]), temperature=0.2, max_tokens=20
        ).strip().upper()
        if answer.startswith("YES") or "YES" in answer[:6]:
            return True, "她自己决定要想"
        return False, "她觉得不用想"
    except Exception:
        return False, "判断失败，先不想"
'''

MODEL_SIG = '''def _chat_json(prompt: str, image: str | None = None, think: bool = False):'''
MODEL_BODY = '''    extra = {} if think else {"thinking": {"type": "disabled"}}
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": _user_content(prompt, image)}],
        temperature=0,
        # 思考与否由她自己决定（见 self_think_gate）
        extra_body=extra,
    )'''


def main() -> int:
    t = FILE.read_text(encoding="utf-8")
    if "self_think_gate" in t:
        print("   已经改过，跳过")
        return 0

    # 1) 插入 gate 函数（放在 _chat_json 之前）
    anchor = "def _chat_json("
    assert anchor in t
    t = t.replace(anchor, GATE.strip("\n") + "\n\n\n" + anchor, 1)

    # 2) _chat_json 支持 think 参数
    old_sig = "def _chat_json(prompt: str, image: str | None = None):"
    assert old_sig in t
    t = t.replace(old_sig, MODEL_SIG, 1)

    old_body = '''    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": _user_content(prompt, image)}],
        temperature=0,
        # 关掉"思考"：实测不关这一步会想 1 万 token、耗时 100 秒（回答本身只要 20 秒）
        extra_body={"thinking": {"type": "disabled"}},
    )'''
    assert old_body in t, "_chat_json 主体锚点没找到"
    t = t.replace(old_body, MODEL_BODY, 1)

    # 3) react 里先问她，再按她的决定走
    old_prev = '''            prompt = build_prompt(
                _task_for_prompt,'''
    new_prev = '''            prompt = build_prompt(
                _task_for_prompt,'''
    # 在循环之前插入 gate（只做一次）
    anchor2 = '''        for step in range(steps):'''
    gate_call = '''        # 让她自己决定这一轮要不要"思考"（只问一次）
        _think, _think_why = self_think_gate(task, image)
        record({"event": "self_think", "think": bool(_think), "why": _think_why})

        for step in range(steps):'''
    assert anchor2 in t, "循环锚点没找到"
    t = t.replace(anchor2, gate_call, 1)

    # 4) 决策调用带上 think
    t = t.replace("decision, actual_tokens = _chat_json(prompt, image)",
                  "decision, actual_tokens = _chat_json(prompt, image, think=_think)", 1)
    t = t.replace('''                        \"image,
                    )''', '''                        \"image,
                        think=_think,
                    )''', 1)

    # 5) 说话那一步也尊重她的决定
    t = t.replace("final_answer, turn_id=turn_id, on_event=record, image=image",
                  "final_answer, turn_id=turn_id, on_event=record, image=image, think=_think", 1)
    t = t.replace("task, observations, history, None, turn_id=turn_id, on_event=record, image=image",
                  "task, observations, history, None, turn_id=turn_id, on_event=record, image=image, think=_think", 1)

    # 6) generate_xilian_reply 支持 think
    t = t.replace("def generate_xilian_reply(task, observations, history, draft_answer=None, turn_id=None, on_event=None, image=None):",
                  "def generate_xilian_reply(task, observations, history, draft_answer=None, turn_id=None, on_event=None, image=None, think=False):", 1)
    t = t.replace('''            stream=True,
            extra_body={"thinking": {"type": "disabled"}},
        )''', '''            stream=True,
            extra_body={} if think else {"thinking": {"type": "disabled"}},
        )''', 1)

    FILE.write_text(t, encoding="utf-8")
    print("   已接入：她自己决定要不要思考")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
