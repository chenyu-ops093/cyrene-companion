"""上一次说话：要给她真实的时间与内容（不许再说"这些天"）。"""

import os
import sys
import unittest
from unittest import mock

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import last_talk  # noqa: E402
import session_store  # noqa: E402

ROWS = [
    {"role": "user", "content": "抱抱昔涟", "created_at": "2026-12-15 15:12:11"},
    {"role": "assistant", "content": "来啦，花花这一声抱抱，人家把手臂张开等着呢♪[comfort]",
     "created_at": "2026-12-15 15:12:13"},
]


class LastTalkTest(unittest.TestCase):
    def _hint(self, rows=None, task=""):
        with mock.patch.object(session_store.store, "get_messages", return_value=list(rows or ROWS)):
            return last_talk.hint("sid-test", task)

    def test_has_real_time_and_content(self):
        out = self._hint()
        self.assertIn("2026-12-15 15:12", out)
        self.assertIn("星期二", out)
        self.assertIn("他上次说：「抱抱昔涟」", out)
        self.assertIn("你上次回：", out)

    def test_forbids_inflating_the_gap(self):
        out = self._hint()
        self.assertIn("不许把时间改大或改小", out)
        self.assertIn("这些天", out)   # 以"不许"的形式出现
        self.assertIn("别主动把", out)

    def test_skips_this_turn_message(self):
        rows = ROWS + [{"role": "user", "content": "我回来了", "created_at": "2026-12-15 19:30:00"}]
        out = self._hint(rows, task="我回来了")
        self.assertIn("抱抱昔涟", out)
        self.assertNotIn("2026-12-15 19:30", out)

    def test_sticker_code_becomes_words(self):
        rows = [{"role": "user", "content": "[bashful]", "created_at": "2026-12-15 18:31:21"}]
        out = self._hint(rows)
        self.assertIn("（发了个表情）", out)
        self.assertNotIn("[bashful]", out)


    def test_current_id_wins_over_augmented_prompt(self):
        import timegap

        rows = ROWS + [{"role": "user", "content": "我回来了", "turn_id": "now",
                        "created_at": "2026-12-15 19:30:00"}]
        with mock.patch.object(session_store.store, "get_messages", return_value=rows):
            text = "我回来了\\n【提示】附加内容"
            self.assertEqual(last_talk.info("s", text, "now")["his"], "抱抱昔涟")
            self.assertEqual(timegap.since_last("s", text, "now")["who"], "人家主动说的")

    def test_repeated_text_from_other_turn_is_preserved(self):
        from timegap import previous_rows

        old = {"role": "user", "content": "我回来了", "turn_id": "old"}
        new = dict(old, turn_id="new")
        self.assertEqual(previous_rows([old, new], "我回来了", "new"), [old])
        self.assertEqual(previous_rows([old], "我回来了", "new"), [old])
        self.assertEqual(previous_rows([old, new], "我回来了", None), [old])
        reply = dict(old, role="assistant")
        self.assertEqual(previous_rows([reply], "我回来了", None), [reply])

if __name__ == "__main__":
    unittest.main()
