"""核对 docs/她的取舍原则_v1.md 里每条「依据」是否真能在材料里找到。

用法：python check_principles.py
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

BASE = Path(__file__).resolve().parents[2]


def corpus() -> str:
    text = ""
    for name in ("lore_lines.md", "lore_canon.md", "lore_opinions.md", "lore_self.txt"):
        path = BASE / name
        if path.is_file():
            text += path.read_text(encoding="utf-8")
    try:
        import chromadb

        import config
        from zh_embedding import ZhEmbeddingFunction

        client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
        for name in ("xilian_recollection", "xilian_lore"):
            col = client.get_or_create_collection(
                name=name, embedding_function=ZhEmbeddingFunction()
            )
            got = col.get(include=["documents"])
            text += "\n".join(str(d or "") for d in (got.get("documents") or []))
    except Exception as exc:
        print("   （向量库读取失败，只用文件核对）", exc)
    return text


def norm(s: str) -> str:
    return re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", s)


def main() -> int:
    big = norm(corpus())
    doc = (BASE / "docs" / "她的取舍原则_v1.md").read_text(encoding="utf-8")
    blocks = []
    for chunk in re.split(r"(?m)^### ", doc)[1:]:
        first, _, body = chunk.partition("\n")
        m = re.match(r"(\d+)\. 原则：(.+)", first.strip())
        if m:
            blocks.append((m.group(1), m.group(2).strip(), body))
    ok, bad = 0, []
    for num, title, body in blocks:
        m = re.search(r"依据：「(.+?)」", body)
        quote = norm(m.group(1)) if m else ""
        best = 0
        for size in (16, 14, 12, 10, 8):
            found = False
            for start in range(0, max(1, len(quote) - size + 1)):
                piece = quote[start : start + size]
                if piece and piece in big:
                    found = True
                    break
            if found:
                best = size
                break
        if best >= 10:
            ok += 1
        else:
            bad.append((num, title, m.group(1) if m else ""))

    print(f"   引用可验证：{ok} 条")
    if bad:
        print(f"   待补出处：{len(bad)} 条")
        for num, title, quote in bad:
            print(f"     {num}. {title[:22]} | {quote[:36]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
