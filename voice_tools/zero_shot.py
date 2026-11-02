"""零样本克隆试听：用一段她的语音 + 原文，生成指定句子的音频。

用法（在 venv 里跑）：
    python voice_tools/zero_shot.py --ref voice_ref/ref_candidates/B.wav \
        --prompt "然后我就会笑着醒来，开启美好的一天。" \
        --text "好久不见，伙伴。今天也辛苦了。" --out voice_ref/preview/B_test.wav
"""

from __future__ import annotations

import argparse
import os

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
import sys
import time
from pathlib import Path

GSV_ROOT = Path(r"D:\XilianVoice\GPT-SoVITS")
SHIMS = Path(__file__).resolve().parent / "shims"
sys.path.insert(0, str(SHIMS))                    # jieba_fast 等垫片
sys.path.insert(0, str(GSV_ROOT))
sys.path.insert(0, str(GSV_ROOT / "GPT_SoVITS"))   # AR / module / feature_extractor 都在这里

CALLER_CWD = Path.cwd()     # 必须在 chdir 之前记住调用者的目录（相对路径都相对它解析）
os.chdir(GSV_ROOT)          # 配置里的权重路径是相对 cwd 的


def _abs(path_str: str) -> Path:
    p = Path(path_str)
    return p if p.is_absolute() else (CALLER_CWD / p)


def _patch_torchaudio_load() -> None:
    """新版 torchaudio.load 需要 torchcodec（Windows 还要另装 FFmpeg 库）。
    这里换成 soundfile 读盘，绕开这个坑。"""
    import numpy as np
    import soundfile as sf
    import torch
    import torchaudio

    def _load(path, **kwargs):
        data, sr = sf.read(str(path), always_2d=True)
        wav = torch.from_numpy(data.T.astype(np.float32))   # (channels, frames)
        return wav, sr

    torchaudio.load = _load


def build_tts():
    _patch_torchaudio_load()
    from GPT_SoVITS.TTS_infer_pack.TTS import TTS, TTS_Config

    model_cfg = {
        "device": "cpu",
        "is_half": False,
        "version": "v2",
        "t2s_weights_path": "GPT_SoVITS/pretrained_models/gsv-v2final-pretrained/s1bert25hz-5kh-longer-epoch=12-step=369668.ckpt",
        "vits_weights_path": "GPT_SoVITS/pretrained_models/gsv-v2final-pretrained/s2G2333k.pth",
        "cnhuhbert_base_path": "GPT_SoVITS/pretrained_models/chinese-hubert-base",
        "bert_base_path": "GPT_SoVITS/pretrained_models/chinese-roberta-wwm-ext-large",
    }
    t0 = time.time()
    config = TTS_Config({"custom": model_cfg})
    print(f"  配置就绪 {time.time() - t0:.1f}s | version={config.version} device={config.device}", flush=True)
    t0 = time.time()
    tts = TTS(config)
    print(f"  模型加载 {time.time() - t0:.1f}s", flush=True)
    return tts


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ref", required=True)
    parser.add_argument("--prompt", required=True, help="参考音频里说的原话")
    parser.add_argument("--text", required=True, help="要生成的句子")
    parser.add_argument("--out", required=True)
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    import numpy as np
    import soundfile as sf

    tts = build_tts()

    inputs = {
        "text": args.text,
        "text_lang": "zh",
        "ref_audio_path": str(_abs(args.ref).resolve()),
        "prompt_text": args.prompt,
        "prompt_lang": "zh",
        "top_k": 15,
        "top_p": 1.0,
        "temperature": 1.0,
        "text_split_method": "cut5",
        "batch_size": 1,
        "speed_factor": args.speed,
        "seed": args.seed,
        "parallel_infer": True,
        "repetition_penalty": 1.35,
    }

    t0 = time.time()
    print("  开始合成…（CPU 会比较慢，请等）", flush=True)
    chunks = []
    sr_out = None
    for sr, audio in tts.run(inputs):
        sr_out = sr
        chunks.append(audio)
    elapsed = time.time() - t0
    if not chunks:
        print("  合成失败：没有输出")
        return 1

    audio = np.concatenate(chunks) if len(chunks) > 1 else chunks[0]
    out = _abs(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out), audio, sr_out or 32000)
    dur = len(audio) / (sr_out or 32000)
    print(f"  完成: {out}  {dur:.1f}s 音频 | 耗时 {elapsed:.1f}s（{elapsed / max(dur, 0.1):.1f}x 实时）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
