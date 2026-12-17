"""2026-12-17 三个 P0 的回归：短句别被误过滤 / 状态按最终文本记。"""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import remembering  # noqa: E402

ANS = "嗯，人家在听呢，你慢慢说。"


class WorthRememberingTest(unittest.TestCase):
    def test_short_but_important_is_kept(self):
        for p in ("我现在很难过", "我不在北京了", "我叫小雨", "我失恋了", "我想你了", "我辞职了", "我回来了"):
            self.assertTrue(remembering.worth_remembering(p, ANS), p)

    def test_pure_greetings_are_dropped(self):
        for p in ("在吗", "在", "好", "好的呀", "行吧", "对呀", "你好呀", "嗯嗯嗯", "哈哈哈"):
            self.assertFalse(remembering.worth_remembering(p, ANS), p)

    def test_empty_is_dropped(self):
        self.assertFalse(remembering.worth_remembering("", ANS))
        self.assertFalse(remembering.worth_remembering("我失恋了", ""))


class SingleGateTest(unittest.TestCase):
    def test_app_and_chat_service_share_the_gate(self):
        root = Path(__file__).resolve().parents[1]
        src = (root / "app.py").read_text(encoding="utf-8")
        self.assertIn("from remembering import worth_remembering as _worth_remembering", src)
        self.assertNotIn("_TRIVIAL_PROMPTS", src)

        import chat_service

        self.assertIs(chat_service._worth_remembering, remembering.worth_remembering)

    def test_chat_service_skips_failed_turn_memory(self):
        root = Path(__file__).resolve().parents[1]
        src = (root / "chat_service.py").read_text(encoding="utf-8")
        self.assertIn('_turn_failed = str(status or "") in ("parse_failed", "error")', src)


class MarksAfterFinalTextTest(unittest.TestCase):
    def test_marks_are_not_in_draft_stage(self):
        import inspect

        import simple_agent.agent as A

        src = inspect.getsource(A.react)
        for name in ("mark_story", "mark_reveal", "mark_used"):
            self.assertNotIn(name + "(", src, f"草稿阶段还留着 {name}")

    def test_book_after_exit_marks_from_text(self):
        import simple_agent.agent as A
        import her_ontology

        with mock.patch.object(her_ontology, "mark_story") as ms, \
             mock.patch.object(her_ontology, "mark_reveal") as mr:
            A._book_after_exit(
                "marks-unittest", "嗯……不必背三千万世，人家背的是今天。",
                session_id="marks-unittest",
            )
        self.assertTrue(ms.called or mr.called)


if __name__ == "__main__":
    unittest.main()
