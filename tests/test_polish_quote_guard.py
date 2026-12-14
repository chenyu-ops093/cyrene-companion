"""回归：润色不许把草稿删空 / 书里的引文没收录就改说"大意是"。

    python -m unittest tests.test_polish_quote_guard -v
"""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import polish_guard  # noqa: E402
import quote_guard  # noqa: E402

DRAFT = (
    "人家记得的是，梦里的神明说过——世界是从一枚种子里发芽的。"
    "那枚种子长成了翁法罗斯，岁月是它沐浴光的枝叶。"
    "远呀，远得人家想起它的时候，先想起的是一点光，不是路。"
)
POLISHED = "很远的地方呀……人家想起它，先想起的是一点光，不是路。"


class PolishGuardTest(unittest.TestCase):
    def test_detects_emptied_answer(self):
        self.assertTrue(polish_guard.content_loss(DRAFT, POLISHED))

    def test_keeps_a_legitimate_shortening(self):
        draft = "风大的话，快进来坐呀。人家这儿刚拖过地，还留着一点凉气，不过待一会儿就暖了♪"
        polished = "风大的话快进来坐呀，人家这儿刚拖过地，待一会儿就暖了♪"
        self.assertFalse(polish_guard.content_loss(draft, polished))

    def test_short_draft_is_ignored(self):
        self.assertFalse(polish_guard.content_loss("人家在呢。", "在。"))

    def test_repolish_kept_content_wins(self):
        better = (
            "人家记得，世界是从一枚种子里发芽的。那枚种子长成了翁法罗斯，"
            "岁月是它沐浴光的枝叶。远呀，人家想起它，先想起的是一点光。"
        )
        got, why = polish_guard.keep_content(DRAFT, POLISHED, lambda extra: better)
        self.assertEqual(why, "repolish")
        self.assertEqual(got, better)

    def test_falls_back_to_draft_when_repolish_still_short(self):
        got, why = polish_guard.keep_content(DRAFT, POLISHED, lambda extra: "太短了。")
        self.assertEqual(why, "draft")
        self.assertEqual(got, DRAFT)

    def test_meta_leak_never_goes_out(self):
        draft = "诶……这个人家得慢半拍。人家是昔涟呀，这会儿坐在这儿跟你说话的，就是人家。真的假的，人家不太想争。"
        got, why = polish_guard.keep_content(draft, "人家是昔涟呀。", None)
        self.assertNotIn("慢半拍", got)
        self.assertIn(why, {"keep_short", "draft"})


class QuoteGuardTest(unittest.TestCase):
    def _guard(self, text, task="", history=None, book="正是你为你的玫瑰所花的时间才让她变得如此重要"):
        with mock.patch.object(quote_guard, "_book_norm", return_value=book), \
             mock.patch.object(quote_guard, "_lyrics_norms", return_value=set()):
            return quote_guard.guard(text, task, history)

    def test_known_book_sentence_stays(self):
        text = "人家抄下来的，只有「正是你为你的玫瑰所花的时间，才让她变得如此重要」这一句。"
        out, changed = self._guard(text)
        self.assertEqual(changed, [])
        self.assertEqual(out, text)

    def test_unknown_sentence_becomes_paraphrase(self):
        text = "狐狸说的：「你要永远为你驯服的东西负责。」"
        out, changed = self._guard(text)
        self.assertTrue(changed)
        self.assertIn("大意是", out)
        self.assertNotIn("「", out)

    def test_his_own_words_are_not_paraphrased(self):
        text = "你说「我今天有点累」，人家记得。"
        out, changed = self._guard(
            text, history=[{"role": "user", "content": "其实我今天有点累，也不太想说话。"}]
        )
        self.assertEqual(changed, [])
        self.assertEqual(out, text)

    def test_short_quote_is_left_alone(self):
        text = "人家叫一声「昔涟」，就应你。"
        out, changed = self._guard(text)
        self.assertEqual(changed, [])

    def test_idempotent(self):
        text = "狐狸说的：「你要永远为你驯服的东西负责。」"
        once, _ = self._guard(text)
        twice, changed = self._guard(once)
        self.assertEqual(changed, [])
        self.assertEqual(once, twice)

    # ── 2026-12-14 补：另外两种引号 + 口气降级 ──
    def test_curly_quotes_are_checked(self):
        text = "书里写的是：“你要永远为你驯服的东西负责。”"
        out, changed = self._guard(text)
        self.assertTrue(changed, out)
        self.assertIn("大意是", out)
        self.assertTrue(out.startswith("大意是"), out)
        self.assertNotIn("原话", out)

    def test_straight_quotes_are_checked(self):
        text = '书里写的是："你要永远为你驯服的东西负责。"'
        out, changed = self._guard(text)
        self.assertTrue(changed, out)
        self.assertIn("大意是", out)

    def test_claim_words_downgraded(self):
        text = "书里原话是：“你要永远为你驯服的东西负责。”"
        out, changed = self._guard(text)
        self.assertTrue(changed, out)
        self.assertIn("大意是", out)
        self.assertNotIn("原话是", out)

    def test_curly_quotes_idempotent(self):
        text = "书里写的是：“你要永远为你驯服的东西负责。”"
        once, _ = self._guard(text)
        twice, changed = self._guard(once)
        self.assertEqual(changed, [])
        self.assertEqual(once, twice)

    def test_known_book_sentence_in_curly_quotes_stays(self):
        text = "人家抄下的书里原话是——“正是你为你的玫瑰所花的时间，才让她变得如此重要。”"
        out, changed = self._guard(text)
        self.assertEqual(changed, [])
        self.assertEqual(out, text)


if __name__ == "__main__":
    unittest.main()
