"""余冷：被冒犯之后的两轮，不否认情绪、不立刻复原（纯函数测试）。"""

from __future__ import annotations

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import cold_mood  # noqa: E402

OWNER = "test:cold"


class ColdMoodTest(unittest.TestCase):
    def setUp(self):
        cold_mood.clear(OWNER)

    def tearDown(self):
        cold_mood.clear(OWNER)

    def test_empty_by_default(self):
        self.assertEqual(cold_mood.block(OWNER, "在吗"), "")

    def test_set_then_block_warns_not_to_deny(self):
        cold_mood.set_cold(OWNER, "你这种人有什么用，垃圾")
        text = cold_mood.block(OWNER, "在吗")
        self.assertIn("<still_cold>", text)
        self.assertIn("不要否认", text)
        self.assertIn("垃圾", text)

    def test_apology_says_do_not_fully_recover(self):
        cold_mood.set_cold(OWNER, "你就是个破程序")
        text = cold_mood.block(OWNER, "对不起，我刚才不该那样说")
        self.assertIn("别立刻全恢复", text)

    def test_decays_after_two_turns(self):
        cold_mood.set_cold(OWNER, "垃圾")
        self.assertIsNotNone(cold_mood.tick(OWNER))
        self.assertIsNotNone(cold_mood.tick(OWNER))
        self.assertIsNone(cold_mood.tick(OWNER))
        self.assertEqual(cold_mood.block(OWNER, "在吗"), "")


if __name__ == "__main__":
    unittest.main()
