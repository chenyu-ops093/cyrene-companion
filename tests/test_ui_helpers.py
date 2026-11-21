"""ui/ 里那些纯函数的行为测试。

为什么专门给它们写测试：它们是 2026-11 从 app.py 搬出来的，
AppTest 只渲染默认那一页，点不到「日记」「语音」「换会话」这些分支——
搬错了它也不会红。所以这里直接点名测试，把搬家的风险钉住。

    python -m unittest tests.test_ui_helpers -v
"""
from __future__ import annotations

import pathlib
import sys
import unittest

# ===== 目录调整补丁（2026-11 整理）：本文件原在项目根，现移入子目录 =====
import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
del _sys, _pathlib, _p
# ===== 补丁结束 =====


class AudioMimeTest(unittest.TestCase):
    """按文件头判音频类型——判错她就会静音，所以值得单独钉。"""

    def test_wav(self):
        from ui.voice import _audio_mime

        self.assertEqual(_audio_mime(b"RIFF....WAVEfmt "), "audio/wav")

    def test_mp3_id3(self):
        from ui.voice import _audio_mime

        self.assertEqual(_audio_mime(b"ID3\x04\x00\x00"), "audio/mpeg")

    def test_mp3_frame_sync(self):
        from ui.voice import _audio_mime

        for head in (b"\xff\xfb\x90\x00", b"\xff\xf3\x90\x00", b"\xff\xf2\x90\x00"):
            self.assertEqual(_audio_mime(head), "audio/mpeg", head)

    def test_empty_defaults_to_mp3(self):
        from ui.voice import _audio_mime

        self.assertEqual(_audio_mime(b""), "audio/mpeg")


class SessionLabelTest(unittest.TestCase):
    def test_normal(self):
        from ui.sessions import _session_label

        label = _session_label(
            {"title": "聊聊天气", "message_count": 7, "updated_at": "2026-11-04 23:10:00"}
        )
        self.assertIn("聊聊天气", label)
        self.assertIn("7", label)
        # 标签里只留"月-日 时:分"，年份是截掉的（[5:16]）
        self.assertIn("11-04 23:10", label)

    def test_missing_fields_dont_crash(self):
        from ui.sessions import _session_label

        label = _session_label({})
        self.assertIn("未命名会话", label)


class AssetsTest(unittest.TestCase):
    def test_asset_returns_path_only_if_exists(self):
        from ui import assets

        self.assertIsNone(assets._asset("绝对不存在的图片_xyz.png"))
        self.assertEqual(assets._asset("logo.png"), "logo.png")

    def test_avatars_have_fallback(self):
        from ui import assets

        # 图片缺失时不能是 None，否则 st.chat_message(avatar=None) 会退化
        self.assertTrue(assets.USER_AVATAR)
        self.assertTrue(assets.AI_AVATAR)


class RerunCacheTest(unittest.TestCase):
    """每次重跑都要用的缓存：命中就不要再算，过期就得重算。"""

    def setUp(self):
        from ui import rerun_cache

        rerun_cache.drop()

    def test_hit_within_ttl(self):
        from ui import rerun_cache

        calls = []

        def make():
            calls.append(1)
            return len(calls)

        self.assertEqual(rerun_cache.cached("k", 60, make), 1)
        self.assertEqual(rerun_cache.cached("k", 60, make), 1)
        self.assertEqual(len(calls), 1, "ttl 内不该重复执行")

    def test_expired_recomputes(self):
        from ui import rerun_cache

        calls = []

        def make():
            calls.append(1)
            return len(calls)

        rerun_cache.cached("k", 0, make)
        self.assertEqual(rerun_cache.cached("k", 0, make), 2, "ttl=0 必须重算")

    def test_drop_prefix_and_exception_not_cached(self):
        from ui import rerun_cache

        rerun_cache.cached("reading_notes", 60, lambda: 1)
        rerun_cache.cached("rag_counts", 60, lambda: 2)
        rerun_cache.drop("reading")
        self.assertEqual(rerun_cache.cached("reading_notes", 60, lambda: 9), 9)
        self.assertEqual(rerun_cache.cached("rag_counts", 60, lambda: 8), 2)

        def boom():
            raise ValueError("boom")

        with self.assertRaises(ValueError):
            rerun_cache.cached("bad", 60, boom)
        with self.assertRaises(ValueError):
            rerun_cache.cached("bad", 60, boom)  # 异常不该被缓存成结果


class FacadeKeptTest(unittest.TestCase):
    """app.py 里必须还能拿到这些名字——搬走的是实现，不是接口。"""

    def test_names_still_visible_from_app(self):
        src = (pathlib.Path(__file__).resolve().parents[1] / "app.py").read_text(
            encoding="utf-8"
        )
        for name in ("_key_setup_panel", "_session_label", "_switch_session",
                     "_resolve_session_id", "_goto", "_render_diary_page",
                     "_render_timeline_page", "play_voice", "_audio_mime",
                     "LOGO", "USER_AVATAR", "AI_AVATAR"):
            self.assertIn(name, src, f"app.py 里看不到 {name} 了，老调用点会 NameError")


if __name__ == "__main__":
    unittest.main()
