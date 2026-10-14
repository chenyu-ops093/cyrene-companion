"""把 xilian_lore.txt 灌进「故事设定」向量库（可重复运行，不会重复插入）。

原来用 collection.add()，第二次运行会因为 ID 重复直接抛异常；
现在用 upsert，重复运行是安全的。
"""

from __future__ import annotations

import config


def ingest_lore() -> int:
    import chromadb

    print("正在把故事存入昔涟的记忆书架...")
    try:
        client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
        # 专属于「故事设定」的集合，与聊天记忆完全隔离
        lore_collection = client.get_or_create_collection(name="xilian_lore")
    except Exception as exc:
        print(f"❌ 打开向量库失败：{exc}")
        return 0

    content = config.read_text(config.BASE_DIR / "xilian_lore.txt", "")
    if not content.strip():
        print("❌ 没有读到 xilian_lore.txt 的内容")
        return 0

    # 按段落切分
    chunks = [p.strip() for p in content.split("\n\n") if p.strip()]
    documents = chunks
    ids = [f"lore_{i}" for i in range(len(chunks))]
    metadatas = [{"type": "lore"} for _ in chunks]

    try:
        lore_collection.upsert(documents=documents, ids=ids, metadatas=metadatas)
    except Exception as exc:
        print(f"❌ 写入失败：{exc}")
        return 0

    print(f"✅ 成功存入 {len(documents)} 段故事设定（当前共 {lore_collection.count()} 段）！")
    return len(documents)


if __name__ == "__main__":
    ingest_lore()
