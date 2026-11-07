"""被凶的时候不该发表情暗号（纯函数测试，不调模型）。"""

from __future__ import annotations

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from simple_agent.agent import is_scolded  # noqa: E402


class ScoldedTest(unittest.TestCase):
    def test_scolding_detected(self):
        for text in ("你好烦啊，闭嘴", "你真笨", "我不喜欢你了", "你滚", "你说话真难听"):
            with self.subTest(text=text):
                self.assertTrue(is_scolded(text), text)

    def test_normal_talk_not_scolded(self):
        for text in ("今天好累", "你真好", "在吗", "我喜欢你", "这个电影好难看", "他真笨"):
            with self.subTest(text=text):
                self.assertFalse(is_scolded(text), text)


if __name__ == "__main__":
    unittest.main()
