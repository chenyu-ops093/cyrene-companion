"""童年故事重复的回归测试：说过一次就记下来，14 天内提示别重讲。"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import story_log as sl


class StoryLogTest(unittest.TestCase):
    OWNER = "unittest-story"

    def setUp(self):
        d = sl._load()
        d.pop(self.OWNER, None)
        sl._save(d)

    tearDown = setUp

    def test_told_story_is_recorded(self):
        sl.note(self.OWNER, "好呀，那人家讲一件小事——小时候人家最爱爬后头那棵老树，"
                            "爬到最高的枝上坐着，一坐就是一下午，谁喊都不下来。")
        self.assertLess(sl.told_days(self.OWNER), 1.0)
        self.assertIn("story_told", sl.hint(self.OWNER))

    def test_promise_alone_is_not_telling(self):
        sl.note(self.OWNER, "等人家读完了，再慢慢给你讲讲小时候的事呀♪")
        self.assertGreater(sl.told_days(self.OWNER), 100)
        self.assertEqual(sl.hint(self.OWNER), "")

    def test_no_mention_no_hint(self):
        sl.note(self.OWNER, "困了就别撑着啦，把手机放下，眼睛闭上。")
        self.assertEqual(sl.hint(self.OWNER), "")


if __name__ == "__main__":
    unittest.main()
