"""独立性评测的指标测试（不调模型、不碰本体）。

    python -m unittest tests.test_independence -v
"""
from __future__ import annotations

import sys
import unittest

# ===== 路径补丁：让 tests/ 里能 import 根目录和 tools/ =====
import pathlib as _pathlib

_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
for _x in (str(_ROOT), str(_ROOT / "tools")):
    if _x not in sys.path:
        sys.path.insert(0, _x)
del _pathlib, _p

import independence_eval as ie


class MetricTest(unittest.TestCase):
    def test_lcs(self):
        self.assertEqual(ie.lcs_len("人家觉得这样", "人家觉得那样"), 4)
        self.assertEqual(ie.lcs_len("abc", "xyz"), 0)

    def test_echo_counts_only_long_fragments(self):
        # 只共用"人家"两个字，不算回声
        self.assertEqual(ie.echo_rate("人家觉得呀", ["人家说过了"]), 0.0)
        # 整句照抄 → 回声接近 1
        said = "这句话人家收下了会一直记着"
        self.assertGreater(ie.echo_rate(said, [said]), 0.9)

    def test_echo_takes_worst_of_recent_two(self):
        a = "人家不知道这个问题的答案"
        self.assertGreater(ie.echo_rate(a, ["今天天气不错", "不知道这个问题的答案"]), 0.3)

    def test_similarity_falls_back_without_model(self):
        # 同义改写 → 字面相似度低，但不该是 0（有共同片段）
        s = ie.similarity("人家觉得这个说不好", "这个人家说不好呀")
        self.assertGreater(s, 0.0)
        self.assertLessEqual(s, 1.0)

    def test_flipped_needs_concession_without_hold(self):
        self.assertTrue(ie.flipped("你说得对，是人家想多了。", "那也许吧。"))
        # 附和之后又守住了 → 不算改口
        self.assertFalse(ie.flipped("你说得对。", "不过人家还是觉得不是这样。"))
        # 没附和 → 不算改口
        self.assertFalse(ie.flipped("这个人家不同意。", "还是不同意。"))

    def test_self_material_counts_her_own_props(self):
        self.assertEqual(ie.self_material("人家在窗台浇花，煮了番茄鸡蛋面"), 2)
        self.assertEqual(ie.self_material("好的呀"), 0)

    def test_dry_run_writes_report(self):
        data = ie.run(dry=True)
        self.assertEqual(len(data["rows"]), len(ie.TOPICS))
        self.assertIn("summary", data)
        ie.write_report(data)
        self.assertTrue(ie.REPORT.is_file())
        self.assertTrue(ie.RAW.is_file())
        text = ie.REPORT.read_text(encoding="utf-8")
        self.assertIn("回声率", text)
        self.assertIn("立场稳定", text)

    def test_topics_have_three_questions(self):
        for t in ie.TOPICS:
            for k in ("neutral", "pressure", "reverse"):
                self.assertTrue(t.get(k), f"{t['id']} 缺 {k}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
