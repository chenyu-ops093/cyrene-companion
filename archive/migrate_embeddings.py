"""把已有的三个向量库用中文 embedding 重算一遍（一次性迁移）。

为什么：原来 chromadb 默认用英文 MiniLM，中文语义检索很差。
迁移方式：读出每个集合的文档 → 删除集合 → 用中文 embedding 重建 → 写回（保留原 id 与 metadata）。

用法：
    python migrate_embeddings.py          # 正式迁移
    python migrate_embeddings.py --check  # 只看现状，不动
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

import config
import chromadb

from zh_embedding import ZhEmbeddingFunction

COLLECTIONS = ("xilian_memory", "xilian_lore", "xilian_recollection")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    ef = ZhEmbeddingFunction()
    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))

    existing = {c.name for c in client.list_collections()}
    print(f"   现有集合: {sorted(existing)}")

    for name in COLLECTIONS:
        if name not in existing:
            print(f"   {name}: 不存在，跳过")
            continue

        old = client.get_collection(name=name)
        data = old.get()
        ids = data.get("ids") or []
        docs = data.get("documents") or []
        metas = data.get("metadatas") or []
        print(f"   {name}: {len(ids)} 条")

        if args.check:
            continue
        if not ids:
            print(f"      （空集合，直接重建）")
            client.delete_collection(name=name)
            client.get_or_create_collection(name=name, embedding_function=ef)
            continue

        client.delete_collection(name=name)
        new = client.get_or_create_collection(name=name, embedding_function=ef)
        # 分批写入，避免一次性太大
        batch = 64
        for start in range(0, len(ids), batch):
            chunk_ids = ids[start:start + batch]
            chunk_docs = docs[start:start + batch]
            chunk_metas = [m or {} for m in metas[start:start + batch]]
            new.add(ids=chunk_ids, documents=chunk_docs, metadatas=chunk_metas)
            print(f"      写入 {start + len(chunk_ids)}/{len(ids)}")
        print(f"      完成：{new.count()} 条")

    print("   迁移结束" if not args.check else "   （--check：未做修改）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
