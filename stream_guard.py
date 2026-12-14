"""边流边过滤：别为了删一句话就把整段攒起来（那样就没有流式了）。

用法
    answer_stream = stream_guard.apply(answer_stream, fn)
    fn(句子) -> 句子或 "" （返回空串就丢掉这句）
"""

from __future__ import annotations

import re
from typing import Callable, Iterable, Iterator

_SENT = re.compile(r"(?<=[。！？…♪；\n])")


def apply(gen: Iterable[str], fn: Callable[[str], str]) -> Iterator[str]:
    """按句切，逐句过 fn，边收边吐。"""
    buf = ""
    for chunk in gen:
        buf += str(chunk)
        parts = _SENT.split(buf)
        if len(parts) <= 1:
            continue
        # 最后一段可能没结束，留着
        head, buf = parts[:-1], parts[-1]
        for seg in head:
            if not seg:
                continue
            out = fn(seg)
            if out:
                yield out
    if buf:
        out = fn(buf)
        if out:
            yield out


def on_finish(gen: Iterable[str], callback: Callable[[str], None]) -> Iterator[str]:
    """照常吐块，结束时不阻塞地把全文交给 callback（不改变流式）。

    2026-12-14：中途被关闭（GeneratorExit）也回调一次 —— 之前流没读完就回调不到，
    那条"读完提问"的确认会丢。
    """
    buf: list[str] = []
    try:
        for chunk in gen:
            buf.append(str(chunk))
            yield chunk
    finally:
        try:
            callback("".join(buf))
        except Exception:
            pass
