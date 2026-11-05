"""把 `lore_lines.md`（原台词）入库。

和别的库不同：**台词不改写**，整段按场景存，供她按原话讲。
用法：python ingest_lines.py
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

import hashlib

import config

COLLECTION = "xilian_lines"


def split_sections(text: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    title = ""
    lines: list[str] = []
    seen = False

    def flush() -> None:
        body = "\n".join(lines).strip()
        if title and body:
            sections.append((title, body))

    for line in text.splitlines():
        if line.startswith("## "):
            flush()
            title = line[3:].strip()
            lines = []
            seen = True
        elif line.startswith("# ") or line.startswith(">"):
            continue
        elif not seen:
            continue
        else:
            lines.append(line)
    flush()
    return sections


def main() -> int:
    import chromadb

    from zh_embedding import ZhEmbeddingFunction

    source = config.BASE_DIR / "lore_lines.md"
    content = config.read_text(source, "")
    if not content.strip():
        print(f"❌ 没有读到 {source.name}")
        return 1

    sections = split_sections(content)
    if not sections:
        print("❌ 没有 `## ` 段落")
        return 1

    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    col = client.get_or_create_collection(name=COLLECTION, embedding_function=ZhEmbeddingFunction())

    ids, docs, metas = [], [], []
    for title, body in sections:
        doc = f"【{title}】\n{body}"
        digest = hashlib.sha1(doc.encode("utf-8")).hexdigest()[:12]
        ids.append(f"line_{digest}")
        docs.append(doc)
        metas.append({"type": "line", "scene": title})

    col.upsert(ids=ids, documents=docs, metadatas=metas)
    print(f"✅ 存入 {len(ids)} 段台词（当前共 {col.count()} 条）")
    for title, body in sections:
        count = body.count("「")
        print(f"   · {title}（{count} 句）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
