"""关系升级：里程碑自动累计 + 三项满足两项（2026-12-14 改）。"""

import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import relationship as rel


class AdvanceTest(unittest.TestCase):
    OWNER = "unittest-rel"

    def setUp(self):
        self._tmp = Path(tempfile.mkdtemp(prefix="rel_test_"))
        self._orig_state = rel.STATE
        rel.STATE = self._tmp / "relationship_state.json"
        # 造一个"住了 40 天"的起点
        rec = rel._default(self.OWNER)
        rec["stage"] = "companion"
        rec["since"] = (date.today() - timedelta(days=61)).isoformat()
        rel._save_all({self.OWNER: rec})

    def tearDown(self):
        rel.STATE = self._orig_state
        import shutil

        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_two_of_three_upgrades_to_close(self):
        rec = rel.maybe_advance(self.OWNER, days=61, milestones=1, holds=1, shared=52)
        self.assertIsNotNone(rec)
        self.assertEqual(rec["stage"], "close")

    def test_one_signal_is_not_enough(self):
        rec = rel.maybe_advance(self.OWNER, days=61, milestones=0, holds=0, shared=25)
        self.assertIsNone(rec)
        self.assertEqual(rel.ensure(self.OWNER)["stage"], "companion")

    def test_days_gate(self):
        rec = rel.maybe_advance(self.OWNER, days=10, milestones=2, holds=2, shared=30)
        self.assertIsNone(rec)

    def test_cooldown_blocks_second_step(self):
        rel.maybe_advance(self.OWNER, days=61, milestones=1, holds=1, shared=52)
        # 同一周内再升一级：应该被 7 天冷却挡住
        rec2 = rel.maybe_advance(self.OWNER, days=61, milestones=3, holds=3, shared=60)
        self.assertIsNone(rec2)

    def test_milestones_count_auto_entries(self):
        """自动里程碑（比如"第一次和你说话"）也算数。"""
        import journal

        orig = journal.items
        journal.items = lambda owner: [{"title": "第一次和你说话", "auto": True}]
        try:
            self.assertGreaterEqual(rel._milestones(self.OWNER), 1)
        finally:
            journal.items = orig


if __name__ == "__main__":
    unittest.main()
