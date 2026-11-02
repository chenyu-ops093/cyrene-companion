"""语速对比：同一句话，用不同 speed_factor / 分句方式各合成一遍，量出时长和停顿。

用法（本地声音服务需在跑）：
    python voice_tools/sweep_speed.py
    python voice_tools/sweep_speed.py "自定义句子"
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import requests
import soundfile as sf

from tts_local import sanitize_for_tts

URL = "http://127.0.0.1:9880/tts"
OUT = Path("voice_ref/speed_sweep")

DEFAULT_TEXT = "好呀，歇着吧~今天啃那些难题已经很费脑子啦♪ 刷手机、发呆、或者就赖着不动都行，人家陪你~"

# (名字, 覆盖参数)
VARIANTS = [
    ("1_语速1.00_cut3", {"speed": 1.00, "split": "cut3"}),
    ("2_语速0.95_cut3", {"speed": 0.95, "split": "cut3"}),
    ("3_语速0.90_cut3", {"speed": 0.90, "split": "cut3"}),
    ("4_语速0.95_cut5", {"speed": 0.95, "split": "cut5"}),
]


def stats(samples: np.ndarray, sr: int) -> dict:
    frame = int(sr * 0.01)
    n = len(samples) // frame
    env = np.array([np.sqrt(np.mean(samples[i * frame:(i + 1) * frame] ** 2)) for i in range(n)])
    thr = max(env.max() * 0.08, 1e-4)
    voiced = env >= thr
    gaps, cur = [], 0
    for v in voiced:
        if not v:
            cur += 1
        else:
            if cur * 0.01 >= 0.12:
                gaps.append(round(cur * 0.01, 2))
            cur = 0
    return {
        "dur": round(len(samples) / sr, 2),
        "peak": round(float(np.max(np.abs(samples))), 3),
        "pauses": len(gaps),
        "pause_total": round(sum(gaps), 2),
    }


def main() -> int:
    text = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_TEXT
    clean = sanitize_for_tts(text)
    print(f"  句子（{len(clean)} 字）：{clean[:50]}")
    try:
        if requests.get("http://127.0.0.1:9880/health", timeout=3).json().get("ok") is not True:
            print("  本地声音服务没就绪，先启动它")
            return 1
    except Exception:
        print("  本地声音服务没在跑（先在设置里点「启动本地声音」）")
        return 1

    OUT.mkdir(parents=True, exist_ok=True)
    for name, over in VARIANTS:
        payload = {"text": clean, "speed": over.get("speed", 1.0)}
        if over.get("split"):
            payload["split"] = over["split"]
        try:
            resp = requests.post(URL, json=payload, timeout=300)
        except Exception as exc:
            print(f"  {name:20} 请求失败 {type(exc).__name__}")
            continue
        if resp.status_code != 200:
            print(f"  {name:20} HTTP {resp.status_code} {resp.text[:60]}")
            continue
        data, sr = sf.read(io.BytesIO(resp.content), always_2d=True)
        samples = data.mean(axis=1)
        s = stats(samples, sr)
        sf.write(str(OUT / f"{name}.wav"), samples, sr, subtype="PCM_16")
        print(
            f"  {name:20} 时长 {s['dur']:5.2f}s | 峰值 {s['peak']:.2f} | "
            f"停顿 {s['pauses']} 处 / 共 {s['pause_total']:.2f}s"
        )

    print(f"\n  输出目录: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
