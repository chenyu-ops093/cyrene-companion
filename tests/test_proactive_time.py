"""主动关心（missing）不许说"这些天/好几天"，要用真实间隔。"""

import os
import sys
import types
import unittest
from datetime import datetime, timedelta
from unittest import mock

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import companion  # noqa: E402
import simple_agent.agent as agent  # noqa: E402


class _FakeCompletions:
    def __init__(self, sink):
        self.sink = sink

    def create(self, **kwargs):
        self.sink.append(kwargs)
        msg = types.SimpleNamespace(content="花花，番茄鸡蛋面还温着，人家等你回来吃一口♪")
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])


class _FakeClient:
    def __init__(self, sink):
        self.chat = types.SimpleNamespace(completions=_FakeCompletions(sink))


class MissingPromptTest(unittest.TestCase):
    def _gen(self, minutes_ago=180):
        import her_day

        calls = []
        now = datetime(2026, 12, 15, 18, 30, 0)
        # today_card / _life_details 也可能调模型 → 测试里必须隔开，
        # 否则 calls[0] 不一定是主动消息那次（2026-12-17 评审指出的 flaky 根因）
        with mock.patch.object(companion, "last_user_message_at",
                               return_value=now - timedelta(minutes=minutes_ago)), \
             mock.patch.object(companion, "_now", return_value=now), \
             mock.patch.object(companion, "latest_session_id", return_value="s1"), \
             mock.patch.object(companion, "_recent_context", return_value="伙伴：抱抱昔涟"), \
             mock.patch.object(her_day, "today_card", return_value={}), \
             mock.patch.object(companion, "_life_details", return_value=""), \
             mock.patch.object(agent, "client", _FakeClient(calls)):
            text = companion.compose("missing", owner="local")
        prompt = calls[0]["messages"][0]["content"] if calls else ""
        return text, prompt

    def test_prompt_has_real_gap_and_forbids_time_words(self):
        _, prompt = self._gen(180)
        self.assertIn("大概 3 个小时", prompt)
        self.assertIn("关于时间", prompt)
        self.assertIn("这些天", prompt)     # 是以"不许说"的样子出现的
        self.assertIn("不许", prompt)

    def test_long_gap_uses_days_not_grandiose(self):
        _, prompt = self._gen(3 * 24 * 60)
        self.assertIn("大概 3 天", prompt)
        self.assertNotIn("不是好几天没来", prompt)   # 长间隔别自相矛盾

    def test_short_gap_not_days(self):
        _, prompt = self._gen(200)
        self.assertIn("大概 3 个小时", prompt)
        self.assertNotIn("伙伴已经好几天没来", prompt)


if __name__ == "__main__":
    unittest.main()
