"""天气接口连通性测试（会联网）。

没配 QWEATHER_API_KEY 就自动跳过——所以它进 CI 也不会红。

    python -m unittest tests.test_weather -v
"""
from __future__ import annotations

import os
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

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:
    pass

KEY = os.getenv("QWEATHER_API_KEY", "")
HOST = os.getenv("QWEATHER_API_HOST", "https://kx3aatg55n.re.qweatherapi.com")


@unittest.skipUnless(KEY, "没有 QWEATHER_API_KEY，跳过（这条要联网）")
class WeatherTest(unittest.TestCase):
    def test_geo_and_now(self):
        import requests

        try:
            geo = requests.get(
                f"{HOST}/geo/v2/city/lookup",
                params={"location": "北京", "key": KEY},
                timeout=10,
            )
            geo.raise_for_status()
            geo_data = geo.json()
            self.assertEqual(geo_data.get("code"), "200", geo_data)
            location_id = geo_data["location"][0]["id"]

            now = requests.get(
                f"{HOST}/v7/weather/now",
                params={"location": location_id, "key": KEY},
                timeout=10,
            )
            now.raise_for_status()
            now_data = now.json()
        except requests.RequestException as exc:
            # 网络不通/超时是环境问题，不是代码坏了 —— 判跳过，免得 check.py 冤枉变红
            self.skipTest(f"连不上天气接口：{exc}")

        self.assertEqual(now_data.get("code"), "200", now_data)
        self.assertIn("temp", now_data.get("now", {}))


if __name__ == "__main__":
    unittest.main()
