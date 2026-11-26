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


class RetrievalGateTest(unittest.TestCase):
    """11-25：只靠「最近」这种泛词，不该把两周前的旧事当成这一轮的话题。

    用假集合测闸门本身，不碰真实记忆库（也不需要 embedding 模型）。
    """

    @staticmethod
    def _rag():
        import memory_rag

        return object.__new__(memory_rag.MemoryRAG)

    @staticmethod
    def _col(doc, dist):
        class _C:
            def count(self):
                return 1

            def query(self, **kw):
                return {"documents": [[doc]], "distances": [[dist]], "metadatas": [[{}]]}

        return _C()

    def test_generic_word_is_not_a_hit(self):
        doc = "（2 周前）伙伴：快双十一了 最近笔记本电脑价格下降了吗 想买来上课还是打游戏"
        got = self._rag()._query(
            self._col(doc, 1.0),
            "还没有买呢 感觉最近钱不够啦",
            3,
            max_distance=1.05,
            strict=True,
            lexical_gate=True,
        )
        self.assertEqual(got, [], "「最近」不该算命中")

    def test_real_overlap_still_hits(self):
        doc = "伙伴：北京最近天气好干 嘴唇都起皮了 有罐润唇膏"
        got = self._rag()._query(
            self._col(doc, 1.0),
            "润唇膏涂了没",
            3,
            max_distance=1.05,
            strict=True,
            lexical_gate=True,
        )
        self.assertEqual(len(got), 1, "真聊同一件事还是该捞得到")

    def test_loose_mode_also_gated(self):
        doc = "（2 周前）伙伴：快双十一了 最近笔记本电脑价格下降了吗"
        got = self._rag()._query(
            self._col(doc, 1.2),
            "还没有买呢 感觉最近钱不够啦",
            1,
            max_distance=1.25,
            strict=False,
            lexical_gate=True,
        )
        self.assertEqual(got, [], "放宽档也不能只按距离收")


    def test_near_distance_alone_is_not_enough(self):
        # 实测 0.86：不相关的"买东西"对话，距离近但没有实词重合
        doc = "伙伴：快双十一了 最近笔记本电脑价格下降了吗"
        got = self._rag()._query(
            self._col(doc, 0.86),
            "还没有买呢 感觉最近钱不够啦",
            3,
            max_distance=1.05,
            strict=True,
            lexical_gate=True,
        )
        self.assertEqual(got, [], "距离 0.86 但没有实词重合，不该收")

    def test_very_close_memory_kept(self):
        # 真同一件事的对话通常在 0.6 上下：允许不看词
        doc = "伙伴：北京最近天气好干 嘴唇都起皮了"
        got = self._rag()._query(
            self._col(doc, 0.62),
            "润唇膏涂了没",
            3,
            max_distance=1.05,
            strict=True,
            lexical_gate=True,
        )
        self.assertEqual(len(got), 1)


if __name__ == "__main__":
    unittest.main()
