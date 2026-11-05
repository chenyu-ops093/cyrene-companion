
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
import os
from dotenv import load_dotenv
load_dotenv() # 强行加载 .env

print("1. 开始导入 RAG 模块...")
from memory_rag import rag
print("2. RAG 模块导入成功，准备写入记忆...")

# 用当前的时间做一个唯一的编号，防止因为重复而被直接跳过
import time
unique_id = str(time.time())

try:
    # 手动调用 add_memory
    rag.add_memory(f"伙伴测试_{unique_id}", f"昔涟回复_{unique_id}")
    print("3. add_memory 函数执行完毕！")
except Exception as e:
    print(f"❌ 发生崩溃报错: {e}")

print("4. 检查一下现在数据库里有多少条：")
print(f"📊 当前记忆总数: {rag.collection.count()}")