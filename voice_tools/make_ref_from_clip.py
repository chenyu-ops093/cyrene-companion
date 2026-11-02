"""把 2~4 秒的短片段，在原录音里扩成 6 秒的可用参考音频。

原理：片段名 cNNN.wav 是从 interactive_8m.wav 切出来的，用互相关找到它在原录音里的位置，
然后取它前后一共 6 秒（尽量以片段为中心）。

用法：
    python voice_tools/make_ref_from_clip.py voice_ref/clips8m/c047.wav voice_ref/ref_lively.wav 6.0
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import soundfile as sf

SOURCE = Path("voice_ref/interactive_8m.wav")
SR = 16000


def load_mono16k(path: Path) -> np.ndarray:
    data, sr = sf.read(str(path), always_2d=True)
    x = data.mean(axis=1).astype(np.float32)
    if sr != SR:
        n = int(len(x) * SR / sr)
        x = np.interp(np.linspace(0, len(x), n, endpoint=False), np.arange(len(x)), x).astype(np.float32)
    return x


def locate(clip: np.ndarray, source: np.ndarray) -> int:
    """返回片段在 source 中的起始采样点（互相关，取峰值）。"""
    # 用片段中间 60% 做模板，避免首尾静音影响
    n = len(clip)
    a, b = int(n * 0.2), int(n * 0.8)
    template = clip[a:b]
    template = template - template.mean()
    corr = np.correlate(source, template, mode="valid")
    pos = int(np.argmax(corr)) - a
    return max(0, pos)


def main() -> int:
    if len(sys.argv) < 3:
        print("用法: make_ref_from_clip.py <片段> <输出> [时长=6.0]")
        return 1
    clip_path, out_path = Path(sys.argv[1]), Path(sys.argv[2])
    target_dur = float(sys.argv[3]) if len(sys.argv) > 3 else 6.0

    source = load_mono16k(SOURCE)
    clip = load_mono16k(clip_path)
    start = locate(clip, source)
    print(f"   片段 {clip_path.name}: {len(clip) / SR:.1f}s → 在原录音 {start / SR:.1f}s 处")

    want = int(target_dur * SR)
    center = start + len(clip) // 2
    a = max(0, center - want // 2)
    b = min(len(source), a + want)
    a = max(0, b - want)
    seg = source[a:b].copy()

    # 峰值归一化 + 两端 40ms 淡入淡出（避免爆音）
    peak = float(np.max(np.abs(seg))) or 1.0
    seg = (seg / peak * 0.85).astype(np.float32)
    fade = int(0.04 * SR)
    seg[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
    seg[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)

    # 如果这段里有长静音，简单裁掉首尾
    frame = int(0.02 * SR)
    env = np.array([np.sqrt(np.mean(seg[i:i + frame] ** 2)) for i in range(0, len(seg) - frame, frame)])
    thr = max(env.max() * 0.06, 1e-4)
    voiced = np.where(env >= thr)[0]
    if len(voiced) > 10:
        s = max(0, voiced[0] * frame - int(0.1 * SR))
        e = min(len(seg), (voiced[-1] + 1) * frame + int(0.15 * SR))
        seg = seg[s:e]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), seg, SR, subtype="PCM_16")
    print(f"   已输出 {out_path}  {len(seg) / SR:.2f}s")
    if len(seg) / SR < 3.0:
        print("   ⚠️ 仍短于 3 秒，GPT-SoVITS 可能拒收")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
