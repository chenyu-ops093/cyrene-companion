"""`.env` 通用 Key 读写的离线测试（只写 test_sandbox_db/）。"""
from __future__ import annotations

import os
import shutil
import sys
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from ui import env_keys


class EnvKeysTest(unittest.TestCase):
    NAME = "TEST_SVC_KEY"

    def setUp(self):
        self.root = _ROOT / "test_sandbox_db" / "_env_keys_test"
        shutil.rmtree(self.root, ignore_errors=True)
        self.root.mkdir(parents=True)
        self.old_file = env_keys.ENV_FILE
        self.old_value = os.environ.pop(self.NAME, None)
        env_keys.ENV_FILE = self.root / ".env"

    def tearDown(self):
        env_keys.ENV_FILE = self.old_file
        os.environ.pop(self.NAME, None)
        if self.old_value is not None:
            os.environ[self.NAME] = self.old_value
        shutil.rmtree(self.root, ignore_errors=True)

    def test_set_get_remove(self):
        env_keys.set_env(self.NAME, "abc123")
        self.assertEqual(env_keys.get(self.NAME), "abc123")
        self.assertIn(f"{self.NAME}=abc123", env_keys.ENV_FILE.read_text(encoding="utf-8"))
        env_keys.remove(self.NAME)
        self.assertEqual(env_keys.get(self.NAME), "")
        self.assertNotIn(f"{self.NAME}=", env_keys.ENV_FILE.read_text(encoding="utf-8"))

    def test_preserves_other_keys(self):
        env_keys.ENV_FILE.write_text("OTHER=1\n", encoding="utf-8")
        env_keys.set_env(self.NAME, "x")
        text = env_keys.ENV_FILE.read_text(encoding="utf-8")
        self.assertIn("OTHER=1", text)
        self.assertIn(f"{self.NAME}=x", text)

    def test_mask(self):
        self.assertIn("****", env_keys.mask("abcdefghijkl"))
        self.assertIn("****", env_keys.mask("short"))

    def test_invalid_name(self):
        with self.assertRaises(ValueError):
            env_keys.set_env("bad-name", "x")


if __name__ == "__main__":
    unittest.main()
