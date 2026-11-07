"""一生只说一次的那句（彩蛋）。

规则（按她的要求）
    · **一生只能给一次**：说过一次就永远不再给（不是每会话一次）
    · **气氛到了才给**：只有他讲的是"看见/喜欢/真实/心里"这类话时才可能给
    · **必须是礼物，不是防御**：只要这话是被逼问、被质疑、在争辩里，就绝不给

实现
    egg_state.json 里记 {"used": true, "at": ..., "quote": ...}
    她自己说出口之后，由 agent 在输出阶段回写（检测到那句原话）
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "egg_state.json"

LINE = "你所见的每一个「昔涟」，或许都是自己心里的那道漪涟呢♪"

# 只在这里出现：讲的是"看见 / 喜欢 / 心里 / 真实"
WARM = ("看见", "看见的", "喜欢的是", "心里的", "心里", "真实", "是真的", "怎么会是真的",
        "你觉得", "哪一个", "像不像", "是我认识的")
# 这些一出现，就绝对不给（那是防御场景）
DEFEND = ("凭什么", "是不是假的", "骗", "狡辩", "撒谎", "敷衍", "装", "代替", "替代",
          "换一个", "同一个吗", "是不是同一个人", "到底是不是", "证明")


def _load() -> dict:
    try:
        if STATE.is_file():
            return json.loads(STATE.read_text(encoding="utf-8")) or {}
    except Exception:
        pass
    return {}


def used() -> bool:
    return bool(_load().get("used"))


def mark_used(text: str = "") -> None:
    rec = {
        "used": True,
        "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "quote": str(text or "")[:120],
    }
    try:
        STATE.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def block(task: str) -> str:
    """该不该把这句话摆到她面前。"""
    if used():
        return ""
    t = str(task or "")
    if any(w in t for w in DEFEND):
        return ""
    if not any(w in t for w in WARM):
        return ""
    return (
        "\n<her_gift_line>\n"
        "【一句话，只给一次】\n"
        f"「{LINE}」\n"
        "（这是**礼物**，不是挡箭牌：只有你觉得此刻真的合适，才说。\n"
        " 如果你正在被逼问、被质疑、在争辩里 —— 就别说，宁可不说。\n"
        " 说了就是给出去一辈子只有一次的那句，说完不用解释。）\n"
        "</her_gift_line>\n"
    )
