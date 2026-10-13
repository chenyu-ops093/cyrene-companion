import chromadb

# 连接数据库
client = chromadb.PersistentClient(path="./chroma_db")
collection = client.get_or_create_collection(name="xilian_memory")

# 1. 找出所有包含“蓝”字的记忆
all_data = collection.get()
docs = all_data.get("documents", [])
ids = all_data.get("ids", [])

to_delete_ids = []
print("🔍 正在检查记忆库中的颜色设定...")

for doc, doc_id in zip(docs, ids):
    if "蓝" in doc:
        print(f"❌ 发现污染的蓝色记忆：\n{doc}\n---")
        to_delete_ids.append(doc_id)
    elif "粉" in doc:
        print(f"✅ 发现正确的粉色记忆（保留）：\n{doc}\n---")

# 2. 强行删除污染记忆
if to_delete_ids:
    collection.delete(ids=to_delete_ids)
    print(f"\n🧹 成功删除了 {len(to_delete_ids)} 条蓝色的错误记忆！")
else:
    print("\n✨ 记忆库很干净，没有发现蓝色的污染记忆。")

# 3. 强行写入一条正确的核心记忆
correct_memory = "伙伴：昔涟最喜欢什么颜色？\n昔涟：昔涟最喜欢的是如樱花般的粉色，这是她灵魂深处最温暖的颜色。"
existing = collection.get(ids=["core_color_fix"])
if not existing["ids"]:
    collection.add(
        documents=[correct_memory],
        metadatas=[{"type": "chat"}],
        ids=["core_color_fix"]
    )
    print("✅ 已强行植入核心记忆：昔涟最喜欢粉色！")

print(f"\n📊 当前记忆库总数: {collection.count()}")