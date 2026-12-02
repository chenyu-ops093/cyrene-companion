"""用户资料（称呼/生日/城市/时区/自我介绍）的离线测试。"""
from __future__ import annotations

import shutil
import sys
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import user_profile


class UserProfileTest(unittest.TestCase):
    def setUp(self):
        self.root = _ROOT / "test_sandbox_db" / "_user_profile_test"
        shutil.rmtree(self.root, ignore_errors=True)
        self.root.mkdir(parents=True)
        self.old_file = user_profile.PROFILE_FILE
        user_profile.PROFILE_FILE = self.root / "user_profile.json"

    def tearDown(self):
        user_profile.PROFILE_FILE = self.old_file
        shutil.rmtree(self.root, ignore_errors=True)

    def test_defaults(self):
        data = user_profile.load()
        self.assertEqual(data["address"], "伙伴")
        self.assertEqual(data["city"], "北京")
        self.assertEqual(data["timezone"], "Asia/Shanghai")
        self.assertFalse(user_profile.configured(data))
        self.assertEqual(user_profile.prompt_block(data), "")

    def test_save_and_prompt_block(self):
        data = user_profile.save(
            {
                "nickname": "chenyu",
                "gender": "female",
                "address": "老婆",
                "birthday": "1998-09-10",
                "city": "上海",
                "timezone": "Asia/Tokyo",
                "intro": "我在上海上学，喜欢下雨天。",
            }
        )
        self.assertEqual(data["nickname"], "chenyu")
        block = user_profile.prompt_block(data)
        self.assertIn("<partner_profile>", block)
        self.assertIn("老婆", block)
        self.assertIn("上海", block)
        self.assertIn("1998-09-10", block)
        self.assertIn("东京", block)
        self.assertIn("我在上海上学", block)

    def test_bad_birthday_rejected(self):
        with self.assertRaises(ValueError):
            user_profile.save({"birthday": "1998/09/10"})
        with self.assertRaises(ValueError):
            user_profile.save({"birthday": "1998-13-40"})

    def test_bad_timezone_rejected(self):
        with self.assertRaises(ValueError):
            user_profile.save({"timezone": "Mars/Olympus"})

    def test_reset(self):
        user_profile.save({"nickname": "x", "address": "主人"})
        data = user_profile.reset()
        self.assertEqual(data["address"], "伙伴")
        self.assertFalse(user_profile.configured(data))

    def test_get_time_uses_timezone(self):
        user_profile.save({"timezone": "America/New_York"})
        from simple_agent.tools import get_time

        result = get_time()
        self.assertTrue(result.get("ok"))
        self.assertEqual(result.get("timezone"), "America/New_York")


if __name__ == "__main__":
    unittest.main()
