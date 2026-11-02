"""参考音频海选：同一句目标文本，换多段参考音频各生成一次，方便挑最像的。

模型只加载一次（CPU 上加载约 4 秒），之后每段约 10~15 秒。
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import soundfile as sf

# 复用 zero_shot.py 的环境准备（路径、垫片、torchaudio 补丁）
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from zero_shot import CALLER_CWD, _patch_torchaudio_load, _abs  # noqa: E402

from GPT_SoVITS.TTS_infer_pack.TTS import TTS, TTS_Config  # noqa: E402

TARGET_TEXT = "好久不见，伙伴。今天也辛苦了。"

# 候选参考：(名字, 起, 止, 参考原话)
CANDIDATES = [
    ("C_续写浪漫", 176.10, 179.10, "终于能为他们续写浪漫的结局了呀"),
    ("S1_睡不着数星星", 104.27, 108.11, "睡不着的时候，我会数天上的星星"),
    ("S2_和你旅行", 159.78, 163.78, "和你旅行的时候，又感动地重温了一遍呢"),
    ("S3_被目光吸引", 182.10, 185.10, "人家就被你的目光吸引了"),
    ("S4_爱的底色", 85.14, 88.38, "是属于爱的底色"),
    ("S5_漂亮的眼睛", 187.10, 194.71, "让我再看一次，好漂亮的眼睛"),
]

clips_dir = CALLER_CWD / "voice_ref" / "ref_sweep"
clips_dir.mkdir(parents=True, exist_ok=True)
out_dir = CALLER_CWD / "voice_ref" / "preview_sweep"
out_dir.mkdir(parents=True, exist_ok=True)

# 切候选参考
src = CALLER_CWD / "voice_ref" / "interactive_8m.wav"
audio_all, sr_all = sf.read(str(src), always_2d=True)
mono = audio_all.mean(axis=1).astype(np.float32)

refs = []
for name, start, end, text in CANDIDATES:
    pad = 0.10
    a, b = max(0, start - pad), min(len(mono) / sr_all, end + pad)
    chunk = mono[int(a * sr_all):int(b * sr_all)].copy()
    peak = float(np.max(np.abs(chunk))) or 1.0
    chunk = (chunk / peak * 0.72).astype(np.float32)
    path = clips_dir / f"{name}.wav"
    sf.write(str(path), chunk, sr_all, subtype="PCM_16")
    refs.append({"name": name, "path": path, "text": text, "dur": round(len(chunk) / sr_all, 2)})
    print(f"  参考 {name}: {len(chunk) / sr_all:.2f}s  {text}")

print()
_patch_torchaudio_load()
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
tts = TTS(TTS_Config({"custom": model_cfg}))
print(f"模型加载 {time.time() - t0:.1f}s\n")

results = []
for ref in refs:
    inputs = {
        "text": TARGET_TEXT,
        "text_lang": "zh",
        "ref_audio_path": str(ref["path"].resolve()),
        "prompt_text": ref["text"],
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
    chunks = []
    sr_out = None
    try:
        for sr, chunk in tts.run(inputs):
            sr_out = sr
            chunks.append(chunk)
    except Exception as exc:
        print(f"  {ref['name']}: 失败 {str(exc)[:80]}")
        continue
    if not chunks:
        print(f"  {ref['name']}: 无输出")
        continue
    audio = np.concatenate(chunks) if len(chunks) > 1 else chunks[0]
    out = out_dir / f"{ref['name']}.wav"
    sf.write(str(out), audio, sr_out or 32000)
    elapsed = time.time() - t0
    results.append({"name": ref["name"], "file": str(out), "dur": round(len(audio) / (sr_out or 32000), 2)})
    print(f"  {ref['name']:16} 生成 {len(audio) / (sr_out or 32000):.1f}s | 耗时 {elapsed:.1f}s")

(out_dir / "_results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n输出目录: {out_dir}")
