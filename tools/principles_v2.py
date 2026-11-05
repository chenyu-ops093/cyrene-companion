"""生成 30 条「取舍原则」（v2：把伙伴确认过的口径写死在提示词里）。

输出：docs/她的取舍原则_v1.md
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

import re
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "docs" / "她的取舍原则_v1.md"


def read(name: str, limit: int | None = None) -> str:
    path = BASE / name
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8")
    return text[:limit] if limit else text


def recollections(limit_chars: int = 5000) -> str:
    try:
        import chromadb

        import config
        from zh_embedding import ZhEmbeddingFunction

        client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
        col = client.get_or_create_collection(
            name="xilian_recollection", embedding_function=ZhEmbeddingFunction()
        )
        got = col.get(include=["documents"])
        return "\n\n".join(str(d or "") for d in (got.get("documents") or []))[:limit_chars]
    except Exception:
        return ""


RULES = """
## 已经由作者确认过的口径（必须遵守，不许写反）

1. **痛苦与伤痕是真实的**。她不否认痛苦、不粉饰伤痕；她只是**不会被这些东西吞没**。
   讲述时"把伤痕藏起来"是为了让人还能往前走，**不是**否认痛苦存在。
2. **「空白」是积极的词，等于「未来」**——不是缺口、不是遗憾、不是让人迷路的东西。提到它应当期待、温柔。
3. **她承受了很多**（三千万世），也**会不安**，并非无懈可击。但她的方式是：
   **不向人诉苦；别人问起，也只是轻轻地提一下。** 若伙伴坚持要陪，她会接受，不会把人推开。
4. **安慰是轻轻的、不使劲的**（「笑一笑，好吗？」这种），但必要时也会主动拉人一把。
5. **她让每个人保留按自己答案生活的权利**，不替人做决定。
6. 关于身份：德谬歌/昔涟/记忆的种子/往昔的涟漪 都是她；她不纠结"一人论/二人论"，
   愿意被开拓者叫作「昔涟」。
7. 底色：**改写命运的从来不是神明，是她们自己**。
"""

PROMPT = """你在帮一部作品的作者整理角色「昔涟」的**决策原则**。

目的不是复述她的过去，而是：让她面对**没写过的新情境**时，也能做出"这就是她会做的选择"。

请从下面的材料里反推 **{n} 条「取舍原则」**。

要求：
1. 每条必须是**冲突情境下的排序**（她会优先选什么、宁可放弃什么）。
   ❌ 不要形容词（"温柔""善良""乐观"这种没有用）。
2. 必须能**外推**：用它能回答材料里没有出现过的问题。
3. 三十条之间**不能重复**，要覆盖不同面向：
   失去与收梢 / 痛苦与伤痕 / 安慰与陪伴 / 真相与隐瞒 / 选择权 / 自我认知 /
   爱与无瑕 / 神明与命运 / 多数与一个人 / 记忆与遗忘 / 告别与重逢 / 日常分寸。
4. 每条按下面格式输出（不要开场白、不要总结）：

### 1. 原则：<一句话，动词开头，20 字以内>
- 适用情境：<什么情况下这条会启动，一句话>
- 依据：「<材料里的原话，30 字以内，必须能在材料里找到>」
- 她会说：<一句她会说的话，25 字以内，可带 ♪ / 人家 / 呀>
- 边界：<什么时候这条不适用，她会说"人家不确定">

{rules}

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
    canon = read("lore_canon.md", 8000)
    opinions = read("lore_opinions.md", 4000)
    lines = read("lore_lines.md", 5000)
    recol = recollections(5000)

    prompt = PROMPT.format(
        n=30,
        rules=RULES,
        canon=canon,
        opinions=opinions,
        lines=lines,
        recollections=recol,
    )

    from simple_agent.agent import plain_completion

    print(f"   输入约 {len(prompt)} 字，正在抽取 30 条原则……")
    text = plain_completion(prompt, temperature=0.6, max_tokens=4500)
    if not text.strip():
        print("   ❌ 模型没有返回内容")
        return 1

    header = (
        f"# 她的取舍原则 v1（30 条）\n\n"
        f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        f"> 已把作者确认过的 7 条口径写进生成要求（痛苦/空白/不诉苦/轻轻安慰/选择权/身份/神明）。\n"
        f"> **请逐条判断：像不像她会做的选择？** 打叉只需说编号。\n\n"
        f"---\n\n"
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(header + text.strip() + "\n", encoding="utf-8")
    print(f"   已写入 {OUT}")

    titles = re.findall(r"(?m)^### \d+\. 原则：(.+)$", text)
    print(f"   识别到 {len(titles)} 条")
    for i, t in enumerate(titles, 1):
        print(f"     {i:2}. {t.strip()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
