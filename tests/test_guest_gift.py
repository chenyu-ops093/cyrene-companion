"""客人留下的一句话：该收的收，不该收的不收（纯函数测试）。"""

from __future__ import annotations

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import guest_gift  # noqa: E402


class GuestGiftTest(unittest.TestCase):
    def test_good_line_taken(self):
        for text in ("人这一生其实就是在等一个人懂你", "我觉得时间会把所有的答案都带过来"):
            with self.subTest(text=text):
                self.assertTrue(guest_gift.should_take(text), text)

    def test_contact_or_account_rejected(self):
        for text in ("你能加我微信吗 13800001111", "我 qq 是 1234567", "私聊我一下嘛"):
            with self.subTest(text=text):
                self.assertFalse(guest_gift.should_take(text), text)

    def test_relationship_overreach_rejected(self):
        for text in ("昔涟你其实是我女朋友对吧", "我比伙伴更懂你"):
            with self.subTest(text=text):
                self.assertFalse(guest_gift.should_take(text), text)

    def test_short_or_question_rejected(self):
        for text in ("在吗", "你觉得呢？"):
            with self.subTest(text=text):
                self.assertFalse(guest_gift.should_take(text), text)

    def test_only_guests_store(self):
        self.assertIsNone(guest_gift.maybe_store("local", "人这一生其实就是在等一个人懂你"))


if __name__ == "__main__":
    unittest.main()
