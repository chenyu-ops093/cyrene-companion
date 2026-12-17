"""P1-A 工具自身的回归。这里不启动模型或加载业务数据库。"""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.eval import p1a


class RunnerTest(unittest.TestCase):
    def test_no_business_paths_or_secrets_in_offline_process(self):
        fake = {"OPENAI_API_KEY": "secret", "MYSQL_ADDRESS": "localhost",
                "XILIAN_SESSION_DB": "external.db", "XILIAN_TRACE_FILE": "external.log",
                "MINIMAX_API_KEY": "second"}
        with patch.dict(os.environ, fake, clear=True):
            self.assertFalse(set(fake).intersection(p1a.environment(False)))
            self.assertEqual(set(fake).intersection(p1a.environment(True)),
                             {"OPENAI_API_KEY", "MINIMAX_API_KEY"})

    def test_copy_only_code_and_public_material(self):
        for path in p1a.sources():
            self.assertTrue(path.name in p1a.ASSETS or path.suffix == ".py")
            self.assertNotIn(path.name, {".env", "sessions.db", "facts.json", "chat_history.json"})

    def test_change_detection(self):
        def report(ok, metric, mode="offline"):
            case = dict(checks=[dict(name="历史窗口", ok=ok)], metrics={"重复": metric})
            return dict(schema=1, mode=mode, model="fixture", suite="v1", cases={"long": case})
        old = report(True, 1)
        new = report(False, 2)
        self.assertEqual(p1a.compare(old, old), [])
        self.assertIn("新增失败 · long · 历史窗口", p1a.compare(new, old))
        self.assertIn("恢复 · long · 历史窗口", p1a.compare(old, new))
        self.assertIn("long · 重复 1 → 2", p1a.compare(new, old))
        with self.assertRaises(ValueError):
            p1a.compare(report(True, 1, "live"), old)
        self.assertTrue(p1a.failed({"checks": []}))

    def test_baseline_cannot_be_overwritten(self):
        import contextlib
        import io
        with patch.object(sys, "argv", ["p1a", "--baseline", "base.json", "--out", "base"]), \
             contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            p1a.main()
        self.assertEqual(exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
