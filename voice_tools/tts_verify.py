"""客观检查：把合成出来的语音用 whisper 转写，和原文比对，看有没有丢字。

用法（在 D:\\XilianVoice\\venv 里跑）：
    python voice_tools/tts_verify.py "原文"  a.wav b.wav ...
"""

from __future__ import annotations

import difflib
import sys
from pathlib import Path


def normalize(s: str) -> str:
    return "".join(ch for ch in s if ch.isalnum() or "\u4e00" <= ch <= "\u9fff")


def main() -> int:
    if len(sys.argv) < 3:
        print("用法: python tts_verify.py <原文> <音频...>")
        return 1
    expected = normalize(sys.argv[1])
    paths = sys.argv[2:]

    from faster_whisper import WhisperModel

    model = WhisperModel("base", device="cuda", compute_type="int8")
    print(f"   原文（{len(expected)} 字）：{expected}")
    print()

    for p in paths:
        if not Path(p).is_file():
            print(f"   {Path(p).name}: 文件不存在")
            continue
        segments, info = model.transcribe(p, language="zh", beam_size=1)
        text = "".join(seg.text for seg in segments)
        got = normalize(text)
        ratio = difflib.SequenceMatcher(None, expected, got).ratio()
        missing = []
        sm = difflib.SequenceMatcher(None, expected, got)
        for tag, i1, i2, _, _ in sm.get_opcodes():
            if tag in ("delete", "replace"):
                missing.append(expected[i1:i2])
        status = "✅ 完整" if ratio >= 0.9 else ("⚠️ 有缺字" if ratio >= 0.7 else "❌ 缺很多")
        print(f"   {Path(p).name}")
        print(f"      转写: {got}")
        print(f"      相似度: {ratio:.2%}  {status}")
        if missing:
            print(f"      缺失片段: {missing}")
        print()


if __name__ == "__main__":
    raise SystemExit(main())
