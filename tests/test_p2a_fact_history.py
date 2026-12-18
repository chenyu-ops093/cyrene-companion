"""P2-A：事实历史（当前值/旧版本、生效失效时间、来源、纠正关系、迁移与回滚）。"""

import os
import shutil
import sqlite3
import sys
import unittest
import uuid

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import facts_apply  # noqa: E402
import session_store  # noqa: E402
from session_store import SessionStore  # noqa: E402


class _Temp(unittest.TestCase):
    def setUp(self):
        self._dir = os.path.join(_ROOT, "test_sandbox_db", f"p2a-{os.getpid()}-{uuid.uuid4().hex[:6]}")
        os.makedirs(self._dir, exist_ok=True)
        self._db = os.path.join(self._dir, "t.db")
        self.store = SessionStore(self._db)
        self._orig = session_store.store
        session_store.store = self.store
        self.owner = f"p2a-{uuid.uuid4().hex[:6]}"

    def tearDown(self):
        session_store.store = self._orig
        try:
            self.store.backend.close()
        except Exception:
            pass
        shutil.rmtree(self._dir, ignore_errors=True)


class FactHistoryTest(_Temp):
    def test_create_update_and_history_rows(self):
        self.assertTrue(self.store.upsert_fact(self.owner, "袜子的图案", "黄底蓝鲸鱼",
                                               source_turn="t1", origin="user"))
        h = self.store.list_fact_history(self.owner)
        self.assertEqual(len(h), 1)
        self.assertEqual(h[0]["value"], "黄底蓝鲸鱼")
        self.assertIsNone(h[0]["valid_to"])
        self.assertTrue(h[0]["valid_from"])
        self.assertEqual(h[0]["origin"], "user")

        self.assertTrue(self.store.upsert_fact(self.owner, "袜子的图案", "黄底蓝鲨鱼",
                                               source_turn="t2", origin="user", relation="corrected"))
        f = {x["key"]: x for x in self.store.list_facts(self.owner)}
        self.assertEqual(f["袜子的图案"]["value"], "黄底蓝鲨鱼")
        h2 = self.store.list_fact_history(self.owner, key="袜子的图案")
        self.assertEqual(len(h2), 2)
        cur = [x for x in h2 if x["valid_to"] is None][0]
        old = [x for x in h2 if x["valid_to"] is not None][0]
        self.assertEqual(cur["value"], "黄底蓝鲨鱼")
        self.assertEqual(cur["relation"], "corrected")
        self.assertEqual(old["value"], "黄底蓝鲸鱼")
        self.assertEqual(old["superseded_by"], "黄底蓝鲨鱼")
        self.assertTrue(old["valid_to"])

    def test_origin_change_is_recorded(self):
        self.store.upsert_fact(self.owner, "狗的名字", "冬瓜", origin="dream")
        self.store.upsert_fact(self.owner, "狗的名字", "冬瓜", origin="user")
        f = {x["key"]: x for x in self.store.list_facts(self.owner)}
        self.assertEqual(f["狗的名字"]["origin"], "user")
        h = self.store.list_fact_history(self.owner, key="狗的名字")
        self.assertEqual(h[0]["relation"], "origin_changed")
        self.assertEqual(h[0]["origin"], "user")
        self.assertEqual(h[1]["origin"], "dream")
        self.assertTrue(h[1]["valid_to"])

    def test_delete_closes_history_but_keeps_old_value(self):
        self.store.upsert_fact(self.owner, "外甥女", "小满，上小学", origin="user")
        self.assertTrue(self.store.delete_fact(self.owner, "外甥女"))
        self.assertEqual(self.store.list_facts(self.owner), [])
        h = self.store.list_fact_history(self.owner, key="外甥女")
        self.assertEqual(len(h), 1)
        self.assertEqual(h[0]["value"], "小满，上小学")
        self.assertEqual(h[0]["relation"], "deleted")
        self.assertTrue(h[0]["valid_to"])

    def test_restore_history_becomes_current(self):
        self.store.upsert_fact(self.owner, "袜子的图案", "黄底蓝鲸鱼", origin="user")
        self.store.upsert_fact(self.owner, "袜子的图案", "黄底蓝鲨鱼", origin="user", relation="corrected")
        self.assertTrue(self.store.restore_fact(self.owner, "袜子的图案"))
        f = {x["key"]: x for x in self.store.list_facts(self.owner)}
        self.assertEqual(f["袜子的图案"]["value"], "黄底蓝鲸鱼")
        h = self.store.list_fact_history(self.owner, key="袜子的图案")
        self.assertEqual(h[0]["relation"], "restored")
        self.assertEqual(h[0]["value"], "黄底蓝鲸鱼")
        self.assertTrue(h[0]["valid_to"] is None)

    def test_other_owner_history_isolated(self):
        self.store.upsert_fact(self.owner, "袜子的图案", "黄底蓝鲸鱼", origin="user")
        self.store.upsert_fact(self.owner, "袜子的图案", "黄底蓝鲨鱼", origin="user")
        self.assertEqual(self.store.list_fact_history("someone-else"), [])

    def test_facts_apply_correction_marks_history(self):
        facts_apply.apply(self.owner, {"袜子的图案": "黄底蓝鲸鱼"}, origin="user")
        facts_apply.apply(self.owner, {"袜子的图案": "黄底蓝鲨鱼"}, origin="user", correction=True)
        h = self.store.list_fact_history(self.owner, key="袜子的图案")
        self.assertEqual(h[0]["value"], "黄底蓝鲨鱼")
        self.assertEqual(h[0]["relation"], "corrected")
        self.assertEqual(h[1]["value"], "黄底蓝鲸鱼")


class FactHistoryMigrationTest(unittest.TestCase):
    def test_old_db_without_history_table_is_backfilled(self):
        d = os.path.join(_ROOT, "test_sandbox_db", f"p2a-old-{os.getpid()}-{uuid.uuid4().hex[:6]}")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "old.db")
        try:
            con = sqlite3.connect(path)
            con.execute(
                "CREATE TABLE facts (key TEXT PRIMARY KEY, value TEXT NOT NULL, owner TEXT NOT NULL DEFAULT 'local', "
                "updated_at TEXT NOT NULL, source_turn TEXT, status TEXT NOT NULL DEFAULT 'open', "
                "mentions INTEGER DEFAULT 0, last_mentioned TEXT, origin TEXT)"
            )
            con.execute(
                "INSERT INTO facts(key, value, owner, updated_at, source_turn, origin) VALUES(?,?,?,?,?,?)",
                ("local::狗的名字", "冬瓜", "local", "2026-12-01 10:00:00", "t0", "dream"),
            )
            con.commit()
            con.close()
            st = SessionStore(path)
            try:
                h = st.list_fact_history("local", key="狗的名字")
                self.assertEqual(len(h), 1)
                self.assertEqual(h[0]["value"], "冬瓜")
                self.assertEqual(h[0]["origin"], "dream")
                self.assertEqual(h[0]["relation"], "snapshot")
                self.assertEqual(h[0]["valid_from"], "2026-12-01 10:00:00")
                # 再改一次：旧快照被关上，新版本接上
                st.upsert_fact("local", "狗的名字", "阿黄", origin="user", relation="corrected")
                h2 = st.list_fact_history("local", key="狗的名字")
                self.assertEqual(len(h2), 2)
                self.assertEqual(h2[0]["value"], "阿黄")
                self.assertEqual(h2[1]["value"], "冬瓜")
                self.assertTrue(h2[1]["valid_to"])
            finally:
                st.backend.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)


class FactHistoryPromptTest(_Temp):
    def _prompt(self, task):
        import context_builder as CB

        return CB.ContextBuilder().build(
            task=task, history=[], observations=[], tool_desc="",
            session_id="p2a-s", owner=self.owner,
        )

    def test_current_question_has_no_old_value_but_past_question_does(self):
        facts_apply.apply(self.owner, {"袜子的图案": "黄底蓝鲸鱼"}, origin="user")
        facts_apply.apply(self.owner, {"袜子的图案": "黄底蓝鲨鱼"}, origin="user", correction=True)
        p_now = self._prompt("我的袜子图案是什么？")
        self.assertIn("黄底蓝鲨鱼", p_now)
        self.assertNotIn("黄底蓝鲸鱼", p_now)
        p_past = self._prompt("我之前说我的袜子图案是什么？")
        self.assertIn("黄底蓝鲸鱼", p_past)
        self.assertIn("以前的说法", p_past)
        self.assertIn("纠正", p_past)


if __name__ == "__main__":
    unittest.main()
