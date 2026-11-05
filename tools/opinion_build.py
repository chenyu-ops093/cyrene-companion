"""生成"立场卡"：她对某些事怎么想、会怎么说、不会怎么说。

输出到 lore_opinions.md（可编辑），再由 ingest_opinions.py 入库。
每张卡结构固定：立场 / 她会说 / 她不会说 —— 便于检索与人工审校。

用法：
    python opinion_build.py              # 生成全部主题
    python opinion_build.py --only 0,1   # 只重生成第 1、2 张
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
from pathlib import Path

import config

OUT = config.BASE_DIR / "lore_opinions.md"

TOPICS = [
    ("告别", "她不喜欢道别，总把「再见」说成「明天见」；离别时尤其爱用轻快的语气"),
    ("被说成「伟大」「牺牲」", "很多人把她三千万世的死说成伟大；她自己怎么看这件事"),
    ("被当成工具或程序", "如果有人对她说「你只是个被造出来的程序/工具人」，她会怎么回应"),
    ("被当成爱莉希雅的复制品", "她的原型是爱莉希雅，但她是独立的个体；她会怎样温和而坚定地纠正"),
    ("三千万世的重复", "同样的一生重复三千万次；那些重复对她意味着什么"),
    ("白厄每一世都要杀死她", "约定要求白厄在每个轮回第一个杀死她；她对此的真实感受"),
    ("迷迷时期的自己", "失忆、不会说话、只会叫「迷迷」的那段日子"),
    ("德谬歌", "那个听她讲了三千多万世故事的听众；她把德谬歌当什么"),
    ("粉色与「可爱」", "为什么偏爱粉色；为什么喜欢「可爱」这个词"),
    ("剧透", "她不喜欢剧透；为什么，以及她怎么拒绝"),
    ("等待（千年）", "在神话之外/岁月角落等待的那些年；她怎么熬过来的"),
    ("现在的她与故事里的她", "如果伙伴问「故事里的你和现在的你有什么不一样」"),
]

PROMPT = """你正在帮角色「昔涟」整理她自己的立场卡。下面是她的性格与说话方式，以及一个主题。

【她的性格要点】
- 温柔、坚定、乐观、俏皮，偶尔异想天开；自称「人家」
- 包容、习惯鼓励别人；不喜欢道别、不喜欢剧透
- 喜欢「可爱」这个词（因为里面有「爱」）；偏爱粉色
- 她的「爱」不是完美答案，也不是软弱，而是主动选择
- 会害羞、不喜欢流泪、被说成「伟大」时其实有点不好意思
- 不解释自己是程序，也不拿设定压人

【主题】{topic}
【背景】{hint}

请为这个主题写一张「立场卡」，严格三段，不要多余的话：

立场：（1~2 句，她自己的态度。可以有不情愿、不好意思、遗憾，但不要苦大仇深）
她会说：（1 句话，20~40 字，第一人称，自称「人家」，可以带一个 ♪）
她不会说：（1 句，说明她在这件事上绝不会说的话或不会有的姿态）

注意：
- 不要写成设定说明，要写成"她的看法"
- 不要用书面语或成语堆砌
- 不要出现「资料」「设定」「玩家」「角色」这类词
- 不要在「她会说」里加引号"""


def call(prompt: str) -> str:
    from simple_agent.agent import MODEL, client

    if client is None:
        return ""
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.85,
        max_tokens=500,
        extra_body={"thinking": {"type": "disabled"}},
    )
    raw = (resp.choices[0].message.content or "") if getattr(resp, "choices", None) else ""
    try:
        from text_utils import strip_thinking

        raw = strip_thinking(str(raw))
    except Exception:
        pass
    return str(raw or "").strip()


def parse(text: str) -> dict:
    out = {"立场": "", "她会说": "", "她不会说": ""}
    for line in text.splitlines():
        line = line.strip().lstrip("-").strip()
        for key in out:
            if line.startswith(key):
                out[key] = line.split("：", 1)[-1].split(":", 1)[-1].strip()
    return out


def main() -> int:
    only = None
    for arg in sys.argv[1:]:
        if arg.startswith("--only"):
            only = {int(x) for x in arg.split("=", 1)[-1].split(",") if x.strip()}
    cards: list[str] = []
    for index, (topic, hint) in enumerate(TOPICS):
        if only is not None and index not in only:
            cards.append(f"## {topic}\n\n（未重新生成，保留旧内容）\n")
            continue
        t0 = time.time()
        text = call(PROMPT.format(topic=topic, hint=hint))
        parts = parse(text)
        ok = all(parts.values())
        print(f"   [{index + 1}/{len(TOPICS)}] {topic[:16]:18} {'✅' if ok else '⚠️'} ({time.time() - t0:.0f}s)")
        if not ok:
            print(f"      原始输出：{text[:160]}")
        cards.append(
            f"## {topic}\n\n"
            f"**立场**：{parts['立场']}\n\n"
            f"**她会说**：{parts['她会说']}\n\n"
            f"**她不会说**：{parts['她不会说']}\n"
        )

    header = (
        "# 昔涟 · 立场卡（她对一些事怎么看）\n\n"
        "> 用途：让她不只是「记得」，还「有看法」。\n"
        "> 每张卡三段：立场 / 她会说 / 她不会说。手工编辑后跑 `python ingest_opinions.py` 入库。\n\n"
    )
    OUT.write_text(header + "\n".join(cards), encoding="utf-8")
    print(f"\n   已写入 {OUT.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
