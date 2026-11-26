"""把她"是谁"这部分全部抖出来，供逐节检查。

为什么
    人设散在十几个地方：身份卡、语气卡、原则、语域、口癖禁区、名字、彩蛋、
    lore 卡、抽屉里的旧台词……想改一处，得先知道它从哪来。
    这个脚本把这些**实际生效的文字**按层拼成一份文档，带编号，方便指着改。

用法
    python tools/persona_dump.py           # 打印摘要
    python tools/persona_dump.py --write   # 写 docs/人设全景.md
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

OUT = ROOT / "docs" / "人设全景.md"


def _read(rel: str) -> str:
    p = ROOT / rel
    return p.read_text(encoding="utf-8") if p.is_file() else ""


def _block(title: str, body: str, note: str = "") -> list[str]:
    out = [f"## {title}", ""]
    if note:
        out += [f"> {note}", ""]
    out += ["```text", body.rstrip(), "```", ""]
    return out


def main() -> int:
    write = "--write" in sys.argv
    lines: list[str] = []
    add = lines.extend

    add([
        "# 她是谁 · 人设全景",
        "",
        f"> {datetime.now().strftime('%Y-%m-%d %H:%M')} 生成。**只收「她是谁」的部分，不含机器人结构**。",
        "> 每一节都能对应到具体文件；改的时候指着编号说就行。",
        "",
        "## 目录",
        "",
        "1. 身份卡（每轮都在）",
        "2. 讲述模式（聊到她的故事时）",
        "2b. 自我揭示（只被问到时说一次）",
        "3. 语气卡（style.md 全文）",
        "4. 核心原则（principles_core.txt）",
        "5. 语域两档（日常 / 剧情）",
        "6. 口癖禁区与节奏（每轮一条「形状」）",
        "7. 名字与彩蛋（一生一次的东西）",
        "8. 本体论（呼唤→应答）",
        "9. lore 卡清单（她记得的设定，77 张）",
        "10. 抽屉里的旧台词（她自己说过的话）",
        "11. 官方的她（原台词 / 语料，只当标尺）",
        "",
    ])

    # 1 身份卡
    try:
        import her_ontology as ho

        add(_block("1. 身份卡（每轮都在 · her_ontology.SHORT）", ho.SHORT))
    except Exception as exc:
        add([f"（读不到 her_ontology：{exc}）", ""])

    # 2 讲述模式
    try:
        import her_ontology as ho2

        add(_block("2. 讲述模式（her_ontology.STORY）", ho2.STORY, "真的讲了才会烧掉，一人一次"))
    except Exception:
        pass

    # 2b 自我揭示
    try:
        import her_ontology as ho3

        add(_block("2b. 自我揭示（her_ontology.SELF_REVEAL）", ho3.SELF_REVEAL, "只在被问到时说一次；不进日常"))
    except Exception:
        pass

    # 3 语气卡
    add(_block("3. 语气卡（style.md 全文）", _read("style.md"), "这是她「说话的分寸」，最重要的一层"))

    # 4 原则
    add(_block("4. 核心原则（principles_core.txt）", _read("principles_core.txt"), "泛用规则，含少量结构约定"))

    # 5 语域
    try:
        import context_builder as cb

        src = (ROOT / "context_builder.py").read_text(encoding="utf-8")
        i = src.find("【现在的语域：剧情】")
        j = src.find("</register>", src.find("【现在的语域：日常】"))
        seg = src[max(0, i - 200) : j + 40]
        add(_block("5. 语域两档（context_builder 里的 register_block）", seg, "日常 / 剧情；问句那档已单独记录在 docs/语域读数.md"))
    except Exception:
        pass

    # 6 口癖禁区
    try:
        import shape

        body = "\n".join(f"- {s}" for s in shape.SHAPES)
        add(_block("6. 每轮一条「形状」（shape.py · 伪随机，最近不重复）", body))
    except Exception:
        pass

    # 7 名字与彩蛋
    try:
        nm = json.loads((ROOT / "her_own_name.json").read_text(encoding="utf-8"))
        add(_block("7. 名字与彩蛋", json.dumps(nm, ensure_ascii=False, indent=2)))
    except Exception:
        pass
    try:
        import her_gift_line as gl

        add(_block("7b. 那句一生一次的话（her_gift_line.LINE）", gl.LINE))
    except Exception:
        pass

    # 8 本体论
    add(_block("8. 本体论（docs/本体论.md）", _read("docs/本体论.md"), "呼唤→应答；承接 vs 亲历"))

    # 9 lore 清单
    try:
        import re

        t = _read("docs/她的卡片总览.md")
        titles = re.findall(r"^#### `(fact_[^`]+)`", t, re.M)
        add(["## 9. lore 卡清单", "", f"> `docs/她的卡片总览.md` 里 {len(titles)} 张；正文见文件，这里只列编号。", ""])
        add([f"- {x}" for x in titles[:80]])
        add([""])
    except Exception:
        pass

    # 10 抽屉
    try:
        d = json.loads(_read("heavy_lines.json") or "{}")
        items = d.get("items") if isinstance(d, dict) else d
        add(["## 10. 抽屉里的旧台词（heavy_lines.json）", "", f"> 共 {len(items)} 条她说过的话；抽到时她会「想起来」。", "", "最近的 12 条：", ""])
        for it in items[-12:]:
            add([f"- {str(it.get('text'))[:80]}"])
        add([""])
    except Exception:
        pass

    # 11 官方语料
    add([
        "## 11. 官方的她（只当标尺）",
        "",
        "| 文件 | 用途 |",
        "|---|---|",
        "| `docs/corpus/哀丽秘榭_日常对话.md` | 日常语域标尺（25 条 / 32 句） |",
        "| `docs/corpus/夜间车厢/第一~三日.md` | 告别语域标尺（不喂给她） |",
        "| `lore_lines.md` | 原台词库（她自己说过的话） |",
        "| `docs/语域读数.md` | 她的输出 vs 官方语料的四项对比 |",
        "",
    ])

    text = "\n".join(lines)
    print(f"   生成 {len(text)} 字，{text.count(chr(10))} 行")
    if write:
        OUT.write_text(text, encoding="utf-8")
        print(f"   已写入 {OUT}")
    else:
        print("   （加 --write 才会写文件）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
