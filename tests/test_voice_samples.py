"""语气范本：从原台词里挑、按会话轮换。

    python -m unittest tests.test_voice_samples -v
"""
from __future__ import annotations

import sys
import unittest

import pathlib as _pathlib

_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
del _pathlib, _p

import voice_samples as vs


class PoolTest(unittest.TestCase):
    def test_pool_is_big_enough(self):
        pool = vs._pool()
        self.assertGreaterEqual(len(pool), 12, "可当范本的原台词太少，轮不起来")

    def test_samples_are_short(self):
        for s in vs._pool():
            self.assertLessEqual(len(s), 60, f"范本太长：{s}")

    def test_no_proper_nouns_in_samples(self):
        bad = ("黑塔", "白厄", "丹恒", "开拓者", "迷迷", "德谬歌")
        for s in vs._pool():
            for k in bad:
                self.assertNotIn(k, s, f"范本里带了人名，她可能学走：{s}")


class RotationTest(unittest.TestCase):
    def test_same_key_same_samples(self):
        self.assertEqual(vs.pick("session-A"), vs.pick("session-A"))

    def test_different_keys_usually_differ(self):
        seen = {tuple(vs.pick(f"session-{i}")) for i in range(20)}
        self.assertGreater(len(seen), 5, "换会话却几乎不换范本，轮换没起作用")

    def test_block_has_frame_and_lines(self):
        b = vs.block("session-A")
        self.assertIn("<voice_samples>", b)
        self.assertIn("不要说给伙伴听", b)
        self.assertGreaterEqual(b.count("\n- "), 1)

    def test_block_reaches_prompt(self):
        import context_builder as cb
        from pathlib import Path

        p = cb.ContextBuilder().build(
            task="今天有点累", history=[], observations=[], tool_desc="-",
            session_id="vs-prompt", owner="local",
            style=Path("style.md").read_text(encoding="utf-8"),
        )
        self.assertIn("<voice_samples>", p)


if __name__ == "__main__":
    unittest.main(verbosity=2)
