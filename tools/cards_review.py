"""把 54 张 fact_ 卡导成一张表，方便逐条重判。

用法
    python tools/cards_review.py            # 打印摘要
    python tools/cards_review.py --write    # 写 docs/卡片重判.xlsx
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

SRC = ROOT / "docs" / "她的卡片总览.md"
OUT = ROOT / "docs" / "卡片重判.xlsx"


def parse_cards() -> list[dict]:
    text = SRC.read_text(encoding="utf-8")
    blocks = re.split(r"^####\s+`(fact_[^`]+)`\s*$", text, flags=re.M)
    cards = []
    for i in range(1, len(blocks) - 1, 2):
        fid = blocks[i].strip()
        body = blocks[i + 1].strip()
        body = re.sub(r"\n{3,}", "\n\n", body)
        cards.append({"id": fid, "body": body})
    return cards


def main() -> int:
    cards = parse_cards()
    print(f"   找到 {len(cards)} 张 fact_ 卡")
    total = sum(len(c["body"]) for c in cards)
    print(f"   正文合计 {total} 字，平均 {total // max(1, len(cards))} 字")
    if "--write" not in sys.argv:
        print("   （加 --write 生成 xlsx）")
        return 0

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "卡片重判"
    heads = ["#", "编号", "内容", "判断（留/改/删）", "改法 / 备注"]
    ws.append(heads)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="FFE6F0")
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for n, c in enumerate(cards, 1):
        ws.append([n, c["id"], c["body"], "", ""])

    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 92
    ws.column_dimensions["D"].width = 16
    ws.column_dimensions["E"].width = 34
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"

    note = wb.create_sheet("怎么用")
    for line in (
        ["怎么重判这 54 张卡", ""],
        ["1. 在「判断」列填 留 / 改 / 删（也可以直接留空 = 待定）"],
        ["2. 填「改」或「删」的，在「改法 / 备注」里写要换成什么"],
        ["3. 改完把文件发我，我按表动 docs/她的卡片总览.md 并重新灌库"],
        [""],
        ["注意：改完卡片必须重新灌库（chroma 里的 lore 是这 54 张的投影）"],
        ["另外：这份文件里还有 76 个 recall_ 块，没进 lore —— 重判时不用管它们"],
    ):
        note.append(line)
    note.column_dimensions["A"].width = 80
    for row in note.iter_rows():
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    wb.save(OUT)
    print(f"   已写入 {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
