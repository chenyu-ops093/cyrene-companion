"""「可以讲的小事」清单（place_lore.py）的测试：轮换、跳过、记账。

     python -m unittest tests.test_place_lore -v

它防的是这几件事回退：
    · 每次都从第一件（麦穗）开始讲 —— 原来历史窗口一滚，账就归零
    · 刚讲完的那件又讲一遍
    · 说了"再讲一点"却挑不出一件没讲过的
"""
from __future__ import annotations

import itertools
import shutil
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

import place_lore

_SCRATCH_ROOT = _ROOT / "test_sandbox_db"
_seq = itertools.count()


def _scratch(tag: str) -> Path:
    p = _SCRATCH_ROOT / f"place_lore_{tag}_{next(_seq)}"
    shutil.rmtree(p, ignore_errors=True)
    p.mkdir(parents=True, exist_ok=True)
    return p


class PlaceLoreTest(unittest.TestCase):
    def setUp(self):
        self._dir = _scratch("drawer")
        self._old = place_lore.STATE_FILE
        place_lore.STATE_FILE = self._dir / "place_lore_state.json"

    def tearDown(self):
        place_lore.STATE_FILE = self._old
        shutil.rmtree(self._dir, ignore_errors=True)

    # ---------- 清单本身 ----------
    def test_items_are_unique(self):
        ids = [it["id"] for it in place_lore.ITEMS]
        texts = [it["text"] for it in place_lore.ITEMS]
        self.assertEqual(len(ids), len(set(ids)), "id 不能重复，否则记账会串")
        self.assertEqual(len(texts), len(set(texts)), "同一件事不能写两遍")
        for it in place_lore.ITEMS:
            self.assertTrue(it["keys"], f"{it['id']} 没有关键词，跳过逻辑会失效")

    # ---------- 挑哪一件 ----------
    def test_first_pick_starts_from_the_top(self):
        self.assertIn("麦穗", place_lore.pick(""))

    def test_mark_rotates_to_the_next_one(self):
        first = place_lore.pick("")
        place_lore.mark(first)
        second = place_lore.pick("")
        self.assertNotEqual(first, second)
        self.assertIn("庭院", second)

    def test_counts_decide_order(self):
        place_lore.mark(place_lore.ITEMS[0]["text"])
        place_lore.mark(place_lore.ITEMS[0]["text"])
        place_lore.mark(place_lore.ITEMS[1]["text"])
        # 前两件讲过了，剩下里排第一的是笛哨
        self.assertIn("笛哨", place_lore.pick(""))

    def test_skips_what_is_in_history(self):
        self.assertIn("庭院", place_lore.pick(said="昨天说到麦穗和麦田"))

    def test_skips_what_she_just_said(self):
        self.assertIn("庭院", place_lore.pick(recent="人家挑花束的时候，会顺手折几根麦穗"))

    def test_empty_when_everything_was_mentioned(self):
        said = " ".join(k for it in place_lore.ITEMS for k in it["keys"])
        self.assertEqual(place_lore.pick(said), "")

    # ---------- 记账 ----------
    def test_mark_persists(self):
        wheat = place_lore.ITEMS[0]["text"]
        place_lore.mark(wheat)
        place_lore.mark(wheat)
        book = place_lore.ledger()
        self.assertEqual(book["wheat"]["count"], 2)
        self.assertTrue(book["wheat"]["last_told"])

    def test_mark_unknown_text_is_noop(self):
        place_lore.mark("这句话不在清单里")
        self.assertEqual(place_lore.ledger(), {})

    def test_forget_clears(self):
        place_lore.mark(place_lore.ITEMS[0]["text"])
        place_lore.forget()
        self.assertEqual(place_lore.ledger(), {})
        self.assertIn("麦穗", place_lore.pick(""), "清账后应该从第一件重新开始")


class DetailBlockTest(unittest.TestCase):
    """提示块本身：真的换行、允许不接、不许念原句。"""

    def test_block_uses_real_newlines(self):
        import context_builder as cb

        body = cb.detail_block("村子外面是麦田")
        self.assertIn("\n<next_detail>\n", body)
        self.assertIn("</next_detail>\n", body)
        self.assertNotIn("\\n", body, "字面反斜杠 n 会原样出现在提示词里")

    def test_block_allows_skipping(self):
        import context_builder as cb

        body = cb.detail_block("村子外面是麦田")
        self.assertIn("接不上就别硬塞", body, "不许强制插入，否则又是答非所问")

    def test_block_carries_item_and_forbids_recital(self):
        import context_builder as cb

        body = cb.detail_block("村子外面是麦田")
        self.assertIn("村子外面是麦田", body)
        self.assertIn("别把清单上的字念出来", body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
