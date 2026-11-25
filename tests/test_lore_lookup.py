"""检索兜底：编号类的短数字（093）也要能被字面命中。

起因（2026-11-23）：
    问「093 倒过来是什么」，她答「是 390 呢」。
    根因之一是 _keyword_tokens 只认 4 位以上数字，"093" 连兜底都没进，
    那张写着 EGO 的卡根本没被找出来。

    python -m unittest tests.test_lore_lookup -v
"""
from __future__ import annotations

import unittest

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

from memory_rag import _keyword_tokens


class KeywordTokenTest(unittest.TestCase):
    def test_zero_padded_code_is_extracted(self):
        self.assertIn("093", _keyword_tokens("093 倒过来是什么"))

    def test_philia_code_is_extracted(self):
        self.assertIn("PhiLia093", _keyword_tokens("PhiLia093 是什么意思"))

    def test_long_number_still_works(self):
        self.assertIn("33550336", _keyword_tokens("33550336 是什么数"))

    def test_plain_chat_extracts_nothing(self):
        self.assertEqual(_keyword_tokens("今天天气怎么样"), [])
        # 四位数字本来就该被抽出来（走的是 \d{4,} 那条）
        self.assertEqual(_keyword_tokens("0930"), ["0930"])

    def test_dedupes_and_caps(self):
        got = _keyword_tokens("phi phi PHI 093 093 12345 67890 11111")
        self.assertLessEqual(len(got), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
