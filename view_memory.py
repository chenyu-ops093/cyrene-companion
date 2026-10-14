"""查看长期记忆（只读脚本，不会修改向量库）。"""

from __future__ import annotations

import config


def main() -> None:
    import chromadb

    try:
        client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
        collection = client.get_or_create_collection(name="xilian_memory")
        results = collection.get()
    except Exception as exc:
        print(f"❌ 打开向量库失败：{exc}")
        return

    docs = results.get("documents") or []
    metas = results.get("metadatas") or []
    print(f"📊 当前记忆库里共有 {len(docs)} 条记忆\n")
    print("=" * 40)

    for i, doc in enumerate(docs):
        ts = (metas[i] or {}).get("ts") if i < len(metas) else None
        print(f"【记忆 {i + 1}】{f'（{ts}）' if ts else ''}")
        print(doc)
        print("-" * 20)

    if not docs:
        print("\n💡 这里是空的，说明还没有对话被写进长期记忆。")

    try:
        lore = client.get_or_create_collection(name="xilian_lore")
        print(f"\n📚 故事设定共 {lore.count()} 段")
    except Exception:
        pass


if __name__ == "__main__":
    main()
