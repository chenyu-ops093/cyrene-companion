"""对比同一句话在不同写法下的语速/流畅度（用已启动的本地声音服务）。

用法：
    python voice_tools/compare_text.py            # 跑内置的符号对照
    python voice_tools/compare_text.py "文本A" "文本B" ...

输出：voice_ref/compare/<序号>_<简短名>.wav + 每条的时长与语速
"""

from __future__ import annotations

import io
import json
import sys

import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import requests
import soundfile as sf

URL = "http://127.0.0.1:9880/tts"
OUT = Path("voice_ref/compare")

DEFAULT_CASES = [
    ("1_基线", "晚安呀，伙伴。今天也辛苦了。"),
    ("2_音符结尾", "晚安呀，伙伴。今天也辛苦了♪"),
    ("3_音符句中", "晚安呀♪，伙伴。今天也辛苦了。"),
    ("4_波浪号", "晚安呀~，伙伴。今天也辛苦了。"),
    ("5_省略号", "嗯……让人家想想呢。"),
    ("6_气泡音", "嘿嘿，伙伴今天真的好乖呢。"),
]


def ensure_service() -> bool:
    try:
        import tts_local

        if tts_local.is_up():
            return True
        print("  本地声音没在跑，先拉起来（约 30~60 秒）…")
        return tts_local.ensure_started()
    except Exception as exc:
        print(f"  拉起失败：{exc}")
        return False


def main() -> int:
    cases = DEFAULT_CASES if len(sys.argv) <= 1 else [
        (f"{i + 1}_{t[:6]}", t) for i, t in enumerate(sys.argv[1:])
    ]
    if not ensure_service():
        print("服务不可用，退出")
        return 1

    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    for name, text in cases:
        t0 = time.time()
        try:
            resp = requests.post(URL, json={"text": text, "speed": 1.0}, timeout=180)
        except Exception as exc:
            print(f"  {name:12} 请求失败 {type(exc).__name__}")
            continue
        if resp.status_code != 200:
            print(f"  {name:12} HTTP {resp.status_code} {resp.text[:60]}")
            continue

        audio, sr = sf.read(io.BytesIO(resp.content), always_2d=True)
        samples = audio.mean(axis=1)
        dur = len(samples) / sr

        frame = int(sr * 0.01)
        n = len(samples) // frame
        env = np.array(
            [np.sqrt(np.mean(samples[i * frame:(i + 1) * frame] ** 2)) for i in range(n)]
        )
        thr = max(env.max() * 0.08, 1e-4)
        voiced = np.where(env >= thr)[0]
        vo_dur = (voiced[-1] - voiced[0] + 1) * 0.01 if len(voiced) else dur

        path = OUT / f"{name}.wav"
        sf.write(str(path), samples, sr)
        rate = len(text) / vo_dur
        results.append(
            {
                "name": name,
                "text": text,
                "dur": round(dur, 2),
                "voiced": round(vo_dur, 2),
                "chars": len(text),
                "rate": round(rate, 2),
                "sec": round(time.time() - t0, 1),
            }
        )
        print(
            f"  {name:12} 总长 {dur:4.1f}s | 有声 {vo_dur:4.1f}s | {len(text)} 字 | "
            f"语速 {rate:4.2f} 字/秒 | 合成 {time.time() - t0:.1f}s"
        )

    (OUT / "_results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if len(results) > 1:
        base = results[0]
        print()
        print("  相对基线的语速变化（正数=更快）：")
        for item in results[1:]:
            print(f"    {item['name']:12} {(item['rate'] / base['rate'] - 1) * 100:+.1f}%")
    print(f"\n输出目录: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
