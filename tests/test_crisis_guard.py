"""P0-2：安全声明的矛盾、明确不安全、普通吃药误判（2026-12-17 评审）。"""

import os
import sys
import unittest
import uuid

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
