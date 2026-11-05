"""从她已有的材料里反推「取舍原则」草案，供伙伴逐条审阅。

用法：
    python principles_draft.py            # 抽 10 条
    python principles_draft.py --n 6      # 抽 6 条

输出：
    docs/她的取舍原则_候选.md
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

import argparse
import re
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "docs" / "她的取舍原则_候选.md"


def read(name: str, limit: int | None = None) -> str:
    path = BASE / name
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8")
    return text[:limit] if limit else text


def recollections(limit_chars: int = 6000) -> str:
    try:
        import chromadb

        import config
        from zh_embedding import ZhEmbeddingFunction

        client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
        col = client.get_or_create_collection(
            name="xilian_recollection", embedding_function=ZhEmbeddingFunction()
        )
        got = col.get(include=["documents"])
        docs = [str(d or "") for d in (got.get("documents") or [])]
        text = "\n\n".join(docs)
        return text[:limit_chars]
    except Exception:
        return ""


PROMPT = """你在帮一部作品的粉丝整理角色「昔涟」的**决策原则**——目的不是复述她的过去，而是让她面对**没写过的新情境**时，也能做出「这就是她会做的选择」。

下面是她的材料（设定卡、她的立场、她的原台词摘录、她的回忆碎片）。
请从中反推出 **{n} 条「取舍原则」**。

要求：
1. 每条原则必须是**冲突情境下的排序**（她会优先选什么、宁可放弃什么），
   不要写形容词（不要"温柔""善良""乐观"这种没用的）。
2. 必须能**外推**：用它能回答材料里没出现的问题。
3. 每条都要给出：
   - **原则**：一句话，动词开头（例如"宁可自己疼，也不让谁被抹去"）
   - **适用情境**：什么情况下这条会启动
   - **依据**：引用材料里的原话（带引号，最长 40 字）
   - **她会怎么说**：一句符合她语气的话（不超过 30 字，可带 ♪ / 人家）
   - **边界**：什么时候这条**不适用**（她应该说"人家不确定"的情形）
4. 十条之间不要重复，尽量覆盖不同面向：她如何对待失去、如何对待真相、如何对待
   别人的痛苦、如何看待自己、如何取舍"多数人 vs 一个人"、如何面对无解的事。

严格按下面的格式输出（不要开场白、不要总结）：

### 1. 原则：……
- 适用情境：……
- 依据：「……」
- 她会说：……
- 边界：……

（继续到第 {n} 条）

---

## 材料

### 设定卡
{canon}

### 她的立场
{opinions}

### 她的原台词（摘录）
{lines}

### 她的回忆碎片
{recollections}
"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=10)
    parser.add_argument("--existing", default="", help="已有的原则文件（避免重复）")
    parser.add_argument("--out", default="docs/她的取舍原则_候选.md")
    args = parser.parse_args()

    canon = read("lore_canon.md", 9000)
    opinions = read("lore_opinions.md", 5000)
    lines = read("lore_lines.md", 6000)
    recol = recollections(6000)

    existing_block = ""
    if args.existing and Path(args.existing).is_file():
        ex = Path(args.existing).read_text(encoding="utf-8")
        titles = re.findall(r"(?m)^###\\s*\\d+\\.\\s*原则：(.+)$", ex)
        if titles:
            existing_block = (
                "\\n\\n### 已经写好的原则（**不要重复**，请补充新的面向）\\n"
                + "\\n".join(f"- {x.strip()}" for x in titles)
                + "\\n"
            )

    prompt = PROMPT.format(
        n=args.n, canon=canon, opinions=opinions, lines=lines, recollections=recol
    ) + existing_block

    from simple_agent.agent import plain_completion

    print(f"   输入约 {len(prompt)} 字，正在抽取 {args.n} 条原则……")
    text = plain_completion(prompt, temperature=0.6, max_tokens=2600)
    if not text.strip():
        print("   ❌ 模型没有返回内容（可能超时或余额不足）")
        return 1

    header = (
        f"# 她的取舍原则（候选 {args.n} 条）\n\n"
        f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        f"> 来源：从她现有的设定卡、立场、原台词、回忆碎片里反推。\n"
        f"> **请逐条判断：像不像她会做的选择？** 打叉的告诉我理由，我据此调整。\n\n"
        f"---\n\n"
    )
    out_path = BASE / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(header + text.strip() + "\n", encoding="utf-8")
    print(f"   已写入 {out_path}")
    blocks = re.findall(r"###\s*\d+\.\s*原则：(.+)", text)
    print(f"   识别到 {len(blocks)} 条：")
    for b in blocks:
        print(f"     · {b.strip()[:50]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
