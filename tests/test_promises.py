"""承诺台账的回归测试：语义合并、落定后不再出现、detect 边界。"""

import tempfile
from unittest import mock
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import promise_ledger as pl


class PromiseLedgerTest(unittest.TestCase):
    OWNER = "unittest-promises"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        db = mock.patch.object(pl, "DB", Path(tmp.name) / "promises.db")
        db.start()
        self.addCleanup(db.stop)

    def test_story_topic_without_embedding(self):
        with mock.patch("semantic.vec", return_value=None):
            self.assertTrue(pl._same_promise("给你讲讲海边的事", "欠你海边的故事")[0])
            self.assertFalse(pl._same_promise("给你讲讲海边的事", "欠你山里的故事")[0])
            self.assertFalse(pl._same_promise("给你讲讲海边的事", "欠你海边的歌")[0])

    def test_merge_same_topic_different_wording(self):
        """换个说法讲同一件事，要合成一条。"""
        a = pl.add(self.OWNER, "等会儿给你讲讲小时候的事呀。")
        b = pl.add(self.OWNER, "欠你一场小时候的故事。")
        self.assertFalse(a.get("merged"))
        self.assertTrue(b.get("merged"), b)
        self.assertEqual(len(pl.open_list(self.OWNER)), 1)

    def test_different_topic_not_merged(self):
        pl.add(self.OWNER, "等会儿给你讲讲小时候的事呀。")
        r = pl.add(self.OWNER, "改天给你讲讲哀丽秘榭的事。")
        self.assertFalse(r.get("merged"), r)
        self.assertEqual(len(pl.open_list(self.OWNER)), 2)

    def test_settle_hides_from_hint(self):
        pl.add(self.OWNER, "答应讲翻神谕牌那回。")
        self.assertIn("<promises>", pl.hint(self.OWNER))
        pl.settle(self.OWNER, keyword="翻神谕牌")
        self.assertNotIn("<promises>", pl.hint(self.OWNER))

    def test_detect(self):
        self.assertTrue(pl.detect("等会儿给你讲讲小时候的事呀"))
        self.assertTrue(pl.detect("欠你一个故事"))
        self.assertFalse(pl.detect("今天天气不错"))
        self.assertFalse(pl.detect("人家在窗边坐了一会儿"))

    def test_topic_core_strips_wrapping(self):
        core = pl.topic_core("等会儿人家给你讲讲小时候的事呀。")
        self.assertIn("小时候", core)
        self.assertNotIn("等会儿", core)


if __name__ == "__main__":
    unittest.main()
