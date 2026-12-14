"""只有他开口要了，才记欠账（2026-12-14 定的规则）。"""

import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import promise_ledger as pl


class RequestGateTest(unittest.TestCase):
    OWNER = "unittest-req"

    def setUp(self):
        con = sqlite3.connect(str(pl.DB))
        con.execute("DELETE FROM promises WHERE owner=?", (self.OWNER,))
        con.commit()
        con.close()

    tearDown = setUp

    def test_requested_and_postponed_is_debt(self):
        """他说「唱首歌给我听」，她答「等会儿唱那首旧歌」→ 记账。"""
        pl.post_turn(self.OWNER, "等会儿人家唱那首旧歌给你听。", task="唱首歌给我听")
        self.assertEqual(len(pl.open_list(self.OWNER)), 1)

    def test_unrequested_promise_is_not_debt(self):
        """她单方面说「答应给你讲…」而他没要 → 不记账。"""
        pl.post_turn(self.OWNER, "人家答应给你讲小时候翻神谕牌的事。", task="你认识昔涟吗？")
        self.assertEqual(pl.open_list(self.OWNER), [])

    def test_vague_after_request_still_rejected(self):
        """他要了，但她只给了空头支票 → 也不记账。"""
        pl.post_turn(self.OWNER, "人家还欠你一件事呢，等人家慢慢讲给你听呀。",
                     task="给我讲点什么吧")
        self.assertEqual(pl.open_list(self.OWNER), [])

    def test_is_request_classifier(self):
        self.assertTrue(pl._is_request("给我讲讲你小时候的事吧"))
        self.assertTrue(pl._is_request("能不能唱首歌"))
        self.assertTrue(pl._is_request("陪我聊会儿"))
        self.assertFalse(pl._is_request("今天有点累"))
        self.assertFalse(pl._is_request("你认识昔涟吗？"))


if __name__ == "__main__":
    unittest.main()
