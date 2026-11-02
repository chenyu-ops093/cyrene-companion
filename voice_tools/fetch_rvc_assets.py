"""下载 RVC 需要的最小资源集（hubert + rmvpe + pretrained_v2 底模）。"""

from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_ENABLE_HF_TRANSFER", "0")

from huggingface_hub import hf_hub_download  # noqa: E402

RVC = Path(r"D:\XilianSVC\RVC")
FILES = [
    "hubert_base.pt",
    "rmvpe.pt",
    "pretrained_v2/f0G40k.pth",
    "pretrained_v2/f0D40k.pth",
    "pretrained_v2/f0G48k.pth",
    "pretrained_v2/f0D48k.pth",
]

print("=" * 60)
print("下载 RVC 资源（hf-mirror）")
print("=" * 60)

total = 0
for name in FILES:
    target = RVC / name
    if target.is_file() and target.stat().st_size > 1024:
        print(f"  已存在 {name}  {target.stat().st_size / 1024 ** 2:.0f} MB")
        total += target.stat().st_size
        continue
    t0 = time.time()
    try:
        path = hf_hub_download(
            repo_id="lj1995/VoiceConversionWebUI",
            filename=name,
            local_dir=str(RVC),
        )
        size = Path(path).stat().st_size
        total += size
        print(f"  OK  {name}  {size / 1024 ** 2:.0f} MB  {time.time() - t0:.0f}s")
    except Exception as exc:
        print(f"  FAIL {name}: {type(exc).__name__} {str(exc)[:120]}")

print(f"\n总大小 {total / 1024 ** 2:.0f} MB")
