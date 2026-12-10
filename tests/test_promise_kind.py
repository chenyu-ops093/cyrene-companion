"""同类承诺只提醒一次（讲/唱/去/给各留一条）。"""

import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import promise_ledger as pl


class PromiseKindTest(unittest.TestCase):
    OWNER = "unittest-kind"

    def setUp(self):
        con = sqlite3.connect(str(pl.DB))
        con.execute("DELETE FROM promises WHERE owner=?", (self.OWNER,))
        con.commit()
        con.close()

    tearDown = setUp

    def test_same_kind_only_once_in_hint(self):
        for t in ("答应给他讲翻神谕牌那回", "答应给他讲小时候的事", "答应给他讲书里那段",
                  "答应给他唱那首旧歌"):
            pl.add(self.OWNER, t)
        hint = pl.hint(self.OWNER)
        items = [ln for ln in hint.splitlines() if ln.strip().startswith("- ")]
        self.assertEqual(len([x for x in items if "讲" in x]), 1, hint)
        self.assertEqual(len([x for x in items if "唱" in x]), 1, hint)
        self.assertIn("同一类只说一次", hint)

    def test_kind_classifier(self):
        self.assertEqual(pl._kind_of("答应给他唱那首旧歌"), "唱")
        self.assertEqual(pl._kind_of("答应带他去海边"), "去")
        self.assertEqual(pl._kind_of("答应给他讲小时候的事"), "讲")


if __name__ == "__main__":
    unittest.main()
