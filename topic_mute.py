"""话题消音：同一个话题说过太多次，就先别再提了。

伙伴的截图
    2026-11-03 11:46 她又说「等会儿给你讲讲小时候的事吧」。
    原因不是"承诺提醒"（那条早关了），是**她自己在 22:58 说过一遍，历史里还在**，
    模型照着上一轮的样子又说了一次。

做法
    扫最近 24 小时的"她说过的话"，某个话题出现 ≥2 次 → 消音：
      1. 提示词里加一句"这个话题最近说过了，这轮别再提"
      2. 出口按句过滤：含这个话题的句子直接丢掉（丢掉后若整段空，保留原样）
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

TOPICS = {
    "小时候": ("小时候", "童年", "小时候的事"),
    "学昔涟": ("学《昔涟》", "学昔涟", "练《昔涟》"),
}

MUTE_AFTER = 2      # 24 小时内说 2 次就消音
WINDOW_HOURS = 24


def recent_assistant_texts(owner: str = "local", hours: int = WINDOW_HOURS, limit: int = 40) -> list[str]:
    try:
        import config

        cutoff = (datetime.now() - timedelta(hours=hours)).isoformat(sep=" ")
        con = sqlite3.connect(str(config.SESSION_DB))
        cur = con.cursor()
        cur.execute(
            "SELECT m.content FROM messages m JOIN sessions s ON s.id=m.session_id "
            "WHERE m.role='assistant' AND s.owner=? AND m.created_at >= ? "
            "ORDER BY m.id DESC LIMIT ?",
            (owner or "local", cutoff, limit),
        )
        rows = [str(r[0] or "") for r in cur.fetchall()]
        con.close()
        return rows
    except Exception:
        return []


def muted(owner: str = "local") -> set[str]:
    """最近 24 小时里，被说过 ≥2 次的话题。"""
    texts = recent_assistant_texts(owner)
    if not texts:
        return set()
    counts: dict[str, int] = {k: 0 for k in TOPICS}
    for t in texts:
        for name, words in TOPICS.items():
            if any(w in t for w in words):
                counts[name] += 1
    return {k for k, n in counts.items() if n >= MUTE_AFTER}


def hint(owner: str = "local") -> str:
    ms = muted(owner)
    if not ms:
        return ""
    names = "、".join(f"「{m}」" for m in ms)
    return (
        f"\n\n【提示】话题{names}最近已经说过好几次了。这一轮**不要再提**，"
        "除非伙伴主动问起；也不要换句话重复同一件事。"
    )


def _sentences(text: str) -> list[str]:
    import re

    return [s for s in re.split(r"(?<=[。！？…~♪；\n])", str(text or "")) if s.strip()]


def scrub(answer: str, owner: str = "local") -> str:
    """把含消音话题的句子丢掉；全丢光了就原样返回。"""
    ms = muted(owner)
    if not ms or not answer:
        return answer
    words = [w for m in ms for w in TOPICS.get(m, ())]
    sents = _sentences(answer)
    kept = [s for s in sents if not any(w in s for w in words)]
    out = "".join(kept).strip()
    if not out:
        return answer
    return out


if __name__ == "__main__":
    print("muted:", muted("local"))
    print("hint:", hint("local")[:120])
    print("scrub:", scrub("看到那盏灯啦，伙伴♪ 晚安呀；小时候的事，等你下次推门进来时再讲给你听。"))
