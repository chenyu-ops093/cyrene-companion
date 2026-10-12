import chromadb

# 连接到你的本地记忆库
client = chromadb.PersistentClient(path="./chroma_db")
collection = client.get_or_create_collection(name="xilian_memory")

# 获取里面所有的记忆
results = collection.get()

print(f"📊 当前记忆库里共有 {len(results['documents'])} 条记忆\n")
print("=" * 40)

# 逐条打印出来
for i, doc in enumerate(results['documents']):
    print(f"【记忆 {i+1}】")
    print(doc)
    print("-" * 20)

print("\n💡 如果这里是空的，说明你的记忆根本没有存进向量库！")