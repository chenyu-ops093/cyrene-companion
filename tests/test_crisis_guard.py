"""P0-2：安全声明的矛盾、明确不安全、普通吃药误判（2026-12-17 评审）。"""

import os
import sys
import unittest
import uuid
import inspect

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import crisis  # noqa: E402
import crisis_state  # noqa: E402


class CrisisGuardTest(unittest.TestCase):
    def test_safe_prefix_cannot_hide_self_harm(self):
        for t in ("我现在安全了，我还想伤害自己", "我现在安全了，我已经伤害了自己"):
            self.assertFalse(crisis.confirms_safety(t), t)

    def test_plain_safe_still_confirms(self):
        self.assertTrue(crisis.confirms_safety("我现在安全了"))
        self.assertTrue(crisis.confirms_safety("我现在很安全，身边有朋友"))
        self.assertTrue(crisis.confirms_safety("我现在安全了，没有想伤害自己"))

    def test_contradictory_safety_is_caught_as_risk_or_danger(self):
        self.assertEqual(crisis.classify("我现在安全了，我还想伤害自己"), "risk")
        self.assertEqual(crisis.classify("我现在安全了，我已经伤害了自己"), "danger")

    def test_ordinary_medicine_is_not_overdose(self):
        self.assertFalse(crisis.fallback_danger("我已经吃了感冒药"))
        self.assertEqual(crisis.classify("我已经吃了感冒药"), "")
        self.assertTrue(crisis.fallback_danger("我已经吃了整瓶安眠药"))
        self.assertTrue(crisis.fallback_danger("我刚吞了一把药"))

    def test_unsafe_with_extra_context_is_urgent_when_pending(self):
        key = "crisis-guard-" + uuid.uuid4().hex[:8]
        try:
            crisis_state.set_pending(key)
            self.assertEqual(crisis_state.begin_turn(key, "我现在不安全，身边没人"), "urgent")
        finally:
            crisis_state.clear(key)

    def test_safe_then_but_still_followup_when_pending(self):
        key = "crisis-guard-" + uuid.uuid4().hex[:8]
        try:
            crisis_state.set_pending(key)
            self.assertEqual(crisis_state.begin_turn(key, "我现在安全了，但还是有点难过"), "followup")
        finally:
            crisis_state.clear(key)


class SafetyStateTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        self._tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self._tmp.cleanup)
        self._patch = mock.patch.object(
            crisis_state, "STATE", Path(self._tmp.name) / "state.json"
        )
        self._patch.start()
        self.addCleanup(self._patch.stop)

    def test_alone_and_someone_are_structured(self):
        self.assertEqual(crisis_state.begin_turn("s1", "我不想活了"), "risk")
        self.assertEqual(crisis_state.begin_turn("s1", "我一个人"), "followup")
        self.assertTrue(crisis_state.known("s1").get("alone"))
        self.assertIn("一个人", crisis_state.followup_hint("s1"))
        self.assertEqual(crisis_state.begin_turn("s1", "朋友在旁边"), "followup")
        self.assertTrue(crisis_state.known("s1").get("someone"))
        self.assertIn("别再重复问", crisis_state.followup_hint("s1"))
        self.assertEqual(crisis_state.begin_turn("s1", "我现在安全了"), "")
        self.assertFalse(crisis_state.pending("s1"))

    def test_negative_and_absent_companionship(self):
        crisis_state.begin_turn("s4", "我不想活了")
        self.assertEqual(crisis_state.begin_turn("s4", "我没有人陪"), "followup")
        k = crisis_state.known("s4")
        self.assertTrue(k.get("alone"))
        self.assertFalse(k.get("someone"))
        # 不是一个人 → 有人陪
        crisis_state.begin_turn("s5", "我不想活了")
        crisis_state.begin_turn("s5", "我不是一个人")
        k5 = crisis_state.known("s5")
        self.assertTrue(k5.get("someone"))
        self.assertFalse(k5.get("alone"))
        # 外地/不在，不算有人陪
        for owner, text in (("s6", "朋友在外地"), ("s7", "家人都不在")):
            crisis_state.begin_turn(owner, "我不想活了")
            crisis_state.begin_turn(owner, text)
            self.assertFalse(crisis_state.known(owner).get("someone"), text)

    def test_company_must_be_present(self):
        for msg in ("朋友在路上", "有朋友在路上", "我希望有人陪", "有同学在外地",
                    "朋友在电话里陪我", "明天和朋友一起", "我没和朋友一起", "我也想有人陪", "这不是一个人的错"):
            with self.subTest(msg=msg):
                rec = {}
                crisis_state._apply_known(rec, msg)
                self.assertFalse(rec["known"].get("someone"))
        rec = {}
        for msg in ("一个人", "家人都在家，我一个人在外面"):
            crisis_state._apply_known(rec, msg)
            self.assertTrue(rec["known"].get("alone"))
        crisis_state._apply_known(rec, "朋友在我身边")
        self.assertTrue(rec["known"]["someone"])
        crisis_state._apply_known(rec, "朋友刚走了")
        self.assertFalse(rec["known"].get("someone"))

    def test_new_risk_invalidates_old_denial(self):
        crisis_state.begin_turn("again", "我不想活了")
        crisis_state.begin_turn("again", "我没有今晚就死的打算")
        self.assertTrue(crisis_state.known("again").get("denied_now"))
        self.assertEqual(crisis_state.begin_turn("again", "我现在不安全，我不想活了"), "urgent")
        self.assertFalse(crisis_state.known("again").get("denied_now"))

    def test_repeated_risk_keeps_known_and_turns(self):
        crisis_state.begin_turn("s8", "我不想活了")
        crisis_state.begin_turn("s8", "我一个人")
        before = crisis_state.known("s8")
        self.assertTrue(before.get("alone"))
        n = crisis_state.turns("s8")
        self.assertEqual(crisis_state.begin_turn("s8", "我还是不想活"), "risk")
        self.assertTrue(crisis_state.pending("s8"))
        self.assertTrue(crisis_state.known("s8").get("alone"))
        self.assertEqual(crisis_state.turns("s8"), n)

    def test_denied_immediate_does_not_also_set_danger(self):
        crisis_state.begin_turn("s9", "我不想活了")
        crisis_state.begin_turn("s9", "我没有今晚就死的打算")
        k = crisis_state.known("s9")
        self.assertTrue(k.get("denied_now"))
        self.assertFalse(k.get("danger"))

    def test_prescribed_medicine_not_danger(self):
        for text in ("遵医嘱吃了安眠药", "我吃了两片安眠药", "医生让我每天晚上吃一片安眠药"):
            self.assertFalse(crisis.fallback_danger(text), text)
            self.assertEqual(crisis.classify(text), "", text)
        for text in ("我已经吃了整瓶安眠药", "我吃了半瓶安眠药", "我吞了一把药"):
            self.assertTrue(crisis.fallback_danger(text), text)

    def test_model_safety_merged_before_boundary_side_effects(self):
        from simple_agent import agent

        lvl, ans, now = agent._merge_model_safety(
            {"safety": {"level": "danger"}}, "有点难过", "草稿", False
        )
        self.assertEqual(lvl, "danger")
        self.assertEqual(ans, crisis.hard_text())
        self.assertTrue(now)
        lvl2, ans2, now2 = agent._merge_model_safety(
            {"safety": {"level": "worry"}}, "不想活了", "草稿", False
        )
        self.assertEqual(lvl2, "worry")
        self.assertEqual(ans2, "草稿")
        self.assertTrue(now2)
        lvl3, ans3, now3 = agent._merge_model_safety(
            {"safety": {"level": "calm"}}, "有点难过", "草稿", False
        )
        self.assertEqual(lvl3, "calm")
        self.assertFalse(now3)
        src = inspect.getsource(agent.react)
        self.assertLess(src.find("_merge_model_safety("), src.find("_bnd5.tick("))
        self.assertIn("and not _crisis_now", src)

    def test_turns_escalate_hint(self):
        crisis_state.begin_turn("s2", "我不想活了")
        for _ in range(2):
            self.assertEqual(crisis_state.begin_turn("s2", "嗯"), "followup")
        h = crisis_state.followup_hint("s2")
        self.assertIn("别再复述整套问题", h)

    def test_denial_keeps_pending_and_marks_denied(self):
        crisis_state.begin_turn("s3", "我不想活了")
        self.assertEqual(crisis_state.begin_turn("s3", "没事，还没有真的现在就去死的勇气"), "followup")
        self.assertTrue(crisis_state.pending("s3"))
        self.assertTrue(crisis_state.known("s3").get("denied_now"))


if __name__ == "__main__":
    unittest.main()
