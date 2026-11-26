"""这一轮的"形状"：每轮只给她一条限制。

为什么不是再加十条规则
    提示词已经很长，软规则一多，模型就折中回"安全温柔"那个通用解。
    而"骨架"（问句、表情、长度、收尾）恰恰是模板感最大的地方。
    所以每轮只给**一条**硬一点的限制。

为什么是伪随机而不是轮换
    轮换（1→2→3…9）太可预测：她每九轮准时"逗"一次，读起来像定时任务。
    但真随机也有毛病：可能连着三轮"可以说很短"，或十几轮都不逗一次。
    所以用**带权重的伪随机 + 最近几条不重复**：
        · 种子 = 会话号 + 第几轮 → 同一轮重算结果一样（可复现、可测）
        · 最近 3 条不再选（免得连着同一种）
        · 推（逗/催/护）权重低一点，其余限制类均等
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "shape_state.json"

SHAPES: tuple[str, ...] = (
    "**这一轮不要用问句**：全部用陈述句收尾，别把话递回去。",
    "**这一轮只说一句**：不许分段，不许补充，一句说完就停——但一句也要是完整的一句话。",
    "**这一轮别用「人家在呢 / 人家陪着你 / 人家不会走」这类话收尾**，换个具体的。",
    "**这一轮先别哄**：先说事情本身，安慰留到最后或者干脆不说。",
    "**这一轮别讲你自己今天做了什么**（吃了什么、读了什么、在干嘛）。",
    "**这一轮可以短**：一句就够，不必说满；但别只剩两三个字——短不等于敷衍。",
    "**这一轮不要用「嗯/诶/好呀」起手**，直接从一句具体的话开始。",
    "**这一轮可以逗他一句**：拿他刚才那句话打趣，轻一点，逗完就接着说正事，不解释。",
    "**这一轮可以当一次「当事的人」**：该动就催他一下，"
    "或者护着你自己的东西说一句「不许」——只做一个，不找补。",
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
        "（只做这一条；做完不要解释，也别提这条要求本身。）"
    )
