"""P0 回归：危机分级 / 事实守卫 / 摘要回访 / 主动策略。

这四条都是"测试看着绿、实际没通电"的问题，所以用最直接的方式钉住：
能纯函数测的就纯函数测，需要库的用临时 SQLite，不碰真实数据。

    python -m unittest tests.test_p0_previous -v
"""

from __future__ import annotations

import inspect
import os
import shutil
import sys
import unittest
import uuid

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import companion  # noqa: E402
import crisis  # noqa: E402
import recall_tool  # noqa: E402
from session_store import SessionStore  # noqa: E402
from simple_agent import agent  # noqa: E402


class CrisisClassifyTest(unittest.TestCase):
    """agent.py:1917 调 crisis.classify()，这个函数以前不存在，异常被吞。"""

    def test_danger(self):
        for text in ("我已经吃了一整瓶药", "我在楼顶", "遗书写好了"):
            with self.subTest(text=text):
                self.assertEqual(crisis.classify(text), "danger", text)

    def test_risk(self):
        for text in ("我不想活了", "我想自杀", "活不下去了"):
            with self.subTest(text=text):
                self.assertEqual(crisis.classify(text), "risk", text)

    def test_not_crisis(self):
        for text in (
            "想死你了",
            "电影里男主最后不想活了",
            "我朋友说他不想活了",
            "如果我哪天不想活了，你会怎么做",
        ):
            with self.subTest(text=text):
                self.assertEqual(crisis.classify(text), "", text)

    def test_empty(self):
        self.assertEqual(crisis.classify(""), "")
        self.assertEqual(crisis.classify(None), "")


class FactGuardTest(unittest.TestCase):
    """_grounded_in / _fact_plausible 以前只被 selfcheck 调用，没接进写事实。"""

    def setUp(self):
        if not agent._fact_guard_on():
            self.skipTest("XILIAN_FACT_GUARD 关闭")

    def test_accept_grounded(self):
        ok, why = agent._accept_fact("喜欢的颜色", "粉色", "我最喜欢粉色")
        self.assertTrue(ok, why)

    def test_reject_ungrounded(self):
        ok, why = agent._accept_fact("职业", "程序员", "今天好累")
        self.assertFalse(ok)
        self.assertEqual(why, "ungrounded")

    def test_reject_choice_question(self):
        ok, why = agent._accept_fact("喜欢的食物", "麻辣烫", "麻辣烫还是烧烤")
        self.assertFalse(ok)
        self.assertEqual(why, "implausible")

    def test_reject_relation(self):
        ok, why = agent._accept_fact("关系", "老婆", "你是我老婆")
        self.assertFalse(ok)
        self.assertEqual(why, "relation")

    def test_learn_facts_accepts_guard(self):
        """接线检查：_learn_facts 里必须真的调用 _accept_fact。"""
        self.assertIn("_accept_fact", inspect.getsource(agent._learn_facts))


class SummaryRecallTest(unittest.TestCase):
    """recall_tool 以前调 store.get_recent_summaries()，该方法不存在。"""

    def test_list_recent_summaries_by_owner(self):
        # 用项目内的沙盒目录：系统临时目录在这台机器上没有删除权限
        d = os.path.join(_ROOT, "test_sandbox_db", f"p0-{os.getpid()}-{uuid.uuid4().hex[:6]}")
        os.makedirs(d, exist_ok=True)
        store = SessionStore(os.path.join(d, "t.db"))
        try:
            sid = store.create_session("测试会话", owner="u1")
            store.add_summary(sid, "第一条摘要", 0)
            store.add_summary(sid, "第二条摘要", 0)
            got = store.list_recent_summaries("u1")
            self.assertEqual([x["text"] for x in got], ["第一条摘要", "第二条摘要"])
            self.assertEqual(store.list_recent_summaries("u2"), [])
        finally:
            store.backend.close()
            shutil.rmtree(d, ignore_errors=True)

    def test_recall_tool_uses_existing_api(self):
        src = inspect.getsource(recall_tool)
        self.assertIn("list_recent_summaries", src)
        self.assertNotIn("get_recent_summaries", src)


class CompanionPolicyTest(unittest.TestCase):
    """UI 文案写死 9:00~23:00 / 2 次 / 4 小时，代码是 6~24 / 3 次 / 3 小时。"""

    def test_policy_is_single_source(self):
        pol = companion.policy()
        for key in (
            "start_hour",
            "end_hour",
            "max_per_day",
            "cooldown_minutes",
            "idle_minutes",
            "morning_hour",
            "night_hour",
        ):
            with self.subTest(key=key):
                self.assertEqual(pol[key], companion._cfg(key), key)


if __name__ == "__main__":
    unittest.main()
