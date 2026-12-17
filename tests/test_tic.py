"""口头禅检测：她反复用同一句话时要能抓到（纯函数测试）。"""

from __future__ import annotations

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import her_tic  # noqa: E402


class TicTest(unittest.TestCase):
    def test_catch_repeated_phrase(self):
        lines = [
            "这些人家都记得，只是讲起来心里还是会沉一下。余下的空白，人家陪你慢慢写。",
            "冷就多穿一件呀。余下的空白，咱们就从今晚这一页一起写吧。",
        ]
        got = her_tic.catchphrase(lines)
        self.assertIn("余下的空白", got)

    def test_normal_talk_no_tic(self):
        self.assertEqual(her_tic.catchphrase(["在呀，人家一直都在呢。", "今天好冷，多穿一点。"]), "")

    def test_hint_mentions_the_phrase(self):
        hint = her_tic.hint(["余下的空白，人家陪你慢慢写。", "余下的空白，就从今晚开始吧。"])
        self.assertIn("余下的空白", hint)
        self.assertIn("换个讲法", hint)

    def test_transition_word_once_is_reminded(self):
        hint = her_tic.hint(["今天好累呀。倒是你呢，累不累？"])
        self.assertIn("倒是你", hint)
        self.assertIn("保留", hint)      # 建议口吻，不硬删
        self.assertIn("倒是你", her_tic.transition_hint(["今天好累呀。倒是你呢"]))

    def test_weak_transition_needs_two(self):
        self.assertEqual(her_tic.transition_hint(["不过今天有点冷。"]), "")
        self.assertNotEqual(her_tic.transition_hint(["不过今天有点冷。", "不过人家也还好。"]), "")

    def test_stopword_heavy_sentence_is_still_caught(self):
        # 安静场景里她连着说「人家就在这儿，不说话啦♪」——只因含「人家」就被放过
        got = her_tic.catchphrase([
            "嗯。人家就在这儿，不说话啦♪",
            "嗯。人家就在这儿，不催你，也不问啦♪",
        ])
        self.assertIn("人家就在这儿", got)

    def test_generic_only_overlap_still_ignored(self):
        self.assertEqual(
            her_tic.catchphrase(["人家觉得今天有点累。", "人家觉得你说得对。"]), ""
        )


if __name__ == "__main__":
    unittest.main()
