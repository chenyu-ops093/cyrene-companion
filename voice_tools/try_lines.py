"""用选定的参考音频（S1）连续生成多种语气，检验"换个句子还像不像"。

GPU 可用时自动用 CUDA + 半精度，速度提升明显。
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("is_g2pw", "false")     # g2pW 吃 600MB 内存，先关

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))      # 让本脚本能 import config（纯 stdlib，安全）
from config import voice_home  # noqa: E402
from zero_shot import _patch_torchaudio_load  # noqa: E402

import torch  # noqa: E402

from GPT_SoVITS.TTS_infer_pack.TTS import TTS, TTS_Config  # noqa: E402

GSV_ROOT = voice_home()
CALLER = Path(__file__).resolve().parent.parent

REF = CALLER / "voice_ref" / "ref_sweep" / "S1_睡不着数星星.wav"
REF_TEXT = "睡不着的时候，我会数天上的星星"

LINES = [
    ("01_安慰", "今天也辛苦了，过来坐一会儿吧。"),
    ("02_俏皮", "诶？你这样说，人家会当真的哦。"),
    ("03_叮嘱", "记得吃饭呀，别又拖到很晚。"),
    ("04_思索", "嗯……让人家想想。"),
    ("05_动情", "无论过去多久，我都会等你。"),
    ("06_长句", "如果哪天你觉得累了，就把这些事都放下，人家会一直在这儿，等你慢慢缓过来。"),
]

OUT = CALLER / "voice_ref" / "s1_lines"
OUT.mkdir(parents=True, exist_ok=True)

use_cuda = torch.cuda.is_available()
model_cfg = {
    "device": "cuda" if use_cuda else "cpu",
    "is_half": bool(use_cuda),
    "version": "v2",
    "t2s_weights_path": "GPT_SoVITS/pretrained_models/gsv-v2final-pretrained/s1bert25hz-5kh-longer-epoch=12-step=369668.ckpt",
    "vits_weights_path": "GPT_SoVITS/pretrained_models/gsv-v2final-pretrained/s2G2333k.pth",
    "cnhuhbert_base_path": "GPT_SoVITS/pretrained_models/chinese-hubert-base",
    "bert_base_path": "GPT_SoVITS/pretrained_models/chinese-roberta-wwm-ext-large",
}

print(f"设备: {'cuda' if use_cuda else 'cpu'} | 参考: {REF.name}")
print(f"参考原文: {REF_TEXT}")
print()

_patch_torchaudio_load()
t0 = time.time()
tts = TTS(TTS_Config({"custom": model_cfg}))
print(f"模型加载 {time.time() - t0:.1f}s\n")

for name, text in LINES:
    inputs = {
        "text": text,
        "text_lang": "zh",
        "ref_audio_path": str(REF.resolve()),
        "prompt_text": REF_TEXT,
        "prompt_lang": "zh",
        "top_k": 15,
        "top_p": 1.0,
        "temperature": 1.0,
        "text_split_method": "cut5",
        "batch_size": 1,
        "speed_factor": 1.0,
        "seed": 42,
        "parallel_infer": True,
        "repetition_penalty": 1.35,
    }
    t0 = time.time()
    chunks, sr_out = [], None
    try:
        for sr, chunk in tts.run(inputs):
            sr_out = sr
            chunks.append(chunk)
    except Exception as exc:
        print(f"  {name}: 失败 {str(exc)[:100]}")
        continue
    if not chunks:
        print(f"  {name}: 无输出")
        continue
    audio = np.concatenate(chunks) if len(chunks) > 1 else chunks[0]
    out = OUT / f"{name}.wav"
    sf.write(str(out), audio, sr_out or 32000)
    dur = len(audio) / (sr_out or 32000)
    elapsed = time.time() - t0
    print(f"  {name:8} {dur:.1f}s 音频 | 耗时 {elapsed:.1f}s（{elapsed / max(dur, 0.1):.1f}x 实时）| {text}")

print(f"\n输出: {OUT}")
