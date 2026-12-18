"""P2-B：她自己的窗台薄荷——意向/实际/想象分开、跨天接续、允许没变化、隔离与并发。"""

import importlib.util
import os
import shutil
import sys
import tempfile
import threading
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import her_life  # noqa: E402


class PlantTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.mkdtemp(prefix="p2b-", dir=os.path.join(_ROOT, "test_sandbox_db"))
        self._orig = her_life.PLANT_FILE
        her_life.PLANT_FILE = Path(self._dir) / "her_plant.json"
        self.d0 = date(2026, 12, 18)

    def tearDown(self):
        her_life.PLANT_FILE = self._orig
        shutil.rmtree(self._dir, ignore_errors=True)

    def _d(self, n):
        return (self.d0 + timedelta(days=n)).isoformat()

    def test_intent_is_not_actual(self):
        s = her_life.plant_intent(self._d(0))
        self.assertEqual(s["planted_on"], "")
        self.assertTrue(s["intent_on"])
        kinds = [e["kind"] for e in s["events"]]
        self.assertEqual(kinds, ["intent"])
        r = her_life.plant_render(self._d(0))
        self.assertIn("还只是打算", r)
        self.assertIn("没种下", r)

    def test_cross_day_and_allow_no_change(self):
        her_life.plant_intent(self._d(0))
        her_life.plant_plant(self._d(0))
        s1 = her_life.plant_check(self._d(1))
        self.assertEqual(s1["last_stage"], "还没动静")
        s2 = her_life.plant_check(self._d(2))
        self.assertEqual(s2["last_stage"], "还没动静")        # 允许没变化
        s3 = her_life.plant_check(self._d(4))
        self.assertEqual(s3["last_stage"], "土还是原样，没有变化")
        s4 = her_life.plant_check(self._d(8))
        self.assertIn(s4["last_stage"], ("冒了一点芽", "没有发芽"))
        # 同一天重复看，不重复写事件
        n = len(s4["events"])
        s5 = her_life.plant_check(self._d(8))
        self.assertEqual(len(s5["events"]), n)

    def test_imagination_kept_separate(self):
        her_life.plant_plant(self._d(0))
        her_life.plant_imagine(self._d(1), "想象它冒出了两片小叶子")
        s = her_life.plant_state()
        self.assertTrue(any(x["kind"] == "imagined" for x in s["imagined"]))
        self.assertFalse(any("两片小叶子" in e["text"] for e in s["events"]))
        r = her_life.plant_render(self._d(2))
        self.assertIn("只是想象", r)

    def test_state_survives_fresh_module_load(self):
        her_life.plant_plant(self._d(0))
        her_life.plant_check(self._d(2))
        spec = importlib.util.spec_from_file_location("her_life_fresh", _ROOT + "/her_life.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.PLANT_FILE = her_life.PLANT_FILE
        s = mod.plant_state()
        self.assertEqual(s["planted_on"], self._d(0))
        self.assertEqual(s["last_stage"], "还没动静")

    def test_concurrent_imagination_writes_are_not_lost(self):
        her_life.plant_plant(self._d(0))
        errors = []

        def add(i):
            try:
                her_life.plant_imagine(self._d(1), f"想象 {i}")
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        ts = [threading.Thread(target=add, args=(i,)) for i in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(errors, [])
        s = her_life.plant_state()
        self.assertEqual(len(s["imagined"]), 4)

    def test_visibility_same_for_every_user_and_no_private_data(self):
        her_life.plant_plant(self._d(0))
        a = her_life.plant_render(self._d(2), owner="alice")
        b = her_life.plant_render(self._d(2), owner="bob")
        self.assertEqual(a, b)
        raw = her_life.PLANT_FILE.read_text(encoding="utf-8")
        self.assertNotIn("alice", raw)
        self.assertNotIn("bob", raw)

    def test_prompt_injection_only_when_asked_about_plant(self):
        import context_builder as CB
        import her_day

        her_life.plant_plant(self._d(0))
        her_life.plant_check(self._d(2))
        common = [
            mock.patch.object(her_life, "render_life", return_value=""),
            mock.patch.object(her_day, "render", return_value=""),
        ]
        for p in common:
            p.start()
            self.addCleanup(p.stop)
        cb = CB.ContextBuilder()
        asked = cb.build(task="你种的薄荷发芽了吗？", history=[], observations=[], tool_desc="",
                         session_id="p2b-s", owner="p2b-o")
        other = cb.build(task="今天天气怎么样？", history=[], observations=[], tool_desc="",
                         session_id="p2b-s", owner="p2b-o")
        self.assertIn("窗台上那盆薄荷", asked)
        self.assertNotIn("窗台上那盆薄荷", other)


if __name__ == "__main__":
    unittest.main()
