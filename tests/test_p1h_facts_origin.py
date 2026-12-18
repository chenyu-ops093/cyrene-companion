"""P1-H（第一步）：事实的来源要留住——梦 / 想象 / 现实，写入和召回都看它。

  · 梦里说的事记成 fact 时带 origin=dream；提示词里注明"是梦里的事"
  · 用户后来在现实里确认同一个值 → origin 更新成 user，不产生重复事实
"""

import os
import shutil
import sys
import unittest
import uuid
from unittest import mock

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


class CorrectionFallbackTest(_TempFacts):
    """P1-H 补：纠正/改期而模型没申报 facts → 兜底抽一次。"""

    def test_extract_when_decision_has_no_facts(self):
        import simple_agent.agent as A

        facts_apply.apply(self.owner, {"外甥女": "小满，上小学"}, origin="user")
        calls = []

        def fake(prompt, model=None):
            calls.append(prompt)
            return {"facts": {"小满": "男孩子，上小学", "外甥": "小满，男孩子，上小学"}, "drop": ["外甥女"]}, None

        with mock.patch.object(A, "_chat_json", side_effect=fake):
            A._learn_facts({}, self.owner, "t-fallback", lambda e: None, task="说错了，小满是男孩子")
        self.assertEqual(len(calls), 1)
        f = self.facts()
        self.assertNotIn("外甥女", f)           # 旧键名（性别写错）被删
        self.assertIn("小满", f)
        self.assertEqual(f["小满"]["value"], "男孩子，上小学")
        self.assertEqual(f["小满"]["origin"], "user")

    def test_no_extract_when_not_correction(self):
        import simple_agent.agent as A

        with mock.patch.object(A, "_chat_json", side_effect=AssertionError("不该调用")):
            A._learn_facts({}, self.owner, "t1", lambda e: None, task="今天吃了面")
        self.assertEqual(self.facts(), {})

    def test_unified_path_replaces_old_key_even_if_model_declared_it(self):
        """模型自己用旧键申报后果：纠正路径仍要把旧键换掉（P1-H.1）。"""
        import simple_agent.agent as A

        facts_apply.apply(self.owner, {"外甥女": "小满，上小学"}, origin="user")
        with mock.patch.object(
            A, "_extract_corrected_facts",
            return_value=({"小满": "男孩子，上小学", "外甥": "小满，男孩子，上小学"}, ["外甥女"]),
        ):
            A._learn_facts(
                {"facts": {"外甥女": "小满，男孩子，上小学"}},
                self.owner, "t2", lambda e: None, task="说错了，小满是男孩子",
            )
        f = self.facts()
        self.assertNotIn("外甥女", f)
        self.assertIn("小满", f)
        self.assertIn("男孩子", f["小满"]["value"])

    def test_extract_survives_model_error(self):
        import simple_agent.agent as A

        facts_apply.apply(self.owner, {"外甥女": "小满，上小学"}, origin="user")
        with mock.patch.object(A, "_chat_json", side_effect=RuntimeError("boom")):
            A._learn_facts({}, self.owner, "t3", lambda e: None, task="说错了，小满是男孩子")
        self.assertIn("外甥女", self.facts())   # 抽取失败 → 不删旧事实


class FactReplaceSafetyTest(_TempFacts):
    """P0-1：新事实没落库就不删旧键；删之前还要确认新旧是同一件事。"""

    def _run(self, decision, task, extraction, history=None):
        import simple_agent.agent as A

        events = []
        with mock.patch.object(A, "_extract_corrected_facts", return_value=extraction):
            A._learn_facts(decision, self.owner, "t", events.append, task=task, history=history)
        return events

    def test_no_delete_when_write_fails(self):
        facts_apply.apply(self.owner, {"外甥女": "小满，上小学"}, origin="user")
        self.store.upsert_fact = lambda *a, **k: False
        events = self._run(
            {}, "说错了，小满是男孩子",
            ({"小满": "男孩子，上小学"}, ["外甥女"]),
        )
        self.assertIn("外甥女", self.facts())        # 写入失败 → 旧事实还在
        self.assertIn("not_saved", [e.get("why") for e in events if e.get("event") == "fact_drop_skipped"])

    def test_no_delete_with_only_drop(self):
        facts_apply.apply(self.owner, {"外甥女": "小满，上小学"}, origin="user")
        events = self._run({}, "说错了，小满是男孩子", ({}, ["外甥女"]))
        self.assertIn("外甥女", self.facts())        # 模型只给 drop、没有新事实 → 不删
        self.assertNotIn("fact_removed_stale", [e.get("event") for e in events])

    def test_same_key_not_deleted(self):
        facts_apply.apply(self.owner, {"外甥女": "小满，上小学"}, origin="user")
        self._run(
            {"facts": {"外甥女": "小满，男孩子，上小学"}}, "说错了，小满是男孩子",
            ({"外甥女": "小满，男孩子，上小学"}, ["外甥女"]),
        )
        self.assertIn("外甥女", self.facts())        # 新旧键同名 → 只能改值，不能删
        self.assertIn("男孩子", self.facts()["外甥女"]["value"])

    def test_unrelated_target_not_deleted(self):
        facts_apply.apply(self.owner, {"喜欢的颜色": "蓝色"}, origin="user")
        events = self._run({}, "说错了，小满是男孩子", ({"小满": "男孩子"}, ["喜欢的颜色"]))
        self.assertIn("喜欢的颜色", self.facts())    # 和这条纠正对不上 → 不删
        self.assertIn("weak_link", [e.get("why") for e in events if e.get("event") == "fact_drop_skipped"])

    def test_successful_replacement_removes_old(self):
        facts_apply.apply(self.owner, {"外甥女": "小满，上小学"}, origin="user")
        events = self._run(
            {}, "说错了，小满是男孩子",
            ({"小满": "男孩子，上小学", "外甥": "小满，男孩子，上小学"}, ["外甥女"]),
        )
        self.assertNotIn("外甥女", self.facts())
        self.assertIn("小满", self.facts())
        self.assertIn("fact_removed_stale", [e.get("event") for e in events])

    def test_different_people_sharing_a_char_not_deleted(self):
        facts_apply.apply(self.owner, {"小明的性别": "男孩"}, origin="user")
        events = self._run(
            {}, "说错了，小刚是男孩",
            ({"小刚的性别": "男孩"}, ["小明的性别"]),
        )
        self.assertIn("小明的性别", self.facts())     # 共享"小"不算同一实体
        self.assertIn("weak_link", [e.get("why") for e in events if e.get("event") == "fact_drop_skipped"])

    def test_same_person_different_attribute_not_deleted(self):
        facts_apply.apply(self.owner, {"小满的袜子": "蓝色"}, origin="user")
        events = self._run(
            {}, "看错了，小满的帽子是红色的",
            ({"小满的帽子": "红色"}, ["小满的袜子"]),
        )
        self.assertIn("小满的袜子", self.facts())     # 同人不同属性 → 不删
        self.assertIn("weak_link", [e.get("why") for e in events if e.get("event") == "fact_drop_skipped"])

    def test_cannot_pool_evidence_from_two_replacements(self):
        facts_apply.apply(self.owner, {"小满的生日": "五月"}, origin="user")
        self._run({}, "说错了，小满是男孩，哥哥生日是六月",
                  ({"小满性别": "男孩", "哥哥生日": "六月"}, ["小满的生日"]))
        self.assertIn("小满的生日", self.facts())

    def test_same_attribute_for_different_objects(self):
        facts_apply.apply(self.owner, {"小满的袜子颜色": "蓝色"}, origin="user")
        self._run({}, "看错了，小满的帽子是红色的",
                  ({"小满的帽子颜色": "红色"}, ["小满的袜子颜色"]))
        self.assertIn("小满的袜子颜色", self.facts())

    def test_shared_school_stage_does_not_link_relatives(self):
        facts_apply.apply(self.owner, {"外甥女": "小梅，上小学"}, origin="user")
        self._run({}, "说错了，小满是男孩，上小学",
                  ({"外甥": "小满，男孩，上小学"}, ["外甥女"]))
        self.assertIn("外甥女", self.facts())

    def test_partial_write_does_not_delete_old(self):
        facts_apply.apply(self.owner, {"外甥女": "小满，上小学"}, origin="user")
        # 只写入"小满"这个实体键，没有同属性的新事实 → 不删旧键
        events = self._run(
            {}, "说错了，小满是男孩子",
            ({"小满": "男孩子，上小学"}, ["外甥女"]),
        )
        self.assertIn("外甥女", self.facts())
        self.assertIn("weak_link", [e.get("why") for e in events if e.get("event") == "fact_drop_skipped"])


class FactOriginPerFactTest(_TempFacts):
    """P1-H.2：同一句里的多来源、多轮梦境 → 逐条判来源。"""

    def test_per_clause_origin(self):
        from simple_agent.agent import _origin_for_fact

        mixed = "梦里我养了一只狗叫冬瓜，但现实里我养的是猫叫咪咪"
        self.assertEqual(_origin_for_fact("狗的名字", "冬瓜", mixed), "dream")
        self.assertEqual(_origin_for_fact("猫的名字", "咪咪", mixed), "user")
        self.assertEqual(_origin_for_fact("假设的猫", "咪咪", "假设我养了一只猫叫咪咪"), "invented")

    def test_short_follow_up_inherits_previous_turn_origin(self):
        from simple_agent.agent import _origin_for_fact

        hist = [
            {"role": "user", "content": "昨晚我做了个梦，梦见自己养了一只狗"},
            {"role": "assistant", "content": "它叫什么呀？"},
        ]
        self.assertEqual(_origin_for_fact("狗的名字", "冬瓜", "冬瓜", hist), "dream")
        self.assertEqual(_origin_for_fact("狗的名字", "冬瓜", "冬瓜"), "user")

    def test_learn_facts_stores_per_fact_origin(self):
        import simple_agent.agent as A

        mixed = "梦里我养了一只狗叫冬瓜，但现实里我养的是猫叫咪咪"
        with mock.patch.object(A, "_extract_corrected_facts", return_value=({}, [])):
            A._learn_facts(
                {"facts": {"狗的名字": "冬瓜", "猫的名字": "咪咪"}},
                self.owner, "t-origin", lambda e: None, task=mixed,
            )
        f = self.facts()
        self.assertEqual(f["狗的名字"]["origin"], "dream")
        self.assertEqual(f["猫的名字"]["origin"], "user")


if __name__ == "__main__":
    unittest.main()
