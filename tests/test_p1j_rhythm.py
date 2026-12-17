"""P1-J：自然节奏的几处——不照抄词汇表、想安静就应一声（2026-12-17）。"""

import inspect
import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")


class RhythmTest(unittest.TestCase):
    def test_style_card_has_no_copyable_filler_example(self):
        from pathlib import Path

        style = (Path(_ROOT) / "style.md").read_text(encoding="utf-8")
        self.assertNotIn("「诶？」", style)

    def test_quiet_ask_hint_is_wired(self):
        import simple_agent.agent as A
        import state_arbiter

        src = inspect.getsource(A.react)
        self.assertIn("_quiet_ask", src)
        self.assertIn("state_arbiter", src)
        arb = inspect.getsource(state_arbiter)
        self.assertIn("他想静静", arb)
        self.assertIn("不解释自己会怎么陪", arb)

    def test_quiet_ask_detection(self):
        import privacy_space
        from simple_agent.agent import _wants_quiet

        self.assertTrue(_wants_quiet("有点烦，不说原因"))
        self.assertTrue(_wants_quiet("就安静一会儿吧"))
        self.assertFalse(_wants_quiet("今天吃了面"))
        self.assertTrue(privacy_space.declines("明晚的事我想自己留着"))
        self.assertFalse(privacy_space.declines("就安静一会儿吧"))


if __name__ == "__main__":
    unittest.main()
