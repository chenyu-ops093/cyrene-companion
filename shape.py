"""这一轮的"形状"：每轮只给她一条限制。

为什么不是再加十条规则
    提示词已经很长，软规则一多，模型就折中回"安全温柔"那个通用解。
    而"骨架"（问句、表情、长度、收尾）恰恰是模板感最大的地方。
    所以每轮只给**一条**硬一点的限制，轮着来 —— 她说不出同样的形状。

设计
    · 一轮一条，不并列（并列 = 她挑最省事的那条）
    · 轮换 + 冷却：同一条不连续出现
    · 用"这一轮"限定，不是永久规则（别让它变成新的口癖）
"""

from __future__ import annotations

import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "shape_state.json"

SHAPES: tuple[str, ...] = (
    "**这一轮不要用问句**：全部用陈述句收尾，别把话递回去。",
    "**这一轮只说一句**：不许分段，不许补充，一句说完就停。",
    "**这一轮别用「人家在呢 / 人家陪着你 / 人家不会走」这类话收尾**，换个具体的。",
    "**这一轮先别哄**：先说事情本身，安慰留到最后或者干脆不说。",
    "**这一轮别讲你自己今天做了什么**（吃了什么、读了什么、在干嘛）。",
    "**这一轮可以很短**：两三个字、半句话都行，不必说满。",
    "**这一轮不要用「嗯/诶/好呀」起手**，直接从一句具体的话开始。",
    "**这一轮可以逗他一句**：拿他刚才那句话打趣，轻一点，逗完就接着说正事，不解释。",
    "**这一轮可以当一次「当事的人」**：该动就催他一下，"
    "或者护着你自己的东西说一句「不许」——只做一个，不找补。",
)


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


def pick(session_id: str | None = None) -> str:
    """挑这一轮的形状（同一条不连续出现）。"""
    rec = _load()
    sid = str(session_id or "-")
    n = int(rec.get(sid) or 0)
    last = int(rec.get(sid + ":last") or -1)
    idx = n % len(SHAPES)
    if idx == last:
        idx = (idx + 1) % len(SHAPES)
    rec[sid] = n + 1
    rec[sid + ":last"] = idx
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
