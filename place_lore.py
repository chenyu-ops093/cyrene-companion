"""哀丽秘榭的"可以讲的小事"清单（全部来自她的卡片总览，不是编的）。

为什么要写死成清单
    追问"再讲一点"时，模型最容易现编（湖、风铃、木箱……都出现过）。
    与其指望它作选择，不如把"能讲的几件事"摆出来，让它挑一件复述。

为什么要记"讲过了"（2026-11-20 改）
    原来只拿"最近 14 条历史里有没有出现关键词"来判断讲没讲过。问题是历史窗口会滚：
    麦穗说完 7 轮就滚出去了，于是又变回"没讲过"，而它永远排在 ITEMS[0]——
    结果每 7 轮就回到麦穗，措辞也几乎逐字一样（"人家挑花束的时候，会顺手折几根…"）。

    现在多记一份落盘的账（place_lore_state.json）：按"讲得最少 + 最久没讲"轮换，
    历史窗口只当第二道保险（刚说过的那件这一轮先跳过）。

对外
    pick(said="", recent="")   挑这一轮该讲的那件（没有合适的就返回空）
    mark(text)                 记一笔：这件刚被她讲过了
    forget()                   清账（调试 / 想重来一遍时用）
    python place_lore.py       看清单和当前账
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import json_store

BASE = Path(__file__).resolve().parent
STATE_FILE = BASE / "place_lore_state.json"

# 每件带一组关键词：用来判断"这件是不是刚说过"（也避免挑到同一件的不同说法）。
# 顺序有讲究：没讲过的默认从第一件开始（麦田/麦穗是卡片里最先写到的那件）。
ITEMS = [
    {
        "id": "wheat",
        "keys": ("麦穗", "麦田"),
        "text": "村子外面是麦田，她挑花束时会选哀丽秘榭的麦穗",
    },
    {
        "id": "yard",
        "keys": ("庭院", "祝祭庭院", "粉色夜空"),
        "text": "有一间庭院：她小时候在那里睡醒，被头发遮住眼睛，以为看见了粉色夜空和飞舞的妖精"
                "——后来知道那是月光和星星，她觉得这个误会很浪漫",
    },
    {
        "id": "whistle",
        "keys": ("笛哨", "笛子", "孔"),
        "text": "泥里埋过一支笛哨，还留着一个后来没能兑现的约定",
    },
    {
        "id": "fairies",
        "keys": ("小妖精", "妖精", "哆", "徕", "咪", "发", "嗦", "啦", "嘻"),
        "text": "迷路迷境里住着七个小妖精——哆、徕、咪、发、嗦、啦、嘻，它们的歌谣怎么唱都唱不完",
    },
    {
        "id": "name",
        "keys": ("哀怜", "哀丽秘榭的女儿", "名字"),
        "text": "名字取自众神的哀伤，所以她是「哀丽秘榭的女儿」，名号是「哀怜」",
    },
    {
        "id": "girl",
        "keys": ("不会长大", "诗人"),
        "text": "她自称「不会长大的少女」，不太愿意被叫作诗人",
    },
    {
        "id": "swing",
        "keys": ("秋千", "树洞", "白厄"),
        "text": "村边有一架小秋千，一荡就是整个下午；她和白厄曾掉进乱草深处的树洞",
    },
]


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _state() -> dict:
    try:
        data = json_store.load(STATE_FILE, {})
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _needle(text: str) -> str:
    return re.sub(r"[\W_]+", "", str(text or ""))[:16]


def pick(said: str = "", recent: str = "") -> str:
    """挑一件她还没讲过的。

    said    —— 这次会话的历史（第二道保险：窗口里出现过的先跳过）
    recent  —— 她最近几条自己说的话（刚讲完的那件这一轮别再讲）

    轮换规则：讲得最少的优先；次数一样，最久没讲的优先。
    """
    seen = f"{said or ''} {recent or ''}"
    ledger = _state()

    cands = []
    for order, item in enumerate(ITEMS):
        if any(k in seen for k in item["keys"]):
            continue
        rec = ledger.get(item["id"]) or {}
        cands.append((
            int(rec.get("count") or 0),
            str(rec.get("last_told") or ""),
            order,
            item,
        ))

    if not cands:
        return ""
    cands.sort(key=lambda x: (x[0], x[1], x[2]))
    return cands[0][3]["text"]


def mark(text: str) -> None:
    """记一笔：这件刚被她讲过了（按 id 记账，改措辞不影响账）。"""
    item_id = next((it["id"] for it in ITEMS if it["text"] == text), "")
    if not item_id:
        return
    try:
        def _apply(d: dict) -> dict:
            data = dict(d or {})
            rec = dict(data.get(item_id) or {})
            rec["count"] = int(rec.get("count") or 0) + 1
            rec["last_told"] = _now_str()
            data[item_id] = rec
            return data

        json_store.update(STATE_FILE, _apply, {})
    except Exception:
        pass


def forget() -> None:
    """清账：下次又从第一件开始。"""
    try:
        json_store.save(STATE_FILE, {})
    except Exception:
        pass


def ledger() -> dict:
    """当前账（调试用）：每件讲了几次、最后什么时候讲的。"""
    return _state()


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    if "--forget" in sys.argv:
        forget()
        print("账已清空")
    print("清单：")
    book = _state()
    for it in ITEMS:
        rec = book.get(it["id"]) or {}
        print(f"  [{it['id']:<8}] 讲过 {int(rec.get('count') or 0)} 次，最后 {rec.get('last_told') or '—'}")
        print(f"             {it['text'][:60]}")
    print("\n下一个该讲：", pick("") or "（都刚讲过）")
    print("如果刚说过秋千：", pick("那里有秋千和红叶") or "（都刚讲过）")
