"""复读感知：他刚问过同一句时，她要换个开头（纯函数测试）。"""

from __future__ import annotations

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from simple_agent.agent import repeat_info  # noqa: E402


class RepeatTest(unittest.TestCase):
    def test_first_time_no_hint(self):
        n, last = repeat_info("在吗", [])
        self.assertEqual(n, 0)
        self.assertEqual(last, "")

    def test_same_question_counted(self):
        hist = [
            {"role": "user", "content": "在吗"},
            {"role": "assistant", "content": "在呀，人家一直都在呢。"},
        ]
        n, last = repeat_info("在吗", hist)
        self.assertEqual(n, 1)
        self.assertIn("一直都在", last)

    def test_punctuation_and_space_ignored(self):
        hist = [
            {"role": "user", "content": "在吗？"},
            {"role": "assistant", "content": "在呀。"},
        ]
        n, _ = repeat_info("在 吗", hist)
        self.assertEqual(n, 1)

    def test_different_question_not_counted(self):
        hist = [
            {"role": "user", "content": "今天吃什么"},
            {"role": "assistant", "content": "番茄鸡蛋面。"},
        ]
        n, _ = repeat_info("在吗", hist)
        self.assertEqual(n, 0)


if __name__ == "__main__":
    unittest.main()
