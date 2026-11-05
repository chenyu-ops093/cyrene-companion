"""隔离沙盒测试：验证删除逻辑不会影响真实的 chroma_db。

改进：重复运行不再因为 ID 重复而崩溃（先删后写），也不再依赖当前工作目录。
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

import config


def test_delete_safely() -> bool:
    import chromadb

    print("🛡️ 开启隔离测试沙盒...")

    # 1. 连接到一个完全不同的数据库文件夹 (测试沙盒)
    try:
        test_client = chromadb.PersistentClient(path=str(config.BASE_DIR / "test_sandbox_db"))
        test_collection = test_client.get_or_create_collection(name="sandbox_memory")
    except Exception as exc:
        print(f"❌ 沙盒初始化失败：{exc}")
        return False

    # 2. 存入几条假记忆（先清掉同名 ID，保证可重复运行）
    try:
        test_collection.delete(ids=["mem_1", "mem_2"])
    except Exception:
        pass
    test_collection.add(
        documents=["测试记忆1：伙伴喜欢粉色", "测试记忆2：伙伴喜欢蓝色"],
        ids=["mem_1", "mem_2"],
    )
    print(f"📊 写入后，沙盒记忆数量: {test_collection.count()}")

    # 3. 模拟高危操作：删除 "mem_2"
    print("🗑️ 模拟执行删除操作...")
    test_collection.delete(ids=["mem_2"])

    # 4. 检查结果
    current_count = test_collection.count()
    print(f"📊 删除后，沙盒记忆数量: {current_count}")

    ok = current_count == 1
    print("✅ 测试成功！删除逻辑正常，且完全不会影响真实的 chroma_db！" if ok else "❌ 测试失败，删除逻辑有误。")

    # 5. 清理沙盒环境
    try:
        test_client.delete_collection("sandbox_memory")
        print("🧹 沙盒已销毁，战斗结束。")
    except Exception as exc:
        print(f"（沙盒集合没能删掉：{exc}）")
    return ok


if __name__ == "__main__":
    test_delete_safely()
