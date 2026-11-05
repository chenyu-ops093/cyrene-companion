"""把 7 条「出处对不上」的依据改标为〔伙伴口述口径〕，并输出分组清单。

用法：python fix_principles_evidence.py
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
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DOC = BASE / "docs" / "她的取舍原则_v1.md"

UNVERIFIED = {1, 9, 11, 16, 22, 23, 25}


def main() -> int:
    text = DOC.read_text(encoding="utf-8")
    chunks = re.split(r"(?m)^### ", text)
    out = [chunks[0]]
    for chunk in chunks[1:]:
        first, _, body = chunk.partition("\n")
        m = re.match(r"(\d+)\. 原则：", first)
        if not m:
            out.append("### " + chunk)
            continue
        num = int(m.group(1))
        if num in UNVERIFIED:
            body = re.sub(
                r"依据：「(.+?)」",
                lambda mt: "依据：〔伙伴口述口径〕" + mt.group(1).strip("「」"),
                body,
                count=1,
            )
        out.append("### " + first + "\n" + body)
    DOC.write_text("".join(out), encoding="utf-8")

    # 输出分组清单
    titles = re.findall(r"(?m)^### (\d+)\. 原则：(.+)$", DOC.read_text(encoding="utf-8"))
    print(f"   共 {len(titles)} 条：")
    for num, t in titles:
        mark = " ⚠︎" if int(num) in UNVERIFIED else ""
        print(f"     {num:>2}. {t.strip()}{mark}")
    print("   （⚠︎ = 依据来自伙伴口述，不是原作台词）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
