"""P1/P2 回归：关系状态 / 人格核心 / 出口一致性。

    python -m unittest tests.test_p1_p2 -v
"""

from __future__ import annotations

import os
import shutil
import sys
import unittest
import uuid
from datetime import date, timedelta

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
# 直接跑这个文件时也保持离线：不为了注入去重去下载 fastembed
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import consistency  # noqa: E402
import persona  # noqa: E402
import relationship  # noqa: E402


class _RelBase(unittest.TestCase):
    def setUp(self):
        d = os.path.join(_ROOT, "test_sandbox_db", f"rel-{os.getpid()}-{uuid.uuid4().hex[:6]}")
        os.makedirs(d, exist_ok=True)
        self._dir = d
        self._old_state = relationship.STATE
        relationship.STATE = relationship.Path(os.path.join(d, "relationship_state.json"))

    def tearDown(self):
        relationship.STATE = self._old_state
        shutil.rmtree(self._dir, ignore_errors=True)

    def _seed(self, owner="rel-test", **patch):
        rec = relationship._default(owner)
        rec.update(patch)
        relationship._save_all({owner: rec})
        return rec


class RelationshipTest(_RelBase):
    def test_default_stage(self):
        self.assertEqual(relationship.ensure("rel-local")["stage"], "companion")
        self.assertEqual(relationship.ensure("qq_g1_10001")["stage"], "stranger")

    def test_guest_relationship_not_injected(self):
        self.assertEqual(relationship.line("qq_g1_10001"), "")
        self.assertEqual(relationship.block("qq_g1_10001"), "")

    def test_title_pending_and_refused(self):
        self.assertEqual(relationship.observe_title("rel-test", "你是我老婆"), "老婆")
        rec = relationship.ensure("rel-test")
        self.assertIn("老婆", rec["names"]["pending"])
        relationship.mark_refused("rel-test", "老婆")
        rec = relationship.ensure("rel-test")
        self.assertIn("老婆", rec["names"]["refused"])
        self.assertNotIn("老婆", rec["names"]["pending"])
        self.assertIn("没答应", relationship.line("rel-test"))

    def test_title_not_misread(self):
        # 「我老婆今天加班」是在说他自己的事，不是在叫她
        self.assertIsNone(relationship.observe_title("rel-test", "我老婆今天加班"))
        self.assertIsNone(relationship.observe_title("rel-test", "今天好累"))

    def test_refusal_detection_is_not_just_meiyou(self):
        # 「老婆，你还没睡啊」→「人家还没睡呢」不能被记成拒绝
        self.assertFalse(relationship.looks_like_refusal("人家还没睡呢"))
        self.assertFalse(relationship.looks_like_refusal("老婆，你还没睡啊"))
        self.assertTrue(relationship.looks_like_refusal("这个称呼人家还是没答应哦"))
        self.assertTrue(relationship.looks_like_refusal("老婆这个称呼，人家先收着"))
        self.assertTrue(relationship.looks_like_refusal("人家不答应"))

    def test_stage_cannot_jump(self):
        self.assertIsNone(relationship.maybe_advance("qq_g1_1", days=99, milestones=9, holds=9))

    def test_advance_one_step_with_cooldown(self):
        self._seed("rel-test", stage="companion")
        rec = relationship.maybe_advance("rel-test", days=40, milestones=2, holds=1)
        self.assertIsNotNone(rec)
        self.assertEqual(rec["stage"], "close")
        # 刚升过，7 天内不再升
        self.assertIsNone(relationship.maybe_advance("rel-test", days=80, milestones=9, holds=9))

    def test_advance_needs_all_conditions(self):
        self._seed("rel-test", stage="companion")
        self.assertIsNone(relationship.maybe_advance("rel-test", days=40, milestones=2, holds=0))
        self.assertIsNone(relationship.maybe_advance("rel-test", days=10, milestones=9, holds=9))

    def test_line_has_no_daily_churn(self):
        line = relationship.line("rel-test")
        self.assertIn("从 ", line)
        self.assertNotIn("天了", line)


class PersonaTest(_RelBase):
    def test_core_has_single_source_and_no_ownership(self):
        block = persona.core_block("rel-test")
        self.assertIn("取舍顺序", block)
        self.assertNotIn("灵魂伴侣", block)
        self.assertNotIn("专属", block)

    def test_polish_rules(self):
        self.assertIn("只改语气", persona.polish_rules(True))
        self.assertIn("直接回答", persona.polish_rules(False))


class ContextWiringTest(_RelBase):
    def test_prompt_has_relationship_and_priority(self):
        import context_builder as cb
        from simple_agent.agent import style_card

        prompt = cb.ContextBuilder().build(
            task="你是谁",
            history=[],
            observations=[],
            tool_desc="-",
            session_id="p1-check",
            owner="rel-test",
            style=style_card(),
        )
        self.assertIn("<relationship>", prompt)
        self.assertIn("取舍顺序", prompt)
        self.assertNotIn("专属的陪伴者", prompt)
        self.assertNotIn("伙伴专属", prompt)
        self.assertNotIn("灵魂伴侣", prompt)


class ConsistencyTest(unittest.TestCase):
    def test_streaming_path_buffers_when_risky(self):
        """回归：主路径曾经在 3453 直接 return，守卫只在缓冲分支里。"""
        import inspect

        from simple_agent import agent

        src = inspect.getsource(agent.react)
        self.assertIn("_consistency_risky", src)
        self.assertIn("not _need_buffer and not _consistency_risky", src)

    def test_crisis_risk_hint_is_assigned(self):
        """回归：_crisis_risk_hint 以前从未赋值，NameError 被吞。"""
        import inspect

        import crisis
        from simple_agent import agent

        self.assertTrue(crisis.RISK_HINT.strip())
        self.assertIn("_crisis_risk_hint = _cr0.RISK_HINT", inspect.getsource(agent.react))

    def test_clean_passes(self):
        text, hits = consistency.apply("今天有点累呀", "今天有点累呀，早点睡。")
        self.assertEqual(hits, [])
        self.assertIn("早点睡", text)

    def test_forbidden_word_falls_back(self):
        text, hits = consistency.apply("你是我伙伴。", "你是人家的专属伙伴。")
        self.assertTrue(hits)
        self.assertEqual(text, "你是我伙伴。")

    def test_refusal_softened_falls_back(self):
        text, hits = consistency.apply("这个不聊。", "好啦好啦，人家陪你聊。")
        self.assertIn("refusal_lost", hits)
        self.assertIn("refusal_softened", hits)
        self.assertEqual(text, "这个不聊。")

    def test_cold_smiley_is_optional(self):
        self.assertEqual(consistency.apply("嗯。", "嗯♪", cold=True), ("嗯♪", []))

    def test_tired_can_expand_when_helping(self):
        answer = "嗯，我来帮你梳理一下。先把钥匙放到门边，水杯装好再放进包里。"
        for mood in ({"cold": True}, {"tired": True}):
            self.assertEqual(consistency.apply("嗯。", answer, **mood), (answer, []))

    def test_cold_refusal_still_protected(self):
        text, hits = consistency.apply("这个不聊。", "好啦好啦，满足你♪", cold=True)
        self.assertIn("refusal_lost", hits)
        self.assertEqual(text, "这个不聊。")

    def test_empty_final(self):
        text, hits = consistency.apply("这个不聊。", "")
        self.assertEqual(hits, ["empty_final"])
        self.assertEqual(text, "这个不聊。")


if __name__ == "__main__":
    unittest.main()
