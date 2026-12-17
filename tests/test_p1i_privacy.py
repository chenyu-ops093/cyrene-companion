"""P1-I：他没想讲的私事——不追问、不猜、不暗示（只提醒，不硬改）。"""

import inspect
import os
import sys
import unittest
from datetime import datetime, timedelta
from unittest import mock

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import privacy_space  # noqa: E402


class PrivacyHintTest(unittest.TestCase):
    def setUp(self):
        self._tmp = os.path.join(_ROOT, "test_sandbox_db", f"p1i-{os.getpid()}.json")
        self._orig = privacy_space.STATE
        privacy_space.STATE = type(self._orig)(self._tmp)
        try:
            os.remove(self._tmp)
        except OSError:
            pass

    def tearDown(self):
        privacy_space.STATE = self._orig
        try:
            os.remove(self._tmp)
        except OSError:
            pass

    def test_decline_detection(self):
        for t in ("明晚的事我想自己留着", "这件事我不想说", "先不聊这个", "保密啦"):
            self.assertTrue(privacy_space.declines(t), t)
        for t in ("今天有点累", "晚上吃了面", "你帮我看看这个"):
            self.assertFalse(privacy_space.declines(t), t)

    def test_note_then_hint_and_expiry(self):
        privacy_space.note("u1", "明晚的事我想自己留着")
        h = privacy_space.hint("u1")
        self.assertIn("别追问", h)
        self.assertIn("心虚", h)          # 是"别猜心虚"，不是给她猜
        self.assertNotIn("明晚", h)        # 不记原话，免得变成新的复述素材
        self.assertEqual(privacy_space.hint("u2"), "")
        # 过期
        later = datetime.now() + timedelta(minutes=privacy_space.TTL_MINUTES + 1)
        self.assertEqual(privacy_space.hint("u1", now=later), "")

    def test_no_note_when_not_declined(self):
        privacy_space.note("u1", "今天吃了面")
        self.assertEqual(privacy_space.hint("u1"), "")

    def test_new_decline_phrasings(self):
        for t in ("去哪里就不说了。", "这个让我留一点自己的空间吧。", "那件事我就先不讲了"):
            self.assertTrue(privacy_space.declines(t), t)

    def test_release_clears_state(self):
        privacy_space.note("u1", "明晚的事我想自己留着")
        self.assertTrue(privacy_space.active("u1"))
        self.assertEqual(privacy_space.note("u1", "算了，我还是想告诉你"), "released")
        self.assertEqual(privacy_space.hint("u1"), "")

    def test_scope_isolation_private_and_group(self):
        privacy_space.note("u1", "那封信的内容我不想讲", scope="qq_p1")
        self.assertNotEqual(privacy_space.hint("u1", scope="qq_p1"), "")
        self.assertEqual(privacy_space.hint("u1", scope="qq_g2"), "")
        self.assertEqual(privacy_space.hint("u2", scope="qq_p1"), "")

    def test_topic_scope_for_recall(self):
        privacy_space.note("u1", "那封信的内容我不想讲", scope="s1")
        self.assertTrue(privacy_space.relates("u1", "那封信的事后来怎么样了", scope="s1"))
        self.assertFalse(privacy_space.relates("u1", "你还记得我上次说的那只猫吗？", scope="s1"))
        self.assertFalse(privacy_space.relates("u1", "那封信的事", scope="s2"))

    def test_no_guess_is_not_privacy(self):
        privacy_space.note("u1", "别猜我藏了事，我真的只是没说而已")
        h = privacy_space.hint("u1")
        self.assertIn("别替他编没说出口的动机", h)
        self.assertIn("别猜", h)
        self.assertFalse(privacy_space.active("u1", kind="privacy"))
        self.assertTrue(privacy_space.active("u1", kind="no_guess"))

    def test_wiring_in_agent(self):
        import simple_agent.agent as A
        import state_arbiter

        src = inspect.getsource(A.react)
        self.assertIn("state_arbiter", src)
        self.assertIn("_privacy_hint", src)
        self.assertIn("privacy_hint", src)
        self.assertIn("privacy_space", inspect.getsource(state_arbiter))


if __name__ == "__main__":
    unittest.main()
