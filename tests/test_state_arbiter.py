"""P1-B/C/D：每轮一次的有效状态仲裁 + 冲突压制 + 隔离（2026-12-17）。"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import state_arbiter  # noqa: E402


def _patches(shape="", soft="", proud="", tired="", cold=False, boundary=0):
    return [
        mock.patch("shape.block", return_value=shape),
        mock.patch("soft_ok.block", return_value=soft),
        mock.patch("proud.block", return_value=proud),
        mock.patch("proud.tick"),
        mock.patch("tired.block", return_value=tired),
        mock.patch("tired.tick"),
        mock.patch("cold_mood.get", return_value={"quote": "x"} if cold else None),
        mock.patch("boundary.level", return_value=boundary),
    ]


class ArbiterPriorityTest(unittest.TestCase):
    def setUp(self):
        import privacy_space
        import shutil  # noqa: F401

        self._tmp = tempfile.mkdtemp(prefix="arb-", dir=os.path.join(_ROOT, "test_sandbox_db"))
        self._ps = privacy_space
        self._orig_ps = privacy_space.STATE
        privacy_space.STATE = Path(self._tmp) / "privacy_space.json"

    def tearDown(self):
        import shutil

        self._ps.STATE = self._orig_ps
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _resolve(self, task="你好", crisis="", record=None, **pk):
        stack = _patches(**pk)
        for p in stack:
            p.start()
            self.addCleanup(p.stop)
        return state_arbiter.resolve("arb-owner", "arb-session", task, crisis_level=crisis, record=record)

    def test_style_order_and_cap(self):
        rec = []
        st = self._resolve(shape="[shape]", soft="[soft]", proud="[proud]", record=rec.append)
        self.assertEqual(st["text"], "[shape][soft]")    # 一轮最多两条
        self.assertEqual([e["kind"] for e in rec if e["event"] == "style_suggestion"], ["shape", "soft_ok"])

    def test_crisis_suppresses_everything_and_records_reason(self):
        rec = []
        st = self._resolve(task="想安静一会儿", crisis="risk", shape="[shape]", soft="[soft]", proud="[proud]", record=rec.append)
        self.assertEqual(st["text"], "")
        self.assertEqual(st["hints"]["quiet"], "")
        self.assertIn("crisis", st["states"])
        self.assertIn("shape:crisis", st["suppressed"])
        self.assertIn("quiet_hint:crisis", st["suppressed"])
        ev = [e for e in rec if e["event"] == "state_arbitration"]
        self.assertTrue(ev and ev[0]["crisis"] == "risk")
        self.assertNotIn("style_suggestion", [e["event"] for e in rec])

    def test_quiet_suppresses_style_and_records(self):
        rec = []
        st = self._resolve(task="就安静一会儿吧", shape="[shape]", soft="[soft]", proud="[proud]", record=rec.append)
        self.assertIn("想静静", st["hints"]["quiet"])
        self.assertEqual(st["text"], "")
        self.assertIn("quiet", st["states"])
        self.assertIn("shape:quiet", st["suppressed"])
        self.assertIn("quiet_ask", [e["event"] for e in rec])

    def test_cold_keeps_soft_ok_but_drops_shape_proud(self):
        st = self._resolve(shape="[shape]", soft="[soft]", proud="[proud]", cold=True)
        self.assertEqual(st["text"], "[soft]")
        self.assertIn("shape:cold", st["suppressed"])
        self.assertIn("proud:cold", st["suppressed"])

    def test_tired_drops_shape_tired_block_first(self):
        st = self._resolve(shape="[shape]", soft="[soft]", proud="[proud]", tired="[tired]")
        self.assertEqual(st["text"], "[tired][soft]")
        self.assertTrue(st["tired"])
        self.assertIn("shape:tired", st["suppressed"])

    def test_arbitration_event_has_no_private_text(self):
        rec = []
        self._resolve(task="明晚的事我想自己留着", record=rec.append)
        ev = [e for e in rec if e["event"] == "state_arbitration"][0]
        blob = json.dumps(ev, ensure_ascii=False)
        self.assertNotIn("明晚", blob)
        self.assertNotIn("自己留着", blob)


class PrivacyHintInArbiterTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="arb-", dir=os.path.join(_ROOT, "test_sandbox_db"))
        self._orig = None

    def tearDown(self):
        import privacy_space
        import shutil
        from pathlib import Path

        if self._orig is not None:
            privacy_space.STATE = self._orig
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_privacy_hint_suppresses_style_and_is_owner_scoped(self):
        import privacy_space

        self._orig = privacy_space.STATE
        privacy_space.STATE = Path(self._tmp) / "privacy_space.json"
        for p in _patches(shape="[shape]", soft="[soft]", proud="[proud]"):
            p.start()
            self.addCleanup(p.stop)
        st = state_arbiter.resolve("owner-a", "s", "明晚的事我想自己留着")
        self.assertTrue(st["privacy"])
        self.assertIn("别追问", st["hints"]["privacy"])
        self.assertEqual(st["text"], "")
        self.assertIn("shape:privacy", st["suppressed"])
        other = state_arbiter.resolve("owner-b", "s", "你好")
        self.assertNotIn("privacy", other["states"])


class ContextStateSuppressionTest(unittest.TestCase):
    def _build(self, state):
        import context_builder as CB

        return CB.ContextBuilder().build(
            task="在吗", history=[], observations=[], tool_desc="",
            session_id="arb-prompt", owner="arb-prompt-owner", state=state,
        )

    def test_crisis_suppresses_cold_block(self):
        import context_builder  # noqa: F401
        with mock.patch("cold_mood.block", return_value="<still_cold>STALE</still_cold>"):
            with_state = self._build({"crisis": True, "crisis_level": "risk"})
            without = self._build(None)
        self.assertNotIn("STALE", with_state)
        self.assertIn("STALE", without)


if __name__ == "__main__":
    unittest.main()
