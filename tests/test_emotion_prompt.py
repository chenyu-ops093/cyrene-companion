"""情绪提示里不能再带会被照抄的例句（2026-12-17 实测：每次都抄「人家陪着你就好，不说也行」）。"""

import inspect
import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")


class EmotionPromptTest(unittest.TestCase):
    def test_prompt_has_no_copyable_example_and_no_forced_echo(self):
        import simple_agent.agent as A

        src = inspect.getsource(A.react)
        self.assertNotIn("人家陪着你就好，不说也行", src)
        self.assertNotIn("先说出你从他哪句话里听到的", src)
        self.assertIn("不必每轮都先原样引他的话", src)
        self.assertIn("别每轮都用同一句开场或收尾", src)


if __name__ == "__main__":
    unittest.main()
