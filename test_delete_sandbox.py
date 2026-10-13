import chromadb

def test_delete_safely():
    print("🛡️ 开启隔离测试沙盒...")
    
    # 1. 连接到一个完全不同的数据库文件夹 (测试沙盒)
    test_client = chromadb.PersistentClient(path="./test_sandbox_db")
    test_collection = test_client.get_or_create_collection(name="sandbox_memory")
    
    # 2. 存入几条假记忆
    test_collection.add(
        documents=["测试记忆1：伙伴喜欢粉色", "测试记忆2：伙伴喜欢蓝色"],
        ids=["mem_1", "mem_2"]
    )
    print(f"📊 写入后，沙盒记忆数量: {test_collection.count()}")
    
    # 3. 模拟高危操作：删除 "mem_2"
    print("🗑️ 模拟执行删除操作...")
    test_collection.delete(ids=["mem_2"])
    
    # 4. 检查结果
    current_count = test_collection.count()
    print(f"📊 删除后，沙盒记忆数量: {current_count}")
    
    if current_count == 1:
        print("✅ 测试成功！删除逻辑正常，且完全不会影响真实的 chroma_db！")
    else:
        print("❌ 测试失败，删除逻辑有误。")
    
    # 5. 清理沙盒环境（可选）
    # 如果你的 chromadb 版本支持，可以完全删掉这个测试库
    test_client.delete_collection("sandbox_memory")
    print("🧹 沙盒已销毁，战斗结束。")

if __name__ == "__main__":
    test_delete_safely()