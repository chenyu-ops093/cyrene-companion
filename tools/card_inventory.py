"""卡片清单：她脑子里到底有哪些"卡"，各多少字、从哪个文件来。

为什么要有
    "这张卡要改"——得先能指着说。lore 77 条散在几个文件里，没有清单就只能靠记忆。

用法
    python tools/card_inventory.py          # 打印摘要
    python tools/card_inventory.py --write  # 同时写 docs/卡片清单.md
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

SOURCES = (
    ("她的卡片总览.md", "docs/她的卡片总览.md", "（设定总表，人工维护）"),
    ("故事复述_已校对.md", "docs/故事复述_已校对.md", "（剧情复述）"),
    ("lore_canon.md", "lore_canon.md", "（设定正典）"),
    ("xilian_lore.txt", "xilian_lore.txt", "（lore 文本）"),
    ("lore_self.txt", "lore_self.txt", "（她怎么谈自己）"),
    ("lore_opinions.md", "lore_opinions.md", "（立场卡）"),
)


def _title(doc: str) -> str:
    m = re.search(r"【([^】]{2,20})】", str(doc))
    if m:
        return m.group(1)
    first = str(doc).split("\n")[0].strip()
    return first[:24] or "（无标题）"


def _collect(name: str, col) -> list[tuple[str, int]]:
    try:
        got = col.get(limit=500, include=["documents"])
        docs = got.get("documents") or []
    except Exception:
        return []
    out = []
    for d in docs:
        out.append((_title(d), len(str(d))))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    from memory_rag import rag

    groups = (
        ("lore（设定/剧情）", _collect("lore", rag.lore_collection)),
        ("opinion（立场卡）", _collect("opinion", rag.opinion_collection)),
        ("lines（她的台词）", _collect("lines", rag.lines_collection)),
        ("book（读书笔记）", _collect("book", rag.book_collection)),
    )

    lines = [f"# 卡片清单", "", f"> {datetime.now().strftime('%Y-%m-%d %H:%M')} 生成", ""]

    lines += ["## 一、源文件", "", "| 文件 | 改于 | 说明 |", "|---|---|---|"]
    for label, rel, note in SOURCES:
        p = ROOT / rel
        when = datetime.fromtimestamp(p.stat().st_mtime).strftime("%m-%d %H:%M") if p.is_file() else "（无）"
        lines.append(f"| `{rel}` | {when} | {note} |")

    lines += ["", "## 二、灌进向量库的内容", ""]
    for label, rows in groups:
        if not rows:
            continue
        lines.append(f"### {label} · {len(rows)} 条")
        lines.append("")
        lines.append("| # | 标题 | 字数 |")
        lines.append("|---|---|---|")
        for i, (title, n) in enumerate(rows, 1):
            lines.append(f"| {i} | {title} | {n} |")
        lines.append("")

    total = sum(len(r) for _, r in groups)
    lines += [f"合计 **{total}** 条。", "", "> 要改哪张，报『组 + 标题』就行。", ""]
    text = "\n".join(lines)

    print(f"   lore {len(groups[0][1])} · opinion {len(groups[1][1])} · lines {len(groups[2][1])} · book {len(groups[3][1])}")
    if args.write:
        out = ROOT / "docs" / "卡片清单.md"
        out.write_text(text, encoding="utf-8")
        print(f"   已写入 {out}")
    else:
        print("   （加 --write 才会写文件）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
