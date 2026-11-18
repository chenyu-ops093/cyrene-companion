"""每 N 轮扫一遍：把这几轮里"关于伙伴的稳定事实"补记下来。

为什么需要
    她自己在决策里标 facts 的触发率约一半；漏掉的（尤其"我其实更喜欢蓝色"这种改口）
    就永远进不了库。过几轮回头看一眼，用一次短调用把漏掉的补上。

和 want_sweep 的关系
    同一个思路，不同内容：want 记"她自己的念头"，这里记"他的事实"。
    两条都走 facts_apply，冲突规则只有一处。

关掉：XILIAN_FACT_SWEEP=0
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parent
EVERY = 3   # 每 3 轮扫一次（冲突早一点被发现）
WINDOW = 6

PROMPT = """下面是伙伴（他）最近说过的话。请只挑出**关于他自己的稳定事实**：
喜好（颜色/食物/音乐…）、忌口、生日、称呼、习惯、正在长期做的事、重要的人。

不要记：临时情绪、猜测、关于 AI 的评论、他自己说要你做的事。
已有的别重复。没有就返回空对象。

已有：{have}

只输出 JSON：{{"facts": {{"键": "值"}}}}
键不超过 8 字，值不超过 20 字，最多 3 条。

他的话：
{dialog}
"""


def _enabled() -> bool:
    return (os.getenv("XILIAN_FACT_SWEEP", "1") or "1").strip() not in ("0", "false", "off")


def _bump(owner: str) -> int:
    from session_store import store

    key = f"fact_sweep:{owner}"
    try:
        n = int(store.get_meta(key) or 0) + 1
    except Exception:
        n = 1
    try:
        store.set_meta(key, str(n))
    except Exception:
        pass
    return n


def sweep(owner: str, messages: list[dict]) -> dict:
    """从最近的对话里补记他的事实。"""
    import facts_apply

    his = [m for m in messages if m.get("role") == "user" and str(m.get("content") or "").strip()]
    if not his:
        return {}
    dialog = "\n".join(str(m.get("content") or "")[:150] for m in his[-WINDOW:])

    try:
        from session_store import store

        facts = store.list_facts(owner or "local") or []
        have = "；".join(
            f"{str(f.get('key') or '').split('::')[-1]}={f.get('value')}" for f in facts
        ) or "（无）"
    except Exception:
        have = "（无）"

    from simple_agent.agent import plain_completion

    try:
        raw = plain_completion(
            PROMPT.format(have=have[:400], dialog=dialog), temperature=0.2, max_tokens=200
        ).strip()
    except Exception:
        return {}
    i, j = raw.find("{"), raw.rfind("}")
    if i < 0 or j <= i:
        return {}
    try:
        data = json.loads(raw[i : j + 1])
    except Exception:
        return {}
    got = data.get("facts") if isinstance(data, dict) else None
    if not isinstance(got, dict) or not got:
        return {}
    res = facts_apply.apply(owner or "local", got)
    # 两条说法撞在一起时，顺手judge一下（sweep 本来就在后台线程里，不挡回复）
    try:
        import fact_judge

        if (res or {}).get("conflicts"):
            fact_judge.maybe_run(owner or "local")
    except Exception:
        pass
    return res


def maybe_sweep(owner: str, messages: list[dict]) -> None:
    if not _enabled():
        return
    try:
        n = _bump(owner or "local")
    except Exception:
        return
    if n % EVERY != 0:
        return
    try:
        threading.Thread(target=sweep, args=(owner or "local", list(messages)), daemon=True).start()
    except Exception:
        pass
