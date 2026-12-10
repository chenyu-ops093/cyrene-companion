"""承诺生命周期 v2 的回归测试：条件承诺、拖延提示、过期作废。"""

import sqlite3
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import promise_ledger as pl


class PromiseLifecycleTest(unittest.TestCase):
    OWNER = "unittest-lifecycle"

    def setUp(self):
        con = sqlite3.connect(str(pl.DB))
        con.execute("DELETE FROM promises WHERE owner=?", (self.OWNER,))
        con.commit()
        con.close()

    def tearDown(self):
        con = sqlite3.connect(str(pl.DB))
        con.execute("DELETE FROM promises WHERE owner=?", (self.OWNER,))
        con.commit()
        con.close()

    def _insert(self, text: str, days_ago: int, kind: str = "once") -> None:
        con = sqlite3.connect(str(pl.DB))
        ts = (datetime.now() - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M")
        con.execute(
            "INSERT INTO promises(owner,text,status,mentions,created_at,kind,condition) "
            "VALUES(?,?, 'open', 1, ?, ?, NULL)",
            (self.OWNER, text, ts, kind),
        )
        con.commit()
        con.close()

    def test_book_conditional_is_not_a_debt(self):
        """「等读完再讲」根本不记账：读书是日常，不是欠账（2026-12-10 定的）。"""
        clean, kind, cond = pl.clean_promise_text(
            "记得呀，人家答应过你——等人家读完了，再慢慢讲给你听♪"
        )
        self.assertEqual(kind, "conditional")
        self.assertTrue(cond)
        self.assertIn("讲", clean)
        r = pl.add(self.OWNER, "记得呀，人家答应过你——等人家读完了，再慢慢讲给你听♪")
        self.assertTrue(r.get("skipped"), r)
        self.assertEqual(pl.open_list(self.OWNER), [])

    def test_once_promise_goes_stale(self):
        """普通承诺拖到 8 天 → 提示"要么讲要么算了"。"""
        self._insert("答应给他讲翻神谕牌那回", days_ago=8)
        hint = pl.hint(self.OWNER)
        self.assertIn("拖了", hint)
        self.assertIn("算了", hint)

    def test_old_promise_expires(self):
        """超过 14 天自动作废，不再出现在提示里。"""
        self._insert("答应给他唱那首旧歌", days_ago=15)
        hint = pl.hint(self.OWNER)
        self.assertNotIn("唱那首旧歌", hint)
        con = sqlite3.connect(str(pl.DB))
        status = con.execute(
            "SELECT status FROM promises WHERE owner=? AND text LIKE '%旧歌%'", (self.OWNER,)
        ).fetchone()
        con.close()
        self.assertEqual(status[0], "lapsed")

    def test_settle_by_keyword(self):
        pl.add(self.OWNER, "答应给他讲翻神谕牌那回")
        n = pl.settle(self.OWNER, keyword="翻神谕牌")
        self.assertEqual(n, 1)
        self.assertEqual(pl.open_list(self.OWNER), [])


if __name__ == "__main__":
    unittest.main()
