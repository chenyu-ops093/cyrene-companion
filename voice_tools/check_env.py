"""检查语音环境是否就绪（模块 + 关键模型文件）。"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))   # 让本脚本能 import config（纯 stdlib，安全）
from config import voice_home  # noqa: E402

MODS = [
    "torch", "numpy", "scipy", "librosa", "numba", "gradio", "funasr", "transformers",
    "onnxruntime", "ctranslate2", "av", "modelscope", "fastapi", "pytorch_lightning",
    "huggingface_hub", "opencc", "jieba", "pypinyin", "cn2an", "g2p_en",
    "sentencepiece", "soundfile", "ffmpeg", "peft", "x_transformers",
]

print("=" * 60)
print("语音环境检查")
print("=" * 60)
missing = []
for name in MODS:
    try:
        module = __import__(name)
        version = getattr(module, "__version__", "?")
        print(f"  OK   {name:20} {version}")
    except Exception as exc:
        missing.append(name)
        print(f"  FAIL {name:20} {str(exc)[:50]}")

print()
print("缺失:", ", ".join(missing) if missing else "无 ✅")

try:
    import torch

    print()
    print("  torch:", torch.__version__, "| CUDA 可用:", torch.cuda.is_available())
    if torch.cuda.is_available():
        print("  GPU:", torch.cuda.get_device_name(0))
except Exception as exc:
    print("  torch 检查失败:", exc)

ROOT = voice_home()
if ROOT is None:
    print()
    print("没找到语音环境。设置 XILIAN_VOICE_HOME 指向 GPT-SoVITS 目录，"
          "或把环境放在仓库内 voice_env/。")
    sys.exit(2)
pretrained = ROOT / "pretrained_models"
print()
print("=" * 60)
print("预训练模型")
print("=" * 60)
if pretrained.is_dir():
    files = [p for p in pretrained.rglob("*") if p.is_file()]
    total = sum(p.stat().st_size for p in files)
    print(f"  目录: {pretrained}  ({len(files)} 个文件, {total / 1024 ** 3:.2f} GB)")
    for path in sorted(files, key=lambda p: -p.stat().st_size)[:12]:
        print(f"    {path.relative_to(pretrained)}  {path.stat().st_size / 1024 ** 2:.1f} MB")
    needed = ["s1", "s2", "chinese-hubert-base", "chinese-roberta-wwm-ext-large"]
    for key in needed:
        hit = any(key in str(p) for p in files)
        print(f"  {'OK  ' if hit else 'MISS'} 含 {key}")
else:
    print("  还没有 pretrained_models 目录")
