"""引文核对不能被流式提前返回绕过（2026-12-16）。"""

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import simple_agent.agent as agent  # noqa: E402


class QuoteGateTest(unittest.TestCase):
    def test_long_quote_needs_buffer(self):
        self.assertTrue(agent._quote_needs_buffer("狐狸说的：「你要永远为你驯服的东西负责。」"))

    def test_curly_quote_needs_buffer(self):
        self.assertTrue(agent._quote_needs_buffer("她说：“这是书里没有的假原文引用。”"))

    def test_short_quote_not_enough(self):
        self.assertFalse(agent._quote_needs_buffer("人家叫一声「昔涟」就应你。"))

    def test_plain_text_no_buffer(self):
        self.assertFalse(agent._quote_needs_buffer("今天有点累，早点睡吧。"))

    def test_empty_safe(self):
        self.assertFalse(agent._quote_needs_buffer(""))


if __name__ == "__main__":
    unittest.main()
