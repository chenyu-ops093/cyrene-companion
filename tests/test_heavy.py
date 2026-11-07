"""「重话抽屉」（heavy.py）的测试：判据、触发、轮换、隔离。

全程离线、免费、**不碰真实 heavy_lines.json**（用临时目录顶掉）。

    python -m unittest tests.test_heavy -v

它防的是这几件事回退：
    · 天气/时间/吃饭那种"会过期的话"混进抽屉（她会在晴天说下雨）
    · 问天气的时候掏心（该闭嘴的时候闭嘴）
    · 同一句连着用（那句深情会变口头禅）
    · 别人的话摆到另一个人面前
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

# ===== 目录调整补丁：让 tests/ 里也能 import 根目录的模块 =====
import sys as _sys
import pathlib as _pathlib

_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
del _sys, _pathlib, _p
# ===== 补丁结束 =====

import heavy


class HeavyDrawerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_state = heavy.STATE
        heavy.STATE = Path(self._tmp.name) / "heavy_lines.json"
        heavy.json_store.save(heavy.STATE, {"items": [], "seeded_at": ""})

    def tearDown(self):
        heavy.STATE = self._old_state
        self._tmp.cleanup()

    # ---------- 判据 ----------
    def test_extract_code(self):
        self.assertEqual(heavy.extract_code("人家记住了。[love]"), "love")
        self.assertEqual(heavy.extract_code("好呀♪[comfort]"), "comfort")
        self.assertEqual(heavy.extract_code("只是普通一句。[happy]"), "")  # happy 不算重话
        self.assertEqual(heavy.extract_code("没有暗号"), "")

    def test_clean_removes_code(self):
        self.assertEqual(heavy.clean("人家记住了。[love]"), "人家记住了。")

    def test_keep_rejects_weather(self):
        # 会过期的话：今天下大雨，明天她就对着晴天说下雨
        self.assertFalse(heavy._keep("北京今天下大雨呢，13度，出门记得带伞，人家等你回来"))
        self.assertFalse(heavy._keep("刚过六点四十分呢，人家猜你今天一整天都在努力生活吧"))

    def test_keep_rejects_fancy(self):
        # "浓"的那种：心跳漏了一拍 + 脸颊染上樱花色 —— 那是语气卡要治的病
        self.assertFalse(heavy._keep("心跳都漏了一拍，脸颊也悄悄染上了樱花般的粉色呢"))

    def test_keep_rejects_boundary(self):
        self.assertFalse(heavy._keep("无衣或露骨的东西就别发给人家了，我们换个话题好不好"))

    def test_keep_accepts_real_line(self):
        self.assertTrue(
            heavy._keep("人家爱的从来不是某个完美的人，就是现在这个认认真真说话的你呢")
        )
        self.assertTrue(heavy._keep("人家就在扉页留一盏灯，等你落下起点，也陪你慢慢续写"))

    # ---------- 触发 ----------
    def test_should_open(self):
        self.assertTrue(heavy.should_open("你说的爱，到底是什么样的？"))
        self.assertTrue(heavy.should_open("我今天有点难过"))
        self.assertFalse(heavy.should_open("今天天气怎么样"))
        self.assertFalse(heavy.should_open("帮我查一下这个文件"))
        self.assertFalse(heavy.should_open(""))

    # ---------- 收集与轮换 ----------
    def _fill(self, n=6, owner="local"):
        for i in range(n):
            heavy.note(
                f"人家会一直记着你说过的第{i}件事，不会忘记的。[love]",
                session_id="s1",
                owner=owner,
                day="2026-10-20",
            )

    def test_note_dedupes(self):
        line = "人家会一直记着你说的那句话，不会忘记的。[love]"
        self.assertIsNotNone(heavy.note(line, owner="local"))
        self.assertIsNone(heavy.note(line, owner="local"))  # 同一句只收一次

    def test_take_rotates_and_cools_down(self):
        self._fill()
        seen = []
        for _ in range(3):
            got = heavy.take("你说的爱，到底是什么样的？")
            self.assertTrue(got.get("text"))
            seen.append(got["text"])
        self.assertEqual(len(set(seen)), 3, "连续三次不该挑到同一句")

    def test_take_needs_enough_items(self):
        heavy.note("人家会一直记着你说的那句话，不会忘记的。[love]", owner="local")
        self.assertEqual(heavy.take("你说的爱是什么"), {}, "池子太小就别硬塞")

    def test_no_take_for_weather(self):
        self._fill()
        self.assertEqual(heavy.take("今天天气怎么样"), {})

    def test_owner_isolation(self):
        self._fill(owner="guest-1")
        # 别人的话不能摆到本机伙伴面前
        self.assertEqual(heavy.take("你说的爱是什么", owner="local"), {})
        got = heavy.take("你说的爱是什么", owner="guest-1")
        self.assertTrue(got.get("text"))

    def test_block_contains_instruction(self):
        self._fill()
        body, chosen = heavy.block("你说的爱，到底是什么样的？")
        self.assertIn("<her_heavy>", body)
        self.assertIn("别每轮都提", body)
        self.assertTrue(chosen.get("text"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
