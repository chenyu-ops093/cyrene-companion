"""沙盒记忆测试：验证「删记忆」不会波及真实记忆库。

原则：**只碰 test_sandbox_db/，一个字节都不往 chroma_db/ 里写。**
这也是它能放进 CI 的原因——离线、不花钱、不污染她的记忆。

    python -m unittest tests.test_sandbox_memory -v
"""
from __future__ import annotations

import pathlib
import sys
import unittest

# ===== 目录调整补丁（2026-11 整理）：本文件原在项目根，现移入子目录 =====
# 作用：找到项目根（有 config.py 的那一层）……
import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
for _x in (_ROOT / "scripts", _ROOT):
    if str(_x) not in _sys.path:
        _sys.path.insert(0, str(_x))
del _sys, _pathlib, _p, _x
# ===== 补丁结束 =====

import config


class SandboxMemoryTest(unittest.TestCase):
    def test_delete_does_not_touch_real_db(self):
        import chromadb

        real_path = pathlib.Path(config.BASE_DIR) / "chroma_db"
        real_before = (
            sum(1 for _ in real_path.rglob("*")) if real_path.exists() else 0
        )

        client = chromadb.PersistentClient(
            path=str(pathlib.Path(config.BASE_DIR) / "test_sandbox_db")
        )
        col = client.get_or_create_collection(name="sandbox_memory")
        try:
            col.delete(ids=["mem_1", "mem_2"])
        except Exception:
            pass
        col.add(
            documents=["测试记忆1：伙伴喜欢粉色", "测试记忆2：伙伴喜欢蓝色"],
            ids=["mem_1", "mem_2"],
        )
        self.assertEqual(col.count(), 2)

        col.delete(ids=["mem_2"])
        self.assertEqual(col.count(), 1, "删除逻辑不对：应该只剩 1 条")

        real_after = (
            sum(1 for _ in real_path.rglob("*")) if real_path.exists() else 0
        )
        self.assertEqual(real_before, real_after, "真实记忆库被动过了")

        try:
            client.delete_collection("sandbox_memory")
        except Exception:
            pass


if __name__ == "__main__":
    unittest.main()
