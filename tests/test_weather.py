
# ===== 目录调整补丁（2026-11 整理）：本文件原在项目根，现移入子目录 =====
# 作用：找到项目根（有 config.py 的那一层），保证 import 本地模块、以及所有
# "相对项目根"的路径照样能用。跟本文件在几层目录里无关——别再改成写死的 parents[N]。
import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
del _sys, _pathlib, _p
# ===== 补丁结束 =====
import os
import requests
from dotenv import load_dotenv

# 加载 .env 里的 API Key
load_dotenv()
api_key = os.getenv("QWEATHER_API_KEY")
# 你提供的专属 API Host
api_host = "https://kx3aatg55n.re.qweatherapi.com"

if not api_key:
    print("❌ 错误：在 .env 文件中没有找到 QWEATHER_API_KEY！")
    exit()

print(f"🔑 正在使用 Key: {api_key[:5]}... (已隐藏后续字符)")

# ================= 第一步：测试城市搜索 =================
print("\n--- 测试 1: 城市搜索 (GeoAPI) ---")
geo_url = f"{api_host}/geo/v2/city/lookup?location=北京&key={api_key}"
print(f"🌐 请求 URL: {geo_url}")

try:
    resp = requests.get(geo_url, timeout=10)
    print(f"📡 状态码: {resp.status_code}")
    data = resp.json()
    
    if data.get("code") == "200":
        location_id = data["location"][0]["id"]
        print(f"✅ 成功获取北京 ID: {location_id}")
        
        # ================= 第二步：测试天气查询 =================
        print("\n--- 测试 2: 实时天气 (Weather Now) ---")
        weather_url = f"{api_host}/v7/weather/now?location={location_id}&key={api_key}"
        print(f"🌐 请求 URL: {weather_url}")
        
        resp2 = requests.get(weather_url, timeout=10)
        print(f"📡 状态码: {resp2.status_code}")
        weather_data = resp2.json()
        
        if weather_data.get("code") == "200":
            print("\n🎉 恭喜！天气 API 全线测试成功！返回数据如下：")
            print(f"城市: 北京")
            print(f"温度: {weather_data['now']['temp']}度")
            print(f"天气: {weather_data['now']['text']}")
            print(f"风向: {weather_data['now']['windDir']} {weather_data['now']['windScale']}级")
        else:
            print(f"\n❌ 天气查询失败，返回错误: {weather_data}")
    else:
        print(f"\n❌ 城市搜索失败，返回错误: {data}")
except Exception as e:
    print(f"\n❌ 发生网络异常: {e}")