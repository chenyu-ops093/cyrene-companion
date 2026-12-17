"""每轮挑一条可选的表达建议，不限制内容、句数和语气。

为什么是伪随机而不是轮换
    轮换（1→2→3…9）太可预测：她每九轮准时"逗"一次，读起来像定时任务。
    但真随机也有毛病：可能连着三轮"可以说很短"，或十几轮都不逗一次。
    所以用**带权重的伪随机 + 最近几条不重复**：
        · 种子 = 会话号 + 第几轮 → 同一轮重算结果一样（可复现、可测）
        · 最近 3 条不再选（免得连着同一种）
        · 推（逗/催/护）权重低一点，其余建议均等
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "shape_state.json"

SHAPES: tuple[str, ...] = (
    "可以用陈述句收尾，给他留一点空间。",
    "如果意思简单，可以一句说完。",
    "可以用一个具体的细节收尾。",
    "可以先谈事情本身，再看他需不需要安慰。",
    "可以把注意力多留在他的经历上。",
    "轻松的话题，简短应一声也好。",
    "可以直接从他刚说的某个细节开始。",
    "气氛合适的话，可以轻轻逗他一下。",
    "可以说出自己的偏好，或提醒他做一件在意的事。",
)

# 与 SHAPES 一一对应；"推"那两条（逗、护/催）稀一点，其余均等
WEIGHTS: tuple[float, ...] = (1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.6, 0.6)

RECENT_KEEP = 3   # 最近几条不再选


def _load() -> dict:
    try:
        if STATE.is_file():
            return json.loads(STATE.read_text(encoding="utf-8")) or {}
    except Exception:
        pass
    return {}


def _save(d: dict) -> None:
    try:
        STATE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _rng(sid: str, turn: int) -> random.Random:
    """同一会话同一轮，永远算出同一个结果（可复现）。"""
    seed = hashlib.sha256(f"{sid}|{turn}".encode("utf-8")).hexdigest()
    return random.Random(int(seed[:16], 16))


def _choose(rng: random.Random, banned: set[int]) -> int:
    pool = [i for i in range(len(SHAPES)) if i not in banned]
    if not pool:                                  # 全被禁了（不该发生）→ 放开
        pool = list(range(len(SHAPES)))
    weights = [WEIGHTS[i] for i in pool]
    return rng.choices(pool, weights=weights, k=1)[0]


def pick(session_id: str | None = None) -> str:
    """挑这一轮的形状（伪随机、最近几条不重复）。"""
    rec = _load()
    sid = str(session_id or "-")
    turn = int(rec.get(sid) or 0)
    recent = list(rec.get(sid + ":recent") or [])
    rng = _rng(sid, turn)
    idx = _choose(rng, {int(x) for x in recent[-RECENT_KEEP:]})
    recent.append(idx)
    rec[sid] = turn + 1
    rec[sid + ":recent"] = recent[-8:]
    _save(rec)
    return SHAPES[idx]


def block(session_id: str | None = None) -> str:
    shape = pick(session_id)
    if not shape:
        return ""
    return (
        "\n\n【这一轮的形状】\n"
        f"{shape}\n"
        "（仅供参考，不合适就略过，不提提示本身。）"
    )
