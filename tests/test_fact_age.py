"""事实的"新鲜度"：20 天前的一次性打算，不该跟今天记的一样重。

11-25 那次：他只是在说润唇膏没买，她聊起了两周前的买电脑——
那条「买电脑预算」当时还挂在 facts 里，跟今天记的一样新鲜。
"""

from __future__ import annotations

import os
import sys
import unittest
from datetime import date

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import fact_age  # noqa: E402

TODAY = date(2026, 11, 25)


class KindTest(unittest.TestCase):
    def test_kinds(self):
        cases = {
            ("买电脑预算", "6000元以内，最多8000"): "task",
            ("上课安排", "等会去上课"): "task",
            ("睡眠状况", "最近睡得挺好"): "state",
            ("近期梦境", "梦见回不到学校"): "state",
            ("称呼", "他叫人家昔涟"): "relation",
            ("恋爱状态", "有男朋友"): "relation",
            ("名字", "chenyu"): "core",
            ("所在地", "北京"): "core",
            ("喜欢的颜色", "粉色"): "trait",
            ("内心恐惧", "害怕被拒绝"): "trait",
            ("发型习惯", "睡前扎小辫子"): "habit",
            ("逗人习惯", "喜欢装陌生人或乱喊称呼逗人"): "habit",
            ("收到礼物", "男朋友偷偷买的巧克力"): "minor",
            ("音乐经历", "梦中与她默契使用乐器"): "minor",
        }
        for (key, value), want in cases.items():
            got = fact_age.kind_of({"key": key, "value": value})
            self.assertEqual(got, want, f"{key} 被判成了 {got}")

    def test_long_term_beats_task(self):
        # "正在长期做的事"里有"学"，但那是长期属性，不该按一次性打算过期
        got = fact_age.kind_of({"key": "正在长期做的事", "value": "可能要学剪辑"})
        self.assertEqual(got, "trait")

    def test_trivia_wish(self):
        self.assertEqual(fact_age.kind_of({"key": "想吃", "value": "炸鸡"}), "trivia")


class SalienceTest(unittest.TestCase):
    def test_old_task_dies(self):
        item = {"key": "买电脑预算", "value": "6000元以内", "updated_at": "2026-11-05"}
        self.assertFalse(fact_age.live(item, TODAY), "20 天前的一次性打算不该还活着")
        self.assertIn("打算", fact_age.label(item, TODAY))

    def test_old_preference_lives(self):
        item = {"key": "喜欢的颜色", "value": "粉色", "updated_at": "2026-01-01"}
        self.assertTrue(fact_age.live(item, TODAY), "喜欢什么颜色不会过期")

    def test_old_state_dies(self):
        item = {"key": "睡眠状况", "value": "常做焦虑的梦", "updated_at": "2026-09-01"}
        self.assertFalse(fact_age.live(item, TODAY))

    def test_mentions_revive(self):
        base = {"key": "买电脑预算", "value": "6000元以内", "updated_at": "2026-11-10"}
        self.assertFalse(fact_age.live(base, TODAY), "15 天、没提过 → 该藏")
        alive = dict(base, mentions=3, last_mentioned="2026-11-20")
        self.assertTrue(fact_age.live(alive, TODAY), "最近提过 → 说明还在你们之间活着")

    def test_label_is_empty_when_fresh(self):
        item = {"key": "喜欢的颜色", "value": "粉色", "updated_at": "2026-11-24"}
        self.assertEqual(fact_age.label(item, TODAY), "")

    def test_trivia_fresh_is_live_but_fades(self):
        fresh = {"key": "想吃", "value": "炸鸡", "updated_at": "2026-11-25"}
        self.assertTrue(fact_age.live(fresh, TODAY), "今天说的想吃，该记得")
        old = {"key": "想吃", "value": "炸鸡", "updated_at": "2026-11-14"}
        self.assertFalse(fact_age.live(old, TODAY), "11 天前随口想吃的，别再端出来")
        self.assertIn("随口", fact_age.label(old, TODAY))

    def test_unclassified_small_thing_fades(self):
        """不只是吃喝：认不出的小事，一个多月后也不该再主动提。"""
        item = {"key": "音乐经历", "value": "梦中与她默契使用乐器", "updated_at": "2026-10-20"}
        self.assertFalse(fact_age.live(item, TODAY))

    def test_habit_fades_slower_than_minor(self):
        habit = {"key": "发型习惯", "value": "睡前扎小辫子", "updated_at": "2026-10-01"}
        minor = {"key": "音乐经历", "value": "梦中与她默契使用乐器", "updated_at": "2026-10-01"}
        self.assertTrue(fact_age.live(habit, TODAY), "习惯能留久一点")
        self.assertFalse(fact_age.live(minor, TODAY))


if __name__ == "__main__":
    unittest.main()
