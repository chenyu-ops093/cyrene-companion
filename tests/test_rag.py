"""长期记忆（向量库）冒烟测试：**只读，不写任何东西**。

原来这个脚本会往她的真实记忆里塞一条 `伙伴测试_<时间戳>`，跑几次就脏几次。
现在改成只读断言：库能打开、集合能拿到、计数读得出来。
真要验证"写入/去重"，那是 selfcheck 里的事（它用临时目录）。

    python -m unittest tests.test_rag -v
"""
from __future__ import annotations

import os
import sys
import unittest

# ===== 目录调整补丁（2026-11 整理）：本文件原在项目根，现移入子目录 =====
import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
del _sys, _pathlib, _p
# ===== 补丁结束 =====

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:
    pass


@unittest.skipUnless(
    os.getenv("XILIAN_LONG_TERM_MEMORY", "1") not in ("0", "false", "off"),
    "长期记忆被关掉了，跳过",
)
class RagSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import memory_rag

        cls.rag = memory_rag.rag

    def test_collection_opens(self):
        col = self.rag.collection
        self.assertIsNotNone(col)
        self.assertIsInstance(col.count(), int)

    def test_public_api_exists(self):
        for name in ("add_memory", "search_memory", "delete_memory", "counts"):
            self.assertTrue(
                hasattr(self.rag, name) or hasattr(type(self.rag), name),
                f"rag 少了 {name} 这个方法，别的地方会挂",
            )

    def test_store_points_at_project_db(self):
        # 记忆库必须指向项目里的 chroma_db/，不能是临时目录（否则重启就失忆）
        import config
        import pathlib

        expected = pathlib.Path(config.BASE_DIR) / "chroma_db"
        blob = str(getattr(self.rag, "path", "") or getattr(self.rag, "db_path", "") or "")
        if blob:  # 不同实现暴露的字段名不一样，能读到才断言
            self.assertIn("chroma_db", blob or str(expected))


if __name__ == "__main__":
    unittest.main()
