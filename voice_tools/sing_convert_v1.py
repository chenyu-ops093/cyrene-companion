"""用 Seed-VC V1 + f0 条件（关闭自动移调）分块转换整首歌，保住原音高。

背景：V2 不带 f0 → 走调；V1 + auto_f0_adjust=True 会主动降调；本脚本用
f0-condition=True + auto-f0-adjust=False（实测基频 313.7 → 313.7 Hz，完全对齐）。

用法（在 D:\\XilianSVC\\venv_svc 里跑，cwd 无所谓）：
    python sing_convert_v1.py --source vocals.wav --target ref.wav --output out_dir \
        --chunk 18 --overlap 0.4 --steps 20
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

SEED_VC = Path(r"D:\XilianSVC\seed-vc")
PY = Path(r"D:\XilianSVC\venv_svc\Scripts\python.exe")
FFMPEG_DIR = Path(
    r"C:\Users\Administrator\AppData\Local\Microsoft\WinGet\Packages"
    r"\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-full_build\bin"
)


def log(msg: str) -> None:
    print(f"  {msg}", flush=True)


def convert_chunk(chunk: Path, target: Path, out_dir: Path, steps: int, src_sr: int) -> Path:
    """调 Seed-VC V1 跑一块，返回输出文件。"""
    import os

    env = os.environ.copy()
    # 模型已缓存在本地：禁止联网校验，并绕开可能失效的系统代理（踩过：代理挂了导致整批失败）
    env['HF_HUB_OFFLINE'] = '1'
    env['TRANSFORMERS_OFFLINE'] = '1'
    env['NO_PROXY'] = '*'
    env['HTTP_PROXY'] = ''
    env['HTTPS_PROXY'] = ''

    env["PATH"] = f"{FFMPEG_DIR};" + env.get("PATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    cmd = [
        str(PY), "inference.py",
        "--source", str(chunk),
        "--target", str(target),
        "--output", str(out_dir),
        "--f0-condition", "True",
        "--auto-f0-adjust", "False",     # ★ 关键：不要自动移调，否则整体降调
        "--diffusion-steps", str(steps),
        "--inference-cfg-rate", "0.7",
    ]
    proc = subprocess.run(cmd, cwd=str(SEED_VC), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        log(f"    子进程失败：{(proc.stderr or '')[-400:]}")
        return None  # type: ignore[return-value]
    made = sorted(out_dir.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
    return made[0] if made else None  # type: ignore[return-value]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--target", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--chunk", type=float, default=18.0)
    ap.add_argument("--overlap", type=float, default=0.4)
    ap.add_argument("--steps", type=int, default=20)
    args = ap.parse_args()

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_dir / "chunks_v1"
    tmp.mkdir(exist_ok=True)

    data, sr = sf.read(args.source, always_2d=True)
    mono = data.mean(axis=1).astype(np.float32)
    total = len(mono) / sr
    log(f"源：{Path(args.source).name}  {total:.1f}s  {sr}Hz")

    step = max(1.0, args.chunk - args.overlap)
    spans: list[tuple[float, float]] = []
    t = 0.0
    while t < total - 0.2:
        spans.append((t, min(total, t + args.chunk)))
        t += step
    log(f"切成 {len(spans)} 块（{args.chunk}s/块，重叠 {args.overlap}s，{args.steps} 步）")

    pieces: list[np.ndarray] = []
    for i, (a, b) in enumerate(spans, 1):
        chunk_path = tmp / f"src_{i:03d}.wav"
        sf.write(str(chunk_path), mono[int(a * sr):int(b * sr)], sr, subtype="PCM_16")
        chunk_out = tmp / f"out_{i:03d}"
        chunk_out.mkdir(exist_ok=True)

        # 断点续跑：这一块已经有输出就直接复用
        existing = sorted(chunk_out.glob('*.wav'), key=lambda p: p.stat().st_mtime, reverse=True)
        if existing:
            seg, sr_o = sf.read(str(existing[0]), always_2d=True)
            seg = seg.mean(axis=1).astype(np.float32)
            log(f'  块 {i}/{len(spans)} 复用已有输出（{len(seg)/sr_o:.1f}s）')
            pieces.append(seg)
            if i == 1: out_sr = sr_o
            continue

        t1 = time.time()
        made = convert_chunk(chunk_path, Path(args.target), chunk_out, args.steps, sr)
        if made is None:
            log(f"  块 {i}/{len(spans)} 失败，跳过")
            pieces.append(np.zeros(int((b - a) * 22050), dtype=np.float32))
            continue
        seg, sr_o = sf.read(str(made), always_2d=True)
        seg = seg.mean(axis=1).astype(np.float32)
        log(f"  块 {i}/{len(spans)}: {b - a:.1f}s → {len(seg) / sr_o:.1f}s（{time.time() - t1:.0f}s）")
        pieces.append(seg)
        if i == 1:
            out_sr = sr_o

    out_sr = locals().get("out_sr", 22050)
    log(f"拼接（输出采样率 {out_sr}）")
    fade = int(args.overlap * out_sr)
    result = pieces[0].copy()
    for piece in pieces[1:]:
        n_fade = min(fade, len(result) // 2, len(piece) // 2)
        if n_fade > 0:
            head = piece[:n_fade] * np.linspace(0, 1, n_fade, dtype=np.float32)
            result[-n_fade:] = result[-n_fade:] * np.linspace(1, 0, n_fade, dtype=np.float32) + head
            result = np.concatenate([result, piece[n_fade:]])
        else:
            result = np.concatenate([result, piece])

    peak = float(np.max(np.abs(result))) or 1.0
    if peak > 0.97:
        result = result / peak * 0.95
    final = out_dir / "vocals_her_v1.wav"
    sf.write(str(final), result, out_sr, subtype="PCM_16")
    log(f"完成：{final}  {len(result) / out_sr:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
