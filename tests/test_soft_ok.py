"""轻拒绝 / 接受被照顾：纯函数测试（不调模型）。"""

from __future__ import annotations

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import soft_ok  # noqa: E402


class SoftOkTest(unittest.TestCase):
    def setUp(self):
        from pathlib import Path

        Path(soft_ok.STATE).unlink(missing_ok=True)

    def test_permission_every_n_turns(self):
        got = [bool(soft_ok.block("t1")) for _ in range(soft_ok.EVERY * 2)]
        # 只在该给的那几轮给
        self.assertEqual(sum(got), 2)
        self.assertTrue(got[soft_ok.EVERY - 1])
        self.assertTrue(got[soft_ok.EVERY * 2 - 1])

    def test_block_says_it_is_permission_not_order(self):
        for _ in range(soft_ok.EVERY):
            b = soft_ok.block("t2")
        self.assertIn("可以选", b)
        self.assertIn("允许", b)


if __name__ == "__main__":
    unittest.main()
