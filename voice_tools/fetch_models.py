"""从 hf-mirror 下载 GPT-SoVITS 预训练模型。"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))   # 让本脚本能 import config（纯 stdlib，安全）
from config import voice_home  # noqa: E402

os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "0"

from huggingface_hub import snapshot_download  # noqa: E402

_VOICE_HOME = voice_home()
if _VOICE_HOME is None:
    print("没找到语音环境。设置 XILIAN_VOICE_HOME 指向 GPT-SoVITS 目录，"
          "或把环境放在仓库内 voice_env/。")
    sys.exit(2)
TARGET = _VOICE_HOME / "pretrained_models"
TARGET.mkdir(parents=True, exist_ok=True)

print("=" * 60)
print("下载 GPT-SoVITS 预训练模型（hf-mirror）")
print("目标:", TARGET)
print("=" * 60)

started = time.time()
try:
    path = snapshot_download(
        repo_id="lj1995/GPT-SoVITS",
        local_dir=str(TARGET),
        local_dir_use_symlinks=False,
        max_workers=4,
        ignore_patterns=["*.zip", "*.png", "*.jpg", "*.jpeg", "*.md"],
    )
    print("完成:", path)
except Exception as exc:
    print("下载失败:", type(exc).__name__, str(exc)[:300])

elapsed = time.time() - started
files = [p for p in TARGET.rglob("*") if p.is_file()]
total = sum(p.stat().st_size for p in files)
print()
print(f"耗时 {elapsed / 60:.1f} 分钟 | {len(files)} 个文件 | {total / 1024 ** 3:.2f} GB")
for path in sorted(files, key=lambda p: -p.stat().st_size)[:15]:
    print(f"  {path.relative_to(TARGET)}  {path.stat().st_size / 1024 ** 2:.1f} MB")
