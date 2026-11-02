"""从她的素材里挑"情绪更丰富"的参考音频。

打分维度：
- F0 标准差（半音）：起伏大 = 有情绪
- 语速（字/秒 近似：有声段占比 × 能量）
- 有效语音时长（太短不适合当参考）
- 静音比例（太高说明有长停顿）

用法：python voice_tools/pick_refs.py [前N个]
输出：voice_ref/ref_candidates/ 里放候选，并打印排名
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

SRC = Path("voice_ref/clips8m")
OUT = Path("voice_ref/ref_candidates")


def analyze(path: Path) -> dict | None:
    data, sr = sf.read(str(path), always_2d=True)
    x = data.mean(axis=1).astype(np.float32)
    if sr != 16000:
        n = int(len(x) * 16000 / sr)
        x = np.interp(np.linspace(0, len(x), n, endpoint=False), np.arange(len(x)), x).astype(np.float32)
        sr = 16000
    dur = len(x) / sr
    if dur < 2.5:
        return None

    frame, hop = int(sr * 0.04), int(sr * 0.02)
    lo, hi = int(sr / 450), int(sr / 70)
    f0s: list[float] = []
    energies: list[float] = []
    for i in range(0, len(x) - frame, hop):
        seg = x[i:i + frame] * np.hanning(frame)
        e = float(np.sqrt(np.mean(seg ** 2)))
        energies.append(e)
        if e < 0.012:
            continue
        ac = np.correlate(seg, seg, mode="full")[frame - 1:]
        rng = ac[lo:hi]
        if not len(rng) or rng.max() <= 0:
            continue
        lag = lo + int(np.argmax(rng))
        if lag:
            f0s.append(sr / lag)

    if len(f0s) < 30:
        return None
    f0 = np.array(f0s)
    median = float(np.median(f0))
    if median <= 0:
        return None
    semis = 12 * np.log2(f0 / median)
    voiced_ratio = len(f0s) / max(1, len(energies))
    energy_mean = float(np.mean(np.array(energies)))
    return {
        "path": path,
        "dur": dur,
        "f0_median": median,
        "f0_std_cent": float(np.std(semis) * 100),   # 半音 → 音分，越大越有起伏
        "voiced_ratio": voiced_ratio,
        "energy": energy_mean,
        "score": float(np.std(semis) * 100) * 0.7 + voiced_ratio * 60 + dur * 1.5,
    }


def main() -> int:
    top_n = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    clips = sorted(SRC.glob("*.wav"))
    print(f"   分析 {len(clips)} 段…")
    results = [r for r in (analyze(p) for p in clips) if r]
    results.sort(key=lambda r: r["score"], reverse=True)

    OUT.mkdir(parents=True, exist_ok=True)
    print()
    print("   排名  文件            时长  F0中位  音分标准差  有声占比  得分")
    for i, r in enumerate(results[:top_n], 1):
        print(
            f"   {i:>3}   {r['path'].name:16} {r['dur']:4.1f}s {r['f0_median']:6.1f}Hz "
            f"{r['f0_std_cent']:8.0f}   {r['voiced_ratio'] * 100:5.1f}%  {r['score']:6.1f}"
        )
        shutil.copy2(r["path"], OUT / f"top{i:02d}_{r['path'].name}")

    print()
    print(f"   候选已复制到 {OUT}/")
    print("   最平静的几段（做对比用）:")
    for r in results[-3:]:
        print(f"      {r['path'].name:16} {r['dur']:4.1f}s 音分标准差 {r['f0_std_cent']:5.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
