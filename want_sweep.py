"""每 N 轮扫一遍：这几轮里有没有"她自己想记下来的事"。

为什么需要
    她自己在决策里标 `want` 的触发率偏低（实测 6 轮里约 1 次）。
    与其指望她每次都标，不如过几轮回头看一眼：把这几轮的话过一遍，
    挑 0~2 件真的算"她的念头"的，记进 her_wants。

怎么跑
    不阻塞回复：react 结束后开一个守护线程，扫完就写文件。
    计数在 meta（`want_sweep:<owner>`），每 8 轮一次；可用 XILIAN_WANT_SWEEP=0 关掉。
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parent
EVERY = 8          # 每几轮扫一次
WINDOW = 8         # 看最近几条消息

PROMPT = """下面是你（昔涟）和伙伴最近的几轮对话。
请找出其中**你自己心里冒出来的念头**——想做的事、没想明白的、觉得奇怪的。
只挑真的算的，没有就返回空数组。

要求：
- 最多 2 条；每条一句话（20 字内）
- 必须是你自己的念头，不是伙伴让你做的、也不是你答应他的
- 已经在下面"已有"里的不要重复

已有：{have}

只输出 JSON：{{"items":[{{"text":"...","kind":"自己的|没想明白|奇怪的现象","why":"..."}}]}}

对话：
{dialog}
"""


def _enabled() -> bool:
    return (os.getenv("XILIAN_WANT_SWEEP", "1") or "1").strip() not in ("0", "false", "off")


def _bump(owner: str) -> int:
    from session_store import store

    key = f"want_sweep:{owner}"
    try:
        n = int(store.get_meta(key) or 0) + 1
    except Exception:
        n = 1
    try:
        store.set_meta(key, str(n))
    except Exception:
        pass
    return n


def sweep(owner: str, messages: list[dict]) -> list[dict]:
    """真正干活的部分（可单独调用测试）。"""
    import her_wants

    if not messages:
        return []
    dialog = "\n".join(
        f"{'他' if m.get('role') == 'user' else '你'}：{str(m.get('content') or '')[:120]}"
        for m in messages[-WINDOW:]
    )
    have = "；".join(w.get("text", "") for w in her_wants.open_items()) or "（无）"

    from simple_agent.agent import plain_completion

    try:
        raw = plain_completion(
            PROMPT.format(have=have, dialog=dialog), temperature=0.3, max_tokens=220
        ).strip()
    except Exception:
        return []
    # 取第一个 JSON 对象
    i, j = raw.find("{"), raw.rfind("}")
    if i < 0 or j <= i:
        return []
    try:
        data = json.loads(raw[i : j + 1])
    except Exception:
        return []
    out = []
    for item in (data.get("items") or [])[:2]:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        rec = her_wants.add(text[:60], str(item.get("why") or "")[:80], str(item.get("kind") or "自己的"))
        if rec:
            out.append(rec)
    return out


def maybe_sweep(owner: str, messages: list[dict]) -> None:
    """每 N 轮触发一次（开线程，不阻塞回复）。"""
    if not _enabled():
        return
    try:
        n = _bump(owner or "local")
    except Exception:
        return
    if n % EVERY != 0:
        return
    try:
        threading.Thread(
            target=sweep, args=(owner or "local", list(messages)), daemon=True
        ).start()
    except Exception:
        pass
