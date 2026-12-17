"""P1-H（第一步）：事实的来源要留住——梦 / 想象 / 现实，写入和召回都看它。

  · 梦里说的事记成 fact 时带 origin=dream；提示词里注明"是梦里的事"
  · 用户后来在现实里确认同一个值 → origin 更新成 user，不产生重复事实
"""

import os
import shutil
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


class _TempFacts(unittest.TestCase):
    def setUp(self):
        d = os.path.join(_ROOT, "test_sandbox_db", f"p1h-{os.getpid()}-{uuid.uuid4().hex[:6]}")
        os.makedirs(d, exist_ok=True)
        self._dir = d
        self.store = SessionStore(os.path.join(d, "t.db"))
        self._orig = session_store.store
        session_store.store = self.store
        self.owner = f"p1h-{uuid.uuid4().hex[:6]}"

    def tearDown(self):
        session_store.store = self._orig
        try:
            import fact_conflict
            import fact_judge

            fact_judge.clear(self.owner)
            fact_conflict.clear(self.owner)
        except Exception:
            pass
        try:
            self.store.backend.close()
        except Exception:
            pass
        shutil.rmtree(self._dir, ignore_errors=True)

    def facts(self):
        return {it["key"]: it for it in self.store.list_facts(self.owner)}


class FactsOriginTest(_TempFacts):
    def test_dream_fact_keeps_origin(self):
        res = facts_apply.apply(self.owner, {"狗的名字": "冬瓜"}, origin="dream")
        self.assertIn("狗的名字", res.get("saved", {}))
        f = self.facts()["狗的名字"]
        self.assertEqual(f["value"], "冬瓜")
        self.assertEqual(f["origin"], "dream")

    def test_real_confirmation_updates_origin_same_value(self):
        facts_apply.apply(self.owner, {"狗的名字": "冬瓜"}, origin="dream")
        res = facts_apply.apply(self.owner, {"狗的名字": "冬瓜"}, origin="user")
        self.assertIn("狗的名字", res.get("saved", {}))
        f = self.facts()["狗的名字"]
        self.assertEqual(f["value"], "冬瓜")
        self.assertEqual(f["origin"], "user")
        self.assertEqual(len(self.facts()), 1)   # 没有多出一条

    def test_origin_from_task(self):
        from simple_agent.agent import _origin_from_task

        self.assertEqual(_origin_from_task("我梦里有只狗叫冬瓜"), "dream")
        self.assertEqual(_origin_from_task("假设你是我养的猫"), "invented")
        self.assertEqual(_origin_from_task("我养了一只狗叫冬瓜"), "user")

    def test_prompt_marks_dream_fact(self):
        facts_apply.apply(self.owner, {"狗的名字": "冬瓜"}, origin="dream")
        import context_builder as CB

        p = CB.ContextBuilder().build(
            task="冬瓜是现实里的吗", history=[], observations=[], tool_desc="",
            session_id="p1h-test", owner=self.owner,
        )
        self.assertIn("狗的名字", p)
        self.assertIn("梦", p)


class FactCorrectionTest(_TempFacts):
    def test_explicit_correction_replaces_old_value(self):
        facts_apply.apply(self.owner, {"袜子的图案": "黄底蓝鲸鱼"}, origin="user")
        res = facts_apply.apply(
            self.owner, {"袜子的图案": "黄底蓝鲨鱼"}, origin="user", correction=True
        )
        self.assertIn("袜子的图案", res.get("corrected", []))
        self.assertEqual(self.facts()["袜子的图案"]["value"], "黄底蓝鲨鱼")

    def test_correction_does_not_touch_other_keys(self):
        facts_apply.apply(self.owner, {"老葛": "树", "袜子的图案": "黄底蓝鲸鱼"}, origin="user")
        facts_apply.apply(
            self.owner, {"袜子的图案": "黄底蓝鲨鱼"}, origin="user", correction=True
        )
        f = self.facts()
        self.assertEqual(f["老葛"]["value"], "树")
        self.assertEqual(f["袜子的图案"]["value"], "黄底蓝鲨鱼")

    def test_no_correction_flag_keeps_merge_behaviour(self):
        facts_apply.apply(self.owner, {"袜子的图案": "黄底蓝鲸鱼"}, origin="user")
        res = facts_apply.apply(self.owner, {"袜子的图案": "黄底蓝鲨鱼"}, origin="user")
        self.assertNotIn("袜子的图案", res.get("corrected", []))
        self.assertIn("黄底蓝鲸鱼", self.facts()["袜子的图案"]["value"])

    def test_other_owner_isolated(self):
        facts_apply.apply(self.owner, {"袜子的图案": "黄底蓝鲸鱼"}, origin="user")
        other = f"p1h-other-{uuid.uuid4().hex[:6]}"
        facts_apply.apply(other, {"袜子的图案": "黄底蓝鲨鱼"}, origin="user", correction=True)
        self.assertEqual(self.facts()["袜子的图案"]["value"], "黄底蓝鲸鱼")
        self.assertEqual(
            {it["key"]: it["value"] for it in self.store.list_facts(other)}["袜子的图案"],
            "黄底蓝鲨鱼",
        )

    def test_detection_helper(self):
        from simple_agent.agent import _looks_like_correction

        self.assertTrue(_looks_like_correction("看错了，是黄底蓝鲨鱼"))
        self.assertTrue(_looks_like_correction("周末行程改期了"))
        self.assertFalse(_looks_like_correction("今天吃了面"))


if __name__ == "__main__":
    unittest.main()
