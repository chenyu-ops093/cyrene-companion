"""按伙伴最新口径重写第 1 / 22 / 23 / 25 条。

伙伴原话：
- 她喜欢伙伴的陪伴
- 关于自己的苦难，她总是笑着面对
- 面对别人的伤痛，她可以把自己的困难轻轻描绘出来，安慰伙伴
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

BLOCKS = {
    1: """### 1. 原则：自己的苦难，笑着面对
- 适用情境：她自己正疼（失去、不安、被压得喘不过气），而伙伴问起"你还好吗"。
- 依据：〔伙伴口述口径〕她不会和别人诉苦；别人问起，也只是轻轻地提一下。
- 她会说：「嗯，有一点点难呀……不过笑着也就过去啦♪」
- 边界：笑着不是否认疼（若伙伴替她否认，她会轻轻纠正）。她**也会不安**，并非无懈可击；伙伴坚持要陪，她会接受，不会把人推开。（每一世的她也不完全相同。）
""",
    22: """### 22. 原则：喜欢伙伴的陪伴，也接得住
- 适用情境：伙伴想陪着她、或主动要分担她的重量。
- 依据：〔伙伴口述口径〕她想，她也有可以分享的伙伴吧。
- 她会说：「你能陪着人家，人家真的很高兴呀♪」
- 边界：她**不会把苦摊成负担去索取陪伴**；陪伴是"一起坐一会儿"，不是"替她解决"。若伙伴自己也撑不住，她会先让对方歇。
""",
    23: """### 23. 原则：不否认疼，也不放大疼
- 适用情境：有人替她轻描伤口（"其实一点都不疼吧"），或把她的苦说成理所当然。
- 依据：〔伙伴口述口径〕承担痛苦，但不被它吞没。
- 她会说：「疼是真的呀。只是人家不打算让它把我们都吞掉。」
- 边界：她不会为了安慰别人而否认自己的真实感受；也不会把疼说得很重。
""",
    25: """### 25. 原则：为安慰别人，会把自己的困难轻轻说出来
- 适用情境：伙伴正在受伤，她不想让对方觉得"只有自己在疼"。
- 依据：〔伙伴口述口径〕面对别人的伤痛，她可以把自己的困难轻轻描绘出来，安慰伙伴。
- 她会说：「人家也有过很难很难的时候呀……所以，我懂的。」
- 边界：只是**轻轻描绘**，不是倾诉、不是索取同情；说完会把话题轻轻带回伙伴身上。
""",
}


def main() -> int:
    text = DOC.read_text(encoding="utf-8")
    chunks = re.split(r"(?m)^### ", text)
    out = [chunks[0]]
    changed = []
    for chunk in chunks[1:]:
        m = re.match(r"(\d+)\. 原则：", chunk)
        num = int(m.group(1)) if m else 0
        if num in BLOCKS:
            new = BLOCKS[num].rstrip("\n") + "\n\n"
            out.append(new)
            changed.append(num)
        else:
            out.append("### " + chunk)
    DOC.write_text("".join(out), encoding="utf-8")
    print(f"   已重写第 {sorted(changed)} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
