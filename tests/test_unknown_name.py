"""名字认不认识：设定里没有的名字就说不认识，别拿别人（包括自己）去顶。"""

import os
import sys
import unittest
from unittest import mock

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import unknown_name as U  # noqa: E402


class DetectTest(unittest.TestCase):
    def test_detect_from_task(self):
        self.assertEqual(U.detect("你认识流萤吗")["name"], "流萤")
        self.assertEqual(U.detect("流萤是谁")["name"], "流萤")
        self.assertEqual(U.detect("你眼中的流萤")["name"], "流萤")
        self.assertEqual(U.detect("流萤你认识吗")["name"], "流萤")

    def test_detect_pronoun_from_history(self):
        r = U.detect("可以和我讲一讲你眼中的她吗？",
                     history=[{"role": "user", "content": "你认识流萤吗？"}])
        self.assertEqual(r.get("name"), "流萤")
        self.assertEqual(r.get("from"), "history")

    def test_normal_question_no_name(self):
        self.assertEqual(U.detect("现在几点了呀？"), {})
        self.assertEqual(U.detect("今天好累"), {})

    def test_stopwords_not_names(self):
        self.assertEqual(U.find_name("你知道吗"), "")


class KnownTest(unittest.TestCase):
    def test_own_name_is_known(self):
        self.assertTrue(U.is_known("昔涟"))

    def test_unknown_name_not_known(self):
        with mock.patch.object(U, "_in_collections", return_value=False):
            self.assertFalse(U.is_known("流萤"))

    def test_hint_says_no_self_substitute(self):
        h = U.hint("流萤")
        self.assertIn("流萤", h)
        self.assertIn("不太认识", h)
        self.assertIn("包括你自己", h)


class LoreQueryTest(unittest.TestCase):
    """问句里点了别人的名字，lore 检索就不该补「昔涟」。"""

    def test_no_prefix_when_other_name(self):
        import memory_rag as M

        self.assertEqual(M._lore_query_for("你认识流萤吗"), "你认识流萤吗")

    def test_prefix_kept_for_self_question(self):
        import memory_rag as M

        self.assertEqual(M._lore_query_for("你的真名是什么"), "昔涟 你的真名是什么")

    def test_no_double_prefix(self):
        import memory_rag as M

        self.assertEqual(M._lore_query_for("昔涟是谁"), "昔涟是谁")
        self.assertEqual(M._lore_query_for("讲讲哀丽秘榭"), "讲讲哀丽秘榭")

    def test_self_question_detection(self):
        import memory_rag as M

        self.assertTrue(M._lore_self_question("你是谁"))
        self.assertTrue(M._lore_self_question("你的真名是什么"))
        self.assertFalse(M._lore_self_question("推荐一首歌"))
        self.assertFalse(M._lore_self_question("翁法罗斯是什么地方"))

    def test_anchor_requires_shared_entity_or_chars(self):
        import memory_rag as M

        doc = "昔涟在过去三千万次轮回里，为德谬歌留下故事"
        self.assertFalse(M._lore_anchor_ok("推荐一首歌", doc))
        self.assertTrue(M._lore_anchor_ok("翁法罗斯是什么地方", "翁法罗斯是…"))
        self.assertTrue(M._lore_anchor_ok("德谬歌是谁", doc))


if __name__ == "__main__":
    unittest.main()
