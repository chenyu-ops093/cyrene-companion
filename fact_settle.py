"""他说"好多了"的时候，把那条旧事实改掉。

为什么
    11-09 记下了「睡眠状况：最近常做焦虑的梦」。
    11-13 他说"最近好些啦""真的安稳了"，但那条事实没人更新。
    于是每一轮她都在提示词里读到"常做焦虑的梦"，跟他刚说的"安稳了"对不上，
    就又去核对一遍——问了三遍就是这么来的。

    她不是记性差，是**账没结**。

做法
    他这句话里有"好转"的意思（好些了/好多了/安稳了/没再做过…），
    就把同一主题的旧事实改成"已好转"，并带上日期。
    不删旧记录，只把"现在的情况"改对。
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

BETTER_WORDS = (
    "好些了", "好多了", "好点了", "好起来了", "好些啦", "安稳了", "稳定了",
    "没事了", "不做了", "没再做过", "没做梦", "睡得挺好", "睡得挺好", "改善",
)

# 只改"当时的状态"，不改"发生过的事"（梦境内容/音乐经历这种是回忆，不是状态）
STATE_KEYS = ("睡眠", "失眠", "早醒", "入睡", "焦虑", "压力", "心情", "情绪", "低落", "近期状况", "状态")

TOPICS = {
    "睡眠": ("睡", "失眠", "早醒", "入睡"),
    "梦": ("梦",),
    "焦虑": ("焦虑", "压力", "担心"),
    "心情": ("心情", "情绪", "低落"),
}


def _better(text: str) -> bool:
    return any(w in str(text or "") for w in BETTER_WORDS)


def settle(owner: str, user_text: str) -> list[str]:
    """返回被更新的事实名（没更新就返回空）。"""
    if not _better(user_text):
        return []
    text = str(user_text or "")
    hit_topics = [
        name for name, words in TOPICS.items() if any(w in text for w in words)
    ]
    if not hit_topics:
        # 他没提主题时说"好多了"，也可能是在答上一轮的睡眠问题 —— 交给上层判断
        hit_topics = ["睡眠", "梦", "焦虑"]
    try:
        from session_store import store
    except Exception:
        return []
    try:
        known = store.list_facts(owner or "local", limit=60)
    except Exception:
        return []
    today = date.today().isoformat()
    updated = []
    for item in known:
        key = str(item.get("key") or "")
        val = str(item.get("value") or "")
        if not any(w in key for w in STATE_KEYS):
            continue                      # 不是状态类（比如"梦境内容"），不动
        blob = key + val
        if not any(any(w in blob for w in TOPICS[t]) for t in hit_topics):
            continue
        if "好转" in val or "安稳了" in val:
            continue
        new_val = f"{val}（{today} 说好多了）"[:200]
        try:
            if store.upsert_fact(owner or "local", key, new_val):
                updated.append(key)
        except Exception:
            pass
    return updated
