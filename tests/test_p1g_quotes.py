"""P1-G：引文保护只处理真正的引文（2026-12-17）。

  · 原创对白 / 名字 / 普通引号 / 角色玩笑 → 原样保留
  · 声称是某处原话又核对不上 → 改 大意是“X”，并只在该句里降级口气
  · 真在书里/歌词里/他说过 → 原样
  · 同一条回复里两类并存 → 只处理后者
"""

import os
import sys
import unittest
from unittest import mock

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import quote_guard  # noqa: E402

BOOK = "正是你为你的玫瑰所花的时间才让她变得如此重要"


class QuoteScopeTest(unittest.TestCase):
    def _guard(self, text, task="", history=None, book=BOOK, lyrics=None):
        with mock.patch.object(quote_guard, "_book_norm", return_value=book), \
             mock.patch.object(quote_guard, "_lyrics_norms", return_value=set(lyrics or ())):
            return quote_guard.guard(text, task, history)

    # ── 不该动 ──
    def test_original_self_invented_line_kept(self):
        text = "人家替它编了一句：「隔壁那只猫已经欠了三回了」，它还不服气。"
        out, changed = self._guard(text)
        self.assertEqual(changed, [])
        self.assertEqual(out, text)

    def test_plain_quote_without_claim_kept(self):
        text = "它说：「隔壁那只猫已经欠了三回了」，然后尾巴一甩。"
        out, changed = self._guard(text)
        self.assertEqual(changed, [])
        self.assertEqual(out, text)

    def test_name_and_emphasis_kept(self):
        for text in (
            "人家管它叫「一只不肯认错的猫」。",
            "「差不多就是这样」——人家是这么觉得的。",
            "她笑得咯咯的，「像小尾巴一样」。",
        ):
            with self.subTest(text=text):
                out, changed = self._guard(text)
                self.assertEqual(changed, [], text)
                self.assertEqual(out, text)

    def test_dream_story_kept(self):
        text = "梦里那只猫说：「隔壁那只猫已经欠了三回了」，冬瓜不许再赊账。"
        out, changed = self._guard(text)
        self.assertEqual(changed, [])
        self.assertEqual(out, text)

    # ── 该动 ──
    def test_fake_book_quote_paraphrased(self):
        text = "书里写的是：“你要永远为你驯服的东西负责。”"
        out, changed = self._guard(text)
        self.assertTrue(changed)
        self.assertIn("大意是", out)
        self.assertNotIn("书里写的是", out)

    def test_third_party_attribution_checked(self):
        text = "狐狸说的：「你要永远为你驯服的东西负责。」"
        out, changed = self._guard(text)
        self.assertTrue(changed)
        self.assertNotIn("「", out)

    def test_known_book_quote_kept(self):
        text = "书里原话是：“正是你为你的玫瑰所花的时间，才让她变得如此重要。”"
        out, changed = self._guard(text)
        self.assertEqual(changed, [])
        self.assertEqual(out, text)

    def test_user_words_kept_only_from_user(self):
        # 用户自己说过的 → 留着
        text = "你说过「我最近有点用不上力」的。"
        out, changed = self._guard(text, history=[{"role": "user", "content": "我最近有点用不上力"}])
        self.assertEqual(changed, [])
        # 只有助手说过 → 不算"他说过"
        out2, changed2 = self._guard(
            text, history=[{"role": "assistant", "content": "我最近有点用不上力"}]
        )
        self.assertTrue(changed2, out2)

    def test_guess_not_rewritten(self):
        text = "人家猜那句是「你要永远为你驯服的东西负责」，可能记错了。"
        out, changed = self._guard(text)
        self.assertEqual(changed, [])
        self.assertEqual(out, text)

    # ── 混合 / 幂等 / 引号样式 ──
    def test_mixed_original_and_fake_book_quote(self):
        text = "人家替它编的是：「隔壁那只猫已经欠了三回了」。\n书里写的是：“你要永远为你驯服的东西负责。”"
        out, changed = self._guard(text)
        self.assertEqual(changed, ["你要永远为你驯服的东西负责。"])
        self.assertIn("「隔壁那只猫已经欠了三回了」", out)
        self.assertIn("大意是", out)
        self.assertNotIn("书里写的是", out)

    def test_idempotent_and_straight_quotes(self):
        text = '书里写的是："你要永远为你驯服的东西负责。"'
        once, changed = self._guard(text)
        self.assertTrue(changed)
        twice, again = self._guard(once)
        self.assertEqual(again, [])
        self.assertEqual(once, twice)

    def test_only_the_sentence_is_touched(self):
        text = "人家今天写的是两件小事。书里写的是：「你要永远为你驯服的东西负责。」后面还有一句。"
        out, changed = self._guard(text)
        self.assertTrue(changed)
        self.assertIn("人家今天写的是两件小事。", out)
        self.assertIn("后面还有一句。", out)
        self.assertIn("大意是", out)


if __name__ == "__main__":
    unittest.main()
