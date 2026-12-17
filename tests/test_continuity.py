"""对话承接：先结算上一轮 + 拒绝的结论要一致。

起因（2026-11-23）：
    她问「这么叫是想撒娇，还是真有事？」
    他答「撒个娇啦」——这是在回答选项，
    下一轮她却把它当成「（你来）撒个娇」的指令，主客一倒，"叫不叫妈妈"就丢了。

两处改动：
    A. 提示词里加「先结算上一轮」（只在有历史时加）
    B. style.md 把"拒绝一次就够，之后别反复说"改成"拒绝不必反复解释，但结论要一致"

    python -m unittest tests.test_continuity -v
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

import context_builder as cb

HISTORY = [
    {"role": "user", "content": "妈妈"},
    {"role": "assistant", "content": "怎么从姐姐一路叫到妈妈啦。这么叫是想撒娇，还是真有事？"},
]

# 语气卡是调用方传进 build 的（正式链路里是 agent.style_card()），
# 这里直接读文件，省得为了一张卡去 import 需要 requests 的 agent。
STYLE = (_ROOT / "style.md").read_text(encoding="utf-8")


def build(task: str, history):
    b = cb.ContextBuilder()
    return b.build(task=task, history=history, observations=[], tool_desc="-",
                   session_id="cont-test", owner="local", style=STYLE)


class SettleLastTurnTest(unittest.TestCase):
    def test_block_present_when_there_is_history(self):
        p = build("撒个娇啦 嘻嘻", HISTORY)
        self.assertIn("<settle_last_turn>", p)
        self.assertIn("先结算上一轮", p)

    def test_block_absent_on_first_turn(self):
        p = build("妈妈", [])
        self.assertNotIn("<settle_last_turn>", p, "第一轮没有上一轮可结算")

    def test_block_sits_between_history_and_task(self):
        p = build("撒个娇啦 嘻嘻", HISTORY)
        i_hist = p.find("<history>")
        i_settle = p.find("<settle_last_turn>")
        i_task = p.find("<task>")
        self.assertGreaterEqual(i_hist, 0)
        self.assertGreater(i_settle, i_hist, "结算提示应该在历史之后")
        self.assertLess(i_settle, i_task, "结算提示应该在当前这句之前（越近越管用）")

    def test_block_does_not_quote_an_example(self):
        # 给例子会被照抄成口癖（身份卡那边已经栽过一次）
        p = build("撒个娇啦 嘻嘻", HISTORY)
        blk = p.split("<settle_last_turn>")[1].split("</settle_last_turn>")[0]
        for bad in ("撒娇就撒娇", "妈妈在这儿", "那就撒吧"):
            self.assertNotIn(bad, blk)


class RefusalConsistencyTest(unittest.TestCase):
    def test_style_card_keeps_the_boundary(self):
        text = (_ROOT / "style.md").read_text(encoding="utf-8")
        self.assertIn("结论要一致", text)
        self.assertNotIn("拒绝一次就够", text, "旧说法会让拒绝在下一轮自动作废")


class DullModeTest(unittest.TestCase):
    """说不清的问题上要"呆一点"：慢半拍、不总结、不升华。"""

    def test_style_card_has_dull_section(self):
        text = (_ROOT / "style.md").read_text(encoding="utf-8")
        self.assertIn("## 呆一点", text)
        self.assertIn("不要急着显得聪明", text)
        self.assertIn("不替他把事情想明白", text)
        # 禁的是"总结式收尾"，不是禁安慰
        self.assertIn("不总结、不升华", text)

    def test_dull_section_reaches_prompt(self):
        p = build("你是不是 AI", [])
        self.assertTrue("呆一点" in p, "语气卡整段没进提示词")
        self.assertTrue("不要急着显得聪明" in p, "呆一点的正文没进提示词")


class NarrationTest(unittest.TestCase):
    """可以不接话：只给一句括号旁白。"""

    def test_style_card_allows_narration(self):
        text = (_ROOT / "style.md").read_text(encoding="utf-8")
        self.assertIn("## 可以不接话", text)
        self.assertIn("15 字以内", text)
        # 旁白是例外：括号属于可选的表达形式
        self.assertIn("正常说话不用括号", text)
        # 旁白频率是建议，求助和履约是行为边界
        self.assertIn("不连着两次", text)
        self.assertIn("不许用这一招", text)
        self.assertIn("不能代替该做的事", text)

    def test_narration_reaches_prompt(self):
        p = build("你好烦啊 闭嘴", [])
        self.assertTrue("可以不接话" in p, "旁白选项没进提示词")
        self.assertTrue("正常说话不用括号" in p)


if __name__ == "__main__":
    unittest.main(verbosity=2)
