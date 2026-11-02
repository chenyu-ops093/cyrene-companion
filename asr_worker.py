"""ASR 工人：把 wav 转成文字（用 GPT-SoVITS 的 venv 跑，那里有 funasr）。

用法
    python asr_worker.py <音频文件> <输出txt>

输出格式（一行一段，带时间戳）
    [00:00] 第一句。
    [00:07] 第二句。

为什么要时间戳：下游要做"分段摘要 + 按需回读"，没有时间轴就只能整段硬塞。
funasr 的 sentence_info 在这一步拿最省事；万一版本太老不支持，就退回整段文本，
由调用方按标点断行（video_text._split_by_punct）。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path


def _stamp(ms: float) -> str:
    sec = max(0, int(ms // 1000))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def _fallback_lines(text: str) -> list[str]:
    """没有时间戳时：按句末标点断行，至少让下游有"段"的结构。"""
    text = re.sub(r"\s+", "", text or "")
    parts = re.split(r"(?<=[。！？!?])", text)
    out: list[str] = []
    buf = ""
    for piece in parts:
        if not piece:
            continue
        buf += piece
        if len(buf) >= 40:
            out.append(buf)
            buf = ""
    if buf:
        out.append(buf)
    return out


def main() -> int:
    if len(sys.argv) < 3:
        print("用法: asr_worker.py <音频> <输出txt>")
        return 2
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    if not src.is_file():
        print("找不到音频:", src)
        return 1

    from funasr import AutoModel

    model = AutoModel(
        model="paraformer-zh",
        vad_model="fsmn-vad",
        punc_model="ct-punc",
        disable_update=True,
    )

    # 先要句级时间戳；老版本不认识这个参数就退回普通调用
    try:
        res = model.generate(input=str(src), batch_size_s=120, sentence_timestamp=True)
    except Exception as exc:
        print(f"[asr] sentence_timestamp 不可用（{exc}），退回整段文本", flush=True)
        res = model.generate(input=str(src), batch_size_s=120)

    item = res[0] if res else {}
    sentences = item.get("sentence_info") or []

    lines: list[str] = []
    if sentences:
        for sent in sentences:
            text = str(sent.get("text") or "").strip()
            if not text:
                continue
            start = sent.get("start")
            if start is None:
                start = sent.get("timestamp") or 0
            lines.append(f"[{_stamp(float(start))}] {text}")
    else:
        lines = _fallback_lines(str(item.get("text") or ""))

    body = "\n".join(lines).strip()
    out.write_text(body, encoding="utf-8")
    print(f"[asr] {len(body)} 字 / {len(lines)} 段 → {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
