"""针对"后半句太快"做参数扫描。

指标：
- 总时长 / 语速
- **前半段语速 vs 后半段语速**（后者明显更高 = 尾巴加速）

用法：
    python voice_tools/sweep_tail.py                 # 用默认句子
    python voice_tools/sweep_tail.py "你的句子"
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import requests
import soundfile as sf

URL = "http://127.0.0.1:9880/tts"
OUT = Path("voice_ref/tail_sweep")

DEFAULT_TEXT = "晚安呀，伙伴。今天也辛苦了。"

# (名字, 覆盖参数)
VARIANTS = [
    ("a_cut0_speed1.0", {"split": "cut0", "speed": 1.0}),
    ("b_cut0_speed0.9", {"split": "cut0", "speed": 0.9}),
    ("c_cut0_speed0.85", {"split": "cut0", "speed": 0.85}),
    ("d_cut3", {"split": "cut3", "speed": 1.0}),
    ("e_cut5", {"split": "cut5", "speed": 1.0}),
    ("f_cut0_rp1.1_topk10", {"split": "cut0", "speed": 0.95, "repetition_penalty": 1.1, "top_k": 10}),
    ("g_cut0_temp0.7", {"split": "cut0", "speed": 0.95, "temperature": 0.7}),
    ("h_cut3_speed0.9", {"split": "cut3", "speed": 0.9}),
]


def half_rates(samples: np.ndarray, sr: int) -> tuple[float, float, float]:
    """返回 (前半段语速, 后半段语速, 总时长)，语速用"有声段内的过零/能量起伏"近似不靠谱，
    这里改用更稳的定义：有声段时长内的字数 ÷ 有声时长，并分别统计前后两半。
    """
    frame = int(sr * 0.01)
    n = len(samples) // frame
    env = np.array([np.sqrt(np.mean(samples[i * frame:(i + 1) * frame] ** 2)) for i in range(n)])
    thr = max(env.max() * 0.08, 1e-4)
    voiced = env >= thr
    idx = np.where(voiced)[0]
    if len(idx) < 10:
        return 0.0, 0.0, len(samples) / sr
    start, end = idx[0], idx[-1]
    mid = (start + end) // 2
    first = voiced[start:mid].sum() * 0.01
    second = voiced[mid:end].sum() * 0.01
    return first, second, len(samples) / sr


def main() -> int:
    text = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_TEXT
    try:
        import tts_local

        if not tts_local.is_up():
            print("  拉起本地声音服务…")
            if not tts_local.ensure_started():
                print("  服务不可用")
                return 1
    except Exception as exc:
        print(f"  服务检查失败：{exc}")
        return 1

    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    print(f"  句子：{text}")
    print(f"  字符数：{len(text)}")
    print()
    for name, overrides in VARIANTS:
        payload = {"text": text, "speed": overrides.get("speed", 1.0)}
        for key, value in overrides.items():
            if key != "speed":
                payload[key] = value
        try:
            resp = requests.post(URL, json=payload, timeout=180)
        except Exception as exc:
            print(f"  {name:22} 请求失败 {type(exc).__name__}")
            continue
        if resp.status_code != 200:
            print(f"  {name:22} HTTP {resp.status_code} {resp.text[:50]}")
            continue
        audio, sr = sf.read(io.BytesIO(resp.content), always_2d=True)
        samples = audio.mean(axis=1)
        first, second, dur = half_rates(samples, sr)
        path = OUT / f"{name}.wav"
        sf.write(str(path), samples, sr)
        ratio = (second / first) if first > 0 else 0
        results.append(
            {
                "name": name,
                "overrides": overrides,
                "dur": round(dur, 2),
                "first": round(first, 2),
                "second": round(second, 2),
                "ratio": round(ratio, 2),
            }
        )
        print(
            f"  {name:22} 时长 {dur:4.2f}s | 前半 {first:4.2f}s 后半 {second:4.2f}s | "
            f"后/前 = {ratio:4.2f}"
        )

    (OUT / "_results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print()
    print("  说明：后/前 ≈ 1.0 表示前后语速均匀；>1.1 说明后半段偏赶")
    print(f"  输出目录: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
