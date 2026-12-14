"""回写相关的两个小守卫：流被关闭时仍回调 / 同一轮天气只计一次。"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stream_guard
import weather_mute


class OnFinishTest(unittest.TestCase):
    def test_callback_runs_on_early_close(self):
        got = []

        def gen():
            yield "第一句。"
            yield "第二句。"

        wrapped = stream_guard.on_finish(gen(), lambda t: got.append(t))
        next(wrapped)
        wrapped.close()
        self.assertEqual(len(got), 1)
        self.assertIn("第一句", got[0])

    def test_callback_runs_on_normal_finish(self):
        got = []
        wrapped = stream_guard.on_finish(iter(["a", "b"]), lambda t: got.append(t))
        self.assertEqual("".join(wrapped), "ab")
        self.assertEqual(got, ["ab"])


class WeatherTurnDedupeTest(unittest.TestCase):
    OWNER = "unittest-weather"

    def setUp(self):
        self._state = weather_mute.STATE
        self._turn = weather_mute.TURN_STATE
        self._tmp = Path(__file__).resolve().parent / "_wtest"
        self._tmp.mkdir(exist_ok=True)
        weather_mute.STATE = self._tmp / "weather_mute.json"
        weather_mute.TURN_STATE = self._tmp / "weather_mute_turn.json"
        for p in (weather_mute.STATE, weather_mute.TURN_STATE):
            if p.is_file():
                p.unlink()

    def tearDown(self):
        weather_mute.STATE = self._state
        weather_mute.TURN_STATE = self._turn
        import shutil

        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_same_turn_counted_once(self):
        weather_mute.note(self.OWNER, "今天下雨啦", turn_id="T1")
        weather_mute.note(self.OWNER, "今天下雨啦", turn_id="T1")
        self.assertEqual(weather_mute.count_recent(self.OWNER), 1)

    def test_different_turns_counted(self):
        weather_mute.note(self.OWNER, "今天下雨啦", turn_id="T1")
        weather_mute.note(self.OWNER, "明天也下雨", turn_id="T2")
        self.assertEqual(weather_mute.count_recent(self.OWNER), 2)


if __name__ == "__main__":
    unittest.main()
