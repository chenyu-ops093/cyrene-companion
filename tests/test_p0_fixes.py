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


class MemoryWriteTest(unittest.TestCase):
    def setUp(self):
        import chat_service as c

        self.c = c
        for name in ("store", "rag", "_record", "react", "maybe_summarize", "ensure_session"):
            patch = mock.patch.object(c, name)
            patch.start()
            self.addCleanup(patch.stop)
        usage = mock.patch("usage.note")
        usage.start()
        self.addCleanup(usage.stop)
        c.ensure_session.return_value = "sid"
        c.store.get_messages.return_value = []
        c.maybe_summarize.return_value = None

    def stream(self, status, chunks):
        self.c.react.return_value = {"status": status, "answer_stream": iter(chunks)}
        return self.c.stream_turn("我失恋了", owner="probe", turn_id="t")

    def test_failed_or_placeholder_replies_never_reach_rag(self):
        for status in ("parse_failed", "error", "unknown_decision", "tool_failed"):
            with self.subTest(status=status):
                list(self.stream(status, ["生成失败"]))
                self.c.rag.add_memory.assert_not_called()
        for text in (
            "", "  ", remembering.FALLBACK_TEXT, remembering.POLISH_FALLBACK,
            remembering.POLISH_FALLBACK + "[sad]", *remembering.APOLOGY_TEMPLATES,
        ):
            with self.subTest(text=text):
                list(self.stream("completed", [text]))
                self.c.rag.add_memory.assert_not_called()
                self.c.store.add_message.assert_called_with(
                    "sid", "assistant", text.strip() or remembering.FALLBACK_TEXT, turn_id="t"
                )

    def test_short_reply_is_saved_once(self):
        list(self.stream("completed", ["我", "在。"]))
        self.c.rag.add_memory.assert_called_once_with(
            "我失恋了", "我在。", session_id="sid", owner="probe"
        )

    def test_interrupted_reply_only_keeps_session_fragment(self):
        stream = self.stream("completed", ["第一句", "未读"])
        self.assertEqual(next(stream)["type"], "start")
        self.assertEqual(next(stream)["text"], "第一句")
        stream.close()
        self.c.rag.add_memory.assert_not_called()
        self.c.store.add_message.assert_called_with("sid", "assistant", "第一句", turn_id="t")


class FinalStreamTest(unittest.TestCase):
    def setUp(self):
        import simple_agent.agent as agent

        self.agent = agent
        patch = mock.patch.object(agent, "_book_after_exit")
        self.book = patch.start()
        self.addCleanup(patch.stop)

    def wrap(self, chunks, status="completed"):
        return self.agent._book_on_finish(chunks, "probe", "task", "t", "sid", status)

    def test_only_final_cleaned_stream_is_booked(self):
        with mock.patch.object(self.agent, "_scrub_versions", side_effect=lambda s: s.replace("草稿", "终稿")):
            stream = self.wrap(self.agent._scrub_stream(iter(["草稿", "。"])))
            self.assertEqual(next(stream), "终稿")
            self.book.assert_not_called()
            self.assertEqual(list(stream), ["。"])
            self.assertEqual(list(stream), [])
            self.book.assert_called_once_with("probe", "终稿。", "task", "t", session_id="sid")

    def test_unread_closed_and_failed_streams_do_not_book(self):
        self.wrap(["未读"]).close()
        stream = self.wrap(["一", "二"])
        next(stream)
        stream.close()
        list(self.wrap([]))
        list(self.wrap(["失败"], "error"))
        list(self.wrap([remembering.POLISH_FALLBACK]))

        def broken():
            yield "半句"
            raise ValueError("broken")

        with self.assertRaises(ValueError):
            list(self.wrap(broken()))
        self.book.assert_not_called()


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

        from contextlib import ExitStack

        with ExitStack() as stack:
            for target in (
                "promise_ledger.post_turn", "promise_settle2.settle_if_told",
                "promise_settle2.settle_by_user", "weather_mute.note", "story_log.note",
            ):
                stack.enter_context(mock.patch(target))
            stack.enter_context(mock.patch("lyrics.find_by_line", return_value=None))
            story = stack.enter_context(mock.patch.object(her_ontology, "mark_story"))
            gift = stack.enter_context(mock.patch("her_gift_line.mark_used"))
            # 模拟出口删掉彩蛋，留下故事。读取流之前不能提交。
            import her_gift_line

            draft = "不必背三千万世。" + her_gift_line.LINE
            stream = A._book_on_finish(
                [draft.replace(her_gift_line.LINE, "")], "marks-unittest", "", "t", "sid"
            )
            story.assert_not_called()
            list(stream)
            story.assert_called_once_with("sid")
            gift.assert_not_called()
            list(A._book_on_finish([her_gift_line.LINE], "marks-unittest", "", "t", "sid"))
            gift.assert_called_once_with(her_gift_line.LINE)


if __name__ == "__main__":
    unittest.main()
