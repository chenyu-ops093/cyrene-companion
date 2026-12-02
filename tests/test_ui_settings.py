"""外观设置（主题 / 头像 / 背景）的离线测试。

只写 test_sandbox_db/，不碰真实 static/user_assets 与 ui_settings.json。
"""
from __future__ import annotations

import io
import shutil
import sys
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from PIL import Image

from ui import settings as ui_settings
from ui.assets import avatar_for, topbar_avatar
from ui_styles import build_css


def _png(color=(255, 180, 200), size=(600, 400)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


class UiSettingsTest(unittest.TestCase):
    def setUp(self):
        self.root = _ROOT / "test_sandbox_db" / "_ui_settings_test"
        shutil.rmtree(self.root, ignore_errors=True)
        (self.root / "static" / "user_assets").mkdir(parents=True)
        self.old_file = ui_settings.SETTINGS_FILE
        self.old_asset = ui_settings.ASSET_DIR
        ui_settings.SETTINGS_FILE = self.root / "ui_settings.json"
        ui_settings.ASSET_DIR = self.root / "static" / "user_assets"
        ui_settings._cache["mtime"] = None
        ui_settings._cache["data"] = None

    def tearDown(self):
        ui_settings.SETTINGS_FILE = self.old_file
        ui_settings.ASSET_DIR = self.old_asset
        ui_settings._cache["mtime"] = None
        ui_settings._cache["data"] = None
        shutil.rmtree(self.root, ignore_errors=True)

    def test_defaults(self):
        data = ui_settings.load()
        self.assertEqual(data["theme"], "sakura")
        self.assertEqual(data["font_size"], 15.5)
        self.assertEqual(data["background"], "")

    def test_clamps_and_invalid_theme(self):
        data = ui_settings.save({"theme": "mist", "bg_veil": 99, "font_size": 99})
        self.assertEqual(data["theme"], "mist")
        self.assertEqual(data["bg_veil"], 0.8)
        self.assertEqual(data["font_size"], 18.0)
        self.assertEqual(ui_settings.save({"theme": "nope"})["theme"], "sakura")

    def test_save_image_and_url(self):
        rel = ui_settings.save_image("avatar_ai", _png())
        self.assertEqual(rel, "static/user_assets/avatar_ai.png")
        self.assertTrue((ui_settings.ASSET_DIR / "avatar_ai.png").is_file())
        url = ui_settings.asset_url(rel)
        self.assertTrue(url.startswith("/app/static/user_assets/"))
        self.assertIn("?v=", url)

    def test_invalid_image_rejected(self):
        with self.assertRaises(ValueError):
            ui_settings.save_image("avatar_ai", b"not an image")

    def test_theme_css_and_background(self):
        bg = ui_settings.save_image("background", _png())
        ui_settings.save({"theme": "mist", "background": bg, "font_size": 16})
        css = build_css(ui_settings.load())
        self.assertIn("#7aa7d9", css)
        self.assertIn("/app/static/user_assets/background.jpg", css)
        self.assertIn("16.0px", css)

    def test_avatar_and_topbar_use_custom(self):
        rel = ui_settings.save_image("avatar_ai", _png())
        ui_settings.save({"avatar_ai": rel})
        self.assertIn("/app/static/user_assets/avatar_ai.png", avatar_for("ai"))
        self.assertIn("/app/static/user_assets/avatar_ai.png", topbar_avatar())

    def test_reset(self):
        ui_settings.save({"theme": "warm", "bg_veil": 0.6})
        data = ui_settings.reset()
        self.assertEqual(data["theme"], "sakura")
        self.assertEqual(data["bg_veil"], 0.28)


if __name__ == "__main__":
    unittest.main()
