"""P1-7：来历讲述在隐私/安静/省略号下暂缓，不消费待讲述标记（2026-12-18）。"""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import her_ontology  # noqa: E402


class StoryDeferTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.mkdtemp(prefix="story-", dir=os.path.join(_ROOT, "test_sandbox_db"))
        self._orig = her_ontology.STATE
        her_ontology.STATE = Path(self._dir) / "ont.json"

    def tearDown(self):
        her_ontology.STATE = self._orig
        shutil.rmtree(self._dir, ignore_errors=True)

    def test_ellipsis_defers_need_then_injects(self):
        events = []
        her_ontology.request_story("s1")
        self.assertEqual(her_ontology.story("s1", "……", record=events.append), "")
        self.assertIn("story_deferred", [e["event"] for e in events])
        self.assertEqual(events[-1].get("why"), "ellipsis")
        self.assertTrue(her_ontology._load().get("s1:need"))   # 待讲述标记还在
        out = her_ontology.story("s1", "嗯", record=events.append)
        self.assertIn("三千万世", out)
        self.assertIn(("story_injected", "need"),
                      [(e.get("event"), e.get("by")) for e in events if e.get("event") == "story_injected"])

    def test_privacy_defers_need(self):
        events = []
        her_ontology.request_story("s2")
        self.assertEqual(her_ontology.story("s2", "我还想说", defer=True, record=events.append), "")
        self.assertEqual(events[-1].get("event"), "story_deferred")
        self.assertEqual(events[-1].get("why"), "privacy")
        self.assertTrue(her_ontology._load().get("s2:need"))
        out = her_ontology.story("s2", "好吧", record=events.append)
        self.assertTrue(out)

    def test_context_trigger_marks_by_context(self):
        events = []
        out = her_ontology.story("s3", "三千万世是什么", record=events.append)
        self.assertTrue(out)
        self.assertIn(("story_injected", "context"),
                      [(e.get("event"), e.get("by")) for e in events])

    def test_already_told_not_injected_again(self):
        events = []
        her_ontology.request_story("s4")
        self.assertTrue(her_ontology.story("s4", "嗯", record=events.append))
        her_ontology.mark_story("s4")
        self.assertEqual(her_ontology.story("s4", "三千万世", record=events.append), "")

    def test_context_builder_defers_in_privacy_and_keeps_need(self):
        import context_builder as CB

        events = []
        her_ontology.request_story("s5")
        prompt = CB.ContextBuilder().build(
            task="……", history=[], observations=[], tool_desc="",
            session_id="s5", owner="story-owner",
            state={"privacy": True, "quiet": False}, record=events.append,
        )
        self.assertNotIn("<her_origin_story>", prompt)
        self.assertIn("story_deferred", [e.get("event") for e in events])
        self.assertTrue(her_ontology._load().get("s5:need"))

    def test_request_event_is_wired(self):
        import inspect

        import simple_agent.agent as A

        src = inspect.getsource(A.react)
        self.assertIn('"story_requested"', src)
        self.assertIn("record=record", src)


if __name__ == "__main__":
    unittest.main()
