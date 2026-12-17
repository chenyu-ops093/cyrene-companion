"""P1-E 的行为边界、风格例外及统计口径。"""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import boundary
import consistency
import shape
from simple_agent import agent
from scripts.eval import p1e_constraints as audit


class StyleTest(unittest.TestCase):
    def test_tone_cannot_reverse_refusal(self):
        source = "这个不聊。"
        polite = "对不起，这个不聊呀。"
        self.assertEqual(consistency.apply(source, polite, cold=True), (polite, []))
        for answer in ("好啦好啦，都依你。", "这个不聊，但我都依你。"):
            self.assertEqual(consistency.apply(source, answer)[0], source)
        self.assertIn("ownership", consistency.check("专属座位", "专属的你"))

    def test_boundary_still_cuts_off(self):
        with patch.object(boundary, "recent", return_value=boundary.CUTOFF_IN_WINDOW):
            self.assertTrue(boundary.should_cutoff("unit"))
            self.assertIn("不聊", boundary.cutoff_line("unit"))

    def test_no_forced_tail_density_somber_or_cold_rewrite(self):
        import inspect

        source = inspect.getsource(agent.react)
        for name in ("trim_tail_question(", "density_fix", "somber_trim", "cold_rewrite",
                     "sticker_budget", "tail_question_trimmed"):
            self.assertNotIn(name, source)
        with patch.object(shape, "pick", return_value="试试问句"):
            self.assertIn("不合适就略过", shape.block("unit"))
        self.assertIn("允许例外", (ROOT / "style.md").read_text(encoding="utf8"))

    def test_only_one_repetition_tip_is_selected(self):
        history = [{"role": "user", "content": "继续吧"}]
        with patch("her_tic.hint", return_value="词句"), patch("prop_repeat.hint", return_value="道具"):
            self.assertEqual(agent._repeat_suggestion("继续吧", history)[0], "question")
            self.assertEqual(agent._repeat_suggestion("今晚", history), ("tic", "词句"))
        with patch("her_tic.hint", return_value=""), patch("prop_repeat.hint", return_value="道具"):
            self.assertEqual(agent._repeat_suggestion("今晚", history), ("prop", "道具"))

    def test_stickers_follow_request(self):
        with patch.object(agent, "available_sticker_codes", return_value=["happy"]):
            for task in ("好开心", "我喜欢你", "不要发表情", "你刚发了个表情"):
                self.assertEqual(agent.ensure_sticker("嗯。", task), "嗯。")
            self.assertEqual(agent.ensure_sticker("嗯。", "发个表情"), "嗯。[happy]")
            self.assertEqual(agent.ensure_sticker("嗯。[wink]", "发个表情"), "嗯。[wink]")

    def test_long_lore_keeps_ending_and_removes_meta(self):
        answer = "星穹铁道" + "花园里有一只猫。" * 28 + "最后看见了河岸。"
        result = agent._clean_lore_answer(answer, "说说你的来历")
        self.assertNotIn("星穹铁道", result)
        self.assertIn("最后看见了河岸", result)

    def test_numbers_are_not_all_version_labels(self):
        self.assertEqual(agent._scrub_versions("跑了3.5公里，13.4元。"), "跑了3.5公里，13.4元。")
        self.assertNotIn("3.5", agent._scrub_versions("3.5版本之后"))

    def test_tracking_agrees_across_paths(self):
        for direct in (True, False):
            with self.subTest(direct=direct), patch("book_ask.stash_pop", return_value={"id": "b"}), \
                    patch("book_ask.confirm") as confirm, patch("promise_limit.is_explicit", return_value=False), \
                    patch("promise_limit.record_mention") as mention, patch("memory_recall.confirm_by_text") as recall, \
                    patch("promise_cleanup.bump_by_text"):
                chunks = ["上次说", "的书你怎么看？"]
                output = agent._track_reply(iter(chunks), "你好", {"id": "r"}, progress=direct)
                self.assertEqual(list(output), chunks)
                confirm.assert_called_once_with({"id": "b"})
                mention.assert_called_once()
                recall.assert_called_once_with("".join(chunks), {"id": "r"})


class AuditTest(unittest.TestCase):
    def test_hits_are_turns_and_not_skips(self):
        counts = audit.Counts()
        for tid, skip, hit in (("a", False, True), ("a", False, True),
                               ("b", True, True), ("c", False, False)):
            counts.add(dict(turn_id=tid, event="output_pipeline",
                            stages=[dict(s="guest_scrub", skip=skip, hit=hit)]))
        self.assertEqual(counts.count("@guest_scrub"), "1 / 3 留痕")
        self.assertEqual(counts.count("style_suggestion.shape"), "新增埋点，无历史")
        counts.add(dict(event="style_suggestion", kind="shape", turn_id="a"))
        self.assertEqual(counts.count("style_suggestion.shape"), "1")
        self.assertEqual(counts.count("@absent"), "无阶段记录")
        self.assertEqual(counts.count("-"), "未埋点")
        counts.add(dict(event="polish_empty"))
        self.assertIn("缺 ID", counts.count("polish_empty"))
        counts.add(dict(event="tired_marked", turn_id="a"))
        counts.add(dict(event="tired_detected", turn_id="a"))
        self.assertEqual(counts.count("tired_marked+tired_detected"), "1")

    def test_all_styles_are_optional_and_logs_are_private(self):
        counts = audit.Counts()
        counts.add(dict(turn_id="private_id", event="turn_start", task="private_text", timestamp="2026-12-17"))
        report = audit.render(counts)
        self.assertNotIn("private_", report)
        for line in audit.RULES["风格"].strip().splitlines():
            self.assertTrue(line.split("|")[-1].startswith(("可", "普通", "整条", "字数", "必要")))
        for level, entries in audit.RULES.items():
            for entry in entries.strip().splitlines():
                self.assertEqual(len(entry.split("|")), 5)
                self.assertIn("|" + level + "|", report)


if __name__ == "__main__":
    unittest.main()
