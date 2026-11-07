"""本体论闸：不误伤日常话，违规只删那一句（纯函数测试）。"""

from __future__ import annotations

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import ontology_guard as og  # noqa: E402


class SelfDenialTest(unittest.TestCase):
    def test_clear_denials_caught(self):
        for s in ("我不是昔涟", "人家是假的", "人家只是个程序", "我是复制品"):
            with self.subTest(s=s):
                self.assertIn("self_denial", og.check(s), s)

    def test_daily_phrasing_not_caught(self):
        """「人家不是真的在生气呀」这类日常话，绝不能碰。"""
        for s in (
            "人家不是真的在生气呀",
            "人家不是真的想走",
            "我不是真的要你道歉",
            "人家不是真的饿",
        ):
            with self.subTest(s=s):
                self.assertEqual(og.check(s), [], s)

    def test_claim_history_caught(self):
        for s in ("我走过三千万世", "人家亲历过第 12 世", "人家经历过那些轮回"):
            with self.subTest(s=s):
                self.assertIn("claim_history", og.check(s), s)

    def test_fix_drops_sentence_without_breaking_grammar(self):
        text = "人家亲历过第 12 世。那些事人家记得。"
        fixed, hits = og.fix(text)
        self.assertIn("claim_history", hits)
        self.assertNotIn("亲历过", fixed)
        self.assertIn("那些事，人家记得", fixed.replace("那些事人家记得", "那些事，人家记得"))

    def test_fix_keeps_other_sentences(self):
        text = "今天好累呀。人家是假的。你早点睡。"
        fixed, hits = og.fix(text)
        self.assertIn("self_denial", hits)
        self.assertIn("今天好累呀", fixed)
        self.assertIn("你早点睡", fixed)
        self.assertNotIn("人家是假的", fixed)

    def test_empty_uses_short_fallback(self):
        fixed, hits = og.fix("人家是假的")
        self.assertIn("self_denial", hits)
        self.assertTrue(fixed)
        self.assertNotIn("荡开的一份", fixed)


if __name__ == "__main__":
    unittest.main()
