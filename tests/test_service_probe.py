"""服务 Key 自动测试的离线测试（不连真接口）。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from ui.service_panel import _probe_model, _probe_search


class _FakeClient:
    def __init__(self, text="在的", boom=False):
        self.text = text
        self.boom = boom
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        if self.boom:
            raise RuntimeError("network down")
        msg = SimpleNamespace(content=self.text)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


class ProbeTest(unittest.TestCase):
    def test_model_ok(self):
        ok, msg = _probe_model(_FakeClient("在的"), "fake-model")
        self.assertTrue(ok)
        self.assertIn("在的", msg)

    def test_model_fail(self):
        ok, msg = _probe_model(_FakeClient(boom=True), "fake-model")
        self.assertFalse(ok)
        self.assertIn("network down", msg)

    def test_search_ok(self):
        fake = {"ok": True, "results": [{"title": "标题", "url": "https://example.com"}]}
        with mock.patch("simple_agent.tools.search_web", return_value=fake):
            ok, msg = _probe_search()
        self.assertTrue(ok)
        self.assertIn("标题", msg)

    def test_search_empty(self):
        with mock.patch("simple_agent.tools.search_web", return_value={"ok": False, "error": "no key"}):
            ok, msg = _probe_search()
        self.assertFalse(ok)
        self.assertIn("no key", msg)


if __name__ == "__main__":
    unittest.main()
