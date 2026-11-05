"""把 30 条取舍原则从 docs/她的取舍原则_v1.md 收进向量库（xilian_principle）。

用法：
    python ingest_principles.py

说明：
- 独立集合，不碰 xilian_lore / xilian_opinion；
- id 固定为 pri_01..pri_30，重复运行是幂等覆盖。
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
SRC = BASE / "docs" / "她的取舍原则_v1.md"
COLLECTION = "xilian_principle"


def parse(text: str) -> list[dict]:
    items: list[dict] = []
    for chunk in re.split(r"(?m)^### ", text)[1:]:
        first, _, body = chunk.partition("\n")
        m = re.match(r"(\d+)\. 原则：(.+)", first.strip())
        if not m:
            continue
        num = int(m.group(1))
        title = m.group(2).strip()
        fields: dict[str, str] = {}
        for line in body.splitlines():
            fm = re.match(r"- (适用情境|依据|她会说|边界)：(.+)", line.strip())
            if fm:
                fields[fm.group(1)] = fm.group(2).strip()
        items.append({"num": num, "title": title, "fields": fields})
    return items


def to_document(item: dict) -> str:
    f = item["fields"]
    parts = [
        f"【取舍原则】{item['title']}",
        f"适用情境：{f.get('适用情境', '')}",
        f"依据：{f.get('依据', '')}",
        f"她会说：{f.get('她会说', '')}",
        f"边界：{f.get('边界', '')}",
    ]
    return "\n".join(p for p in parts if p.strip().split("：", 1)[-1].strip())


def main() -> int:
    if not SRC.is_file():
        raise SystemExit(f"找不到 {SRC}")

    items = parse(SRC.read_text(encoding="utf-8"))
    if not items:
        raise SystemExit("没有解析到任何原则")

    import chromadb

    import config
    from zh_embedding import ZhEmbeddingFunction

    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    col = client.get_or_create_collection(COLLECTION, embedding_function=ZhEmbeddingFunction())

    ids = [f"pri_{it['num']:02d}" for it in items]
    docs = [to_document(it) for it in items]
    metas = [{"num": it["num"], "title": it["title"]} for it in items]

    # 幂等：先删掉旧的 pri_* 再写入
    existing = col.get(include=[]).get("ids") or []
    stale = [i for i in existing if i.startswith("pri_")]
    if stale:
        col.delete(ids=stale)
    col.add(ids=ids, documents=docs, metadatas=metas)

    print(f"   ✅ 存入 {len(ids)} 条原则 → {COLLECTION}")
    print(f"   当前集合共 {col.count()} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
