"""歌词命中：短输入（表情暗号/单个词）不许模糊命中。"""

from __future__ import annotations

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import lyrics  # noqa: E402


class LyricMatchTest(unittest.TestCase):
    def test_sticker_code_is_not_a_lyric(self):
        """【love】 之前会撞上英文歌词里的 Love，把整首歌注入进去。"""
        for text in ("【love】", "[love]", "love"):
            with self.subTest(text=text):
                self.assertIsNone(lyrics.find_by_line(text), text)

    def test_real_line_still_matches(self):
        got = lyrics.find_by_line("曾许下心愿 等待你 的出现")
        self.assertIsNotNone(got)
        self.assertEqual(got[0], "昔涟")

    def test_song_name_still_matches(self):
        self.assertEqual(lyrics.find_by_name("唱一下昔涟"), "昔涟")


if __name__ == "__main__":
    unittest.main()
