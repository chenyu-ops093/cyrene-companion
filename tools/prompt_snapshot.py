"""整合一份完整 prompt 快照：整份原文 + 按行首标签分块统计。

用法
    python tools/prompt_snapshot.py                 # 写到 docs/prompt_快照.md
    python tools/prompt_snapshot.py "今天有点累"

为什么按"行首 <tag>"切
    prompt 正文里会引用标签名（"按 <long_term_memory> 来答"），用正则找标签会把括号配对弄乱。
    实际的块都是单独一行 `\n<tag>\n`，只认行首就能切干净。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
while BASE != BASE.parent and not (BASE / "config.py").exists():
    BASE = BASE.parent
sys.path.insert(0, str(BASE))

import context_builder as cb  # noqa: E402

TASK = sys.argv[1] if len(sys.argv) > 1 else "今天有点累"
OUT = BASE / "docs" / "prompt_快照.md"

HISTORY = [
    {"role": "user", "content": "今天下班本来想出去走走，结果回家就瘫床上了。"},
    {"role": "assistant", "content": "说想出去走走，结果被床先收留了呀♪"},
    {"role": "user", "content": "最近总觉得自己停滞不前，别人都在往前走。"},
    {"role": "assistant", "content": "那人家就陪你在这儿多站一会儿吧，站着也不丢人呀。"},
]

LINE_TAG = re.compile(r"^<([a-z_][a-z0-9_]*)>$", re.M)


def main() -> int:
    from simple_agent.agent import style_card

    prompt = cb.ContextBuilder().build(
        task=TASK,
        history=HISTORY,
        observations=[],
        tool_desc="- calculate：算数\n- get_weather：查天气",
        session_id="snapshot-1",
        owner="local",
        style=style_card(),
    )

    total = len(prompt)
    starts = [(m.start(), m.group(1)) for m in LINE_TAG.finditer(prompt)]
    blocks = []
    for i, (pos, tag) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else total
        blocks.append((tag, prompt[pos:end]))
    if starts and starts[0][0] > 0:
        blocks.insert(0, ("(开场：system + 说话规矩)", prompt[: starts[0][0]]))

    lines = [
        "# 她这一轮收到的完整 prompt",
        "",
        f"- 场景：`{TASK}`",
        f"- 总长度：**{total}** 字符",
        f"- 分块：{len(blocks)} 个",
        "",
        "## 一、分块概览（按大小排）",
        "",
        "| 块 | 字数 | 占比 |",
        "|---|---|---|",
    ]
    for tag, body in sorted(blocks, key=lambda b: -len(b[1])):
        lines.append(f"| `{tag}` | {len(body)} | {len(body) / max(1, total) * 100:.1f}% |")

    lines += ["", "## 二、完整原文（就是发给模型的全部内容）", "", "```text", prompt.strip(), "```", ""]

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"   写到 {OUT}（{OUT.stat().st_size // 1024} KB）")
    print(f"   总长 {total} 字，{len(blocks)} 块")
    for tag, body in sorted(blocks, key=lambda b: -len(b[1]))[:12]:
        print(f"      {tag:26s} {len(body):6d} 字")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
