"""记忆候选的回归测试：推断来源不许自带高可信、待审不会被当成记忆。"""

import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import memory_candidates as mc


class MemoryCandidateTest(unittest.TestCase):
    OWNER = "unittest-cand"

    def setUp(self):
        con = sqlite3.connect(str(mc.DB))
        con.execute("DELETE FROM memory_candidates WHERE owner=?", (self.OWNER,))
        con.commit()
        con.close()

    def tearDown(self):
        con = sqlite3.connect(str(mc.DB))
        con.execute("DELETE FROM memory_candidates WHERE owner=?", (self.OWNER,))
        con.commit()
        con.close()

    def test_inferred_confidence_is_clamped(self):
        """模型说 1.0，但来源是推断 → 落到 0.6，进不了正式记忆。"""
        mc.add(self.OWNER, [{
            "content": "伙伴喜欢安静的音乐",
            "category": "partner_preference",
            "source": "user_inferred",
            "confidence": 1.0,
            "importance": 3,
        }])
        items = mc.pending_list(self.OWNER)
        self.assertEqual(len(items), 1)
        self.assertLessEqual(items[0]["confidence"], 0.6)

    def test_unknown_source_falls_back_to_inferred(self):
        mc.add(self.OWNER, [{"content": "伙伴住的楼很高", "source": "made_up"}])
        self.assertEqual(mc.pending_list(self.OWNER)[0]["source"], "user_inferred")

    def test_reject(self):
        mc.add(self.OWNER, [{"content": "伙伴爱吃辣", "source": "user_explicit"}])
        cid = mc.pending_list(self.OWNER)[0]["id"]
        self.assertTrue(mc.reject(cid))
        self.assertEqual(mc.pending_list(self.OWNER), [])

    def test_explicit_candidate_is_pending_until_approved(self):
        """明确来源也只是 pending，不会自动进向量库。"""
        mc.add(self.OWNER, [{
            "content": "伙伴的名字叫阿澄",
            "category": "partner_fact",
            "source": "user_explicit",
            "confidence": 1.0,
            "importance": 5,
        }])
        self.assertEqual(mc.stats(self.OWNER).get("pending"), 1)
        self.assertNotIn("approved", mc.stats(self.OWNER))


if __name__ == "__main__":
    unittest.main()
