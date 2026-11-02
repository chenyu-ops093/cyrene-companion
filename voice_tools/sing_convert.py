"""分块换音色：把长歌切成小块逐段转换，避免 6GB 显存爆掉。

在 Seed-VC 的环境里跑（D:\\XilianSVC\\venv_svc），cwd 必须是 D:\\XilianSVC\\seed-vc。

用法：
    python sing_convert.py --source vocals.wav --target ref.wav --output out_dir \
        --chunk 22 --overlap 0.4 --steps 10

原理：模型对象只加载一次，然后循环调用 convert_voice_with_streaming 处理每一块；
块之间有 overlap，拼接时按 overlap 交叉淡化，避免接缝感。
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
import yaml
from omegaconf import DictConfig

# hydra 按模块路径实例化，必须让 seed-vc 目录在 sys.path 里（否则找不到 modules.*）
SEED_VC_ROOT = Path(r"D:\XilianSVC\seed-vc")
if str(SEED_VC_ROOT) not in sys.path:
    sys.path.insert(0, str(SEED_VC_ROOT))
os.chdir(SEED_VC_ROOT)


def build_wrapper(args):
    from hydra.utils import instantiate

    cfg = DictConfig(yaml.safe_load(open("configs/v2/vc_wrapper.yaml", "r")))
    wrapper = instantiate(cfg)
    wrapper.load_checkpoints(
        ar_checkpoint_path=args.ar_checkpoint_path,
        cfm_checkpoint_path=args.cfm_checkpoint_path,
    )
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    wrapper.to(device)
    wrapper.eval()
    wrapper.setup_ar_caches(max_batch_size=1, max_seq_len=4096, dtype=torch.float16, device=device)
    return wrapper, device


def convert_chunk(wrapper, device, chunk_path: Path, target: str, args, out_path: Path) -> float:
    gen = wrapper.convert_voice_with_streaming(
        source_audio_path=str(chunk_path),
        target_audio_path=target,
        diffusion_steps=args.steps,
        length_adjust=args.length_adjust,
        intelligebility_cfg_rate=args.intelligibility_cfg_rate,
        similarity_cfg_rate=args.similarity_cfg_rate,
        top_p=args.top_p,
        temperature=args.temperature,
        repetition_penalty=args.repetition_penalty,
        convert_style=args.convert_style,
        anonymization_only=args.anonymization_only,
        device=device,
        dtype=torch.float16,
        stream_output=True,
    )
    # 生成器每次 yield 的是 (mp3字节, (采样率, 音频tensor)) —— 踩过坑，别直接当音频用
    last = None
    for output in gen:
        last = output
    if last is None or last[1] is None:
        raise RuntimeError("该块没有输出")
    save_sr, audio_obj = last[1]

    if torch.is_tensor(audio_obj):
        audio = audio_obj.detach().float().cpu().numpy()
    else:
        audio = np.asarray(audio_obj, dtype=np.float32)
    audio = np.squeeze(audio)
    if audio.ndim == 0:
        audio = audio.reshape(1)
    elif audio.ndim > 1:
        audio = audio.mean(axis=0)
    audio = np.ascontiguousarray(audio, dtype=np.float32)
    sf.write(str(out_path), audio.astype(np.float32), save_sr)
    args.sr_out = save_sr   # 后续拼接用真实采样率
    return len(audio) / save_sr


def fade_edges(audio: np.ndarray, sr: int, fade_sec: float) -> np.ndarray:
    n = min(int(fade_sec * sr), len(audio) // 2)
    if n <= 0:
        return audio
    ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
    audio[:n] *= ramp
    audio[-n:] *= ramp[::-1]
    return audio


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--source", required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--chunk", type=float, default=22.0, help="每块秒数")
    p.add_argument("--overlap", type=float, default=0.4, help="块间重叠秒数")
    p.add_argument("--steps", type=int, default=10)
    p.add_argument("--length-adjust", type=float, default=1.0)
    p.add_argument("--intelligibility-cfg-rate", type=float, default=0.7)
    p.add_argument("--similarity-cfg-rate", type=float, default=0.75)
    p.add_argument("--top-p", type=float, default=0.9)
    p.add_argument("--temperature", type=float, default=0.9)
    p.add_argument("--repetition-penalty", type=float, default=1.1)
    p.add_argument("--convert-style", action="store_true")
    p.add_argument("--anonymization-only", action="store_true")
    p.add_argument("--ar-checkpoint-path", default=None)
    p.add_argument("--cfm-checkpoint-path", default=None)
    p.add_argument("--sr-out", type=int, default=22050)
    args = p.parse_args()

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = out_dir / "chunks"
    tmp_dir.mkdir(exist_ok=True)

    data, sr = sf.read(args.source, always_2d=True)
    mono = data.mean(axis=1).astype(np.float32)
    total = len(mono) / sr
    print(f"源: {args.source}  总时长 {total:.1f}s  采样率 {sr}")

    step = max(1.0, args.chunk - args.overlap)
    spans: list[tuple[float, float]] = []
    t = 0.0
    while t < total - 0.2:
        spans.append((t, min(total, t + args.chunk)))
        t += step
    print(f"切成 {len(spans)} 块（每块 {args.chunk}s，重叠 {args.overlap}s）")

    # 逐块导出源片段
    src_chunks: list[Path] = []
    for i, (a, b) in enumerate(spans, 1):
        path = tmp_dir / f"src_{i:03d}.wav"
        sf.write(str(path), mono[int(a * sr):int(b * sr)], sr, subtype="PCM_16")
        src_chunks.append(path)

    t0 = time.time()
    wrapper, device = build_wrapper(args)
    print(f"模型加载完成 {time.time() - t0:.1f}s  device={device}")

    outs: list[Path] = []
    for i, path in enumerate(src_chunks, 1):
        out_path = tmp_dir / f"conv_{i:03d}.wav"
        t1 = time.time()
        dur = convert_chunk(wrapper, device, path, args.target, args, out_path)
        print(f"  块 {i}/{len(src_chunks)}: 源 {spans[i-1][1]-spans[i-1][0]:.1f}s → {dur:.1f}s "
              f"（{time.time() - t1:.1f}s）", flush=True)
        outs.append(out_path)

    # 拼接：按 overlap 交叉淡化
    sr_out = args.sr_out
    pieces: list[np.ndarray] = []
    for path in outs:
        seg, _ = sf.read(str(path), always_2d=True)
        seg = seg.mean(axis=1).astype(np.float32)
        pieces.append(seg)

    fade = args.overlap
    result = pieces[0].copy()
    for piece in pieces[1:]:
        n_fade = min(int(fade * sr_out), len(result) // 2, len(piece) // 2)
        if n_fade > 0:
            head = piece[:n_fade] * np.linspace(0, 1, n_fade, dtype=np.float32)
            result[-n_fade:] = result[-n_fade:] * np.linspace(1, 0, n_fade, dtype=np.float32) + head
            result = np.concatenate([result, piece[n_fade:]])
        else:
            result = np.concatenate([result, piece])

    peak = float(np.max(np.abs(result))) or 1.0
    if peak > 0.97:
        result = result / peak * 0.95
    final = out_dir / "vocals_her.wav"
    sf.write(str(final), result, sr_out, subtype="PCM_16")
    print(f"\n完成: {final}  {len(result) / sr_out:.1f}s  峰值 {peak:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
