"""事实表的写入过滤：当天状态不许进长期记忆。

为什么
    "长期事实"没有有效期。一旦把"今日节气=立冬""晚饭=已吃过"写进去，
    之后每天都会被当成"现在" —— 她会连着几天以为今天还是立冬。

规矩
    写入时拒绝当天状态类字段（今日/今天/晚饭/节气/正在做…）；
    注入时再兜一层（只认今天的）。两层都在，缺一层就会复发。
"""

from __future__ import annotations

import os
import sqlite3
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import config  # noqa: E402
from session_store import store  # noqa: E402


class DayScopedFactTest(unittest.TestCase):
    OWNER = "unit-dayfact"

    def tearDown(self):
        con = sqlite3.connect(str(config.SESSION_DB))
        con.execute("DELETE FROM facts WHERE owner=?", (self.OWNER,))
        con.commit()
        con.close()

    def test_reject_day_scoped(self):
        for key in ("今日节气", "晚饭状态", "正在做的事", "今日天气感受"):
            self.assertFalse(store.upsert_fact(self.OWNER, key, "立冬"), key)

    def test_allow_stable_facts(self):
        self.assertTrue(store.upsert_fact(self.OWNER, "喜欢的颜色", "墨绿色"))
        self.assertTrue(store.upsert_fact(self.OWNER, "称呼", "伙伴"))

    def test_rejected_fact_not_readable(self):
        store.upsert_fact(self.OWNER, "今日节气", "立冬")
        keys = [f["key"] for f in store.list_facts(self.OWNER)]
        self.assertNotIn("今日节气", keys)


if __name__ == "__main__":
    unittest.main()
