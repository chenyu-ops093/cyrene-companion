"""和风天气 Key / Host 的离线测试（只写 test_sandbox_db/，不碰真实 .env）。"""
from __future__ import annotations

import os
import shutil
import sys
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from ui import weather_key


class WeatherKeyTest(unittest.TestCase):
    def setUp(self):
        self.root = _ROOT / "test_sandbox_db" / "_weather_key_test"
        shutil.rmtree(self.root, ignore_errors=True)
        self.root.mkdir(parents=True)
        self.old_file = weather_key.ENV_FILE
        self.old_key = os.environ.pop(weather_key.KEY_NAME, None)
        self.old_host = os.environ.pop(weather_key.HOST_NAME, None)
        weather_key.ENV_FILE = self.root / ".env"

    def tearDown(self):
        weather_key.ENV_FILE = self.old_file
        for name, old in ((weather_key.KEY_NAME, self.old_key), (weather_key.HOST_NAME, self.old_host)):
            os.environ.pop(name, None)
            if old is not None:
                os.environ[name] = old
        shutil.rmtree(self.root, ignore_errors=True)

    def test_save_and_status(self):
        weather_key.set_env(weather_key.KEY_NAME, "abcd1234efgh")
        self.assertEqual(weather_key.get_key(), "abcd1234efgh")
        self.assertEqual(weather_key.mask("abcd1234efgh"), "abcd****efgh")
        status = weather_key.status()
        self.assertTrue(status["configured"])
        self.assertIn("****", status["masked"])
        self.assertTrue(weather_key.ENV_FILE.is_file())

    def test_update_preserves_other_keys(self):
        weather_key.ENV_FILE.write_text("OTHER=1\nQWEATHER_API_KEY=old\n", encoding="utf-8")
        weather_key.set_env(weather_key.KEY_NAME, "new-key")
        text = weather_key.ENV_FILE.read_text(encoding="utf-8")
        self.assertIn("OTHER=1", text)
        self.assertIn("QWEATHER_API_KEY=new-key", text)
        self.assertNotIn("QWEATHER_API_KEY=old", text)

    def test_clear_key(self):
        weather_key.set_env(weather_key.KEY_NAME, "key")
        weather_key.clear_key()
        self.assertEqual(weather_key.get_key(), "")
        self.assertNotIn("key", weather_key.ENV_FILE.read_text(encoding="utf-8"))
        self.assertFalse(weather_key.status()["configured"])

    def test_invalid_name_rejected(self):
        with self.assertRaises(ValueError):
            weather_key.set_env("PATH", "oops")

    def test_host_fallback(self):
        self.assertTrue(weather_key.get_host().startswith("http"))

    def test_short_key_masked(self):
        self.assertIn("****", weather_key.mask("short"))


if __name__ == "__main__":
    unittest.main()
