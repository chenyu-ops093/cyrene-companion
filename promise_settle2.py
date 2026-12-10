"""承诺落定增强：真的讲过了就结掉，别永远欠着。

原来只有一条宽泛规则（回复 ≥90 字 + 含叙述词 → 跟最近的承诺比相似度），
实际几乎不触发（"答应过你的事"能挂两周）。

现在：
    · 回复里出现承诺里的**话题关键词**（如 书 / 小时候 / 神谕牌），且不是"
      等会儿讲"这种再承诺 → 结掉
    · 他说"讲完了 / 听完了 / 谢谢" → 结掉最近一条
"""

import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import promise_ledger as pl

# 话题关键词：从承诺句里抓"讲什么"的名词
_KW_RE = re.compile(r"(小时候|神谕牌|哀丽秘榭|书|故事|那件事|那个梦|琴|歌|旅行|海边)")
# 还是"再承诺"的口气
_AGAIN_RE = re.compile(r"(等会儿|等会|待会儿|下次|改天|回头|再慢慢|先欠着|还欠|记着呢)")
# 他确认听完了
_DONE_RE = re.compile(r"(讲完|说完|听完|知道了|原来如此|谢谢|好听|真好)")


def _topics(text: str) -> list[str]:
    return list({m for m in _KW_RE.findall(str(text or ""))})


def settle_if_told(owner: str, reply: str) -> int:
    """回复里真讲了某件事 → 结掉对应承诺。返回结掉条数。"""
    r = str(reply or "")
    if len(r) < 45 or _AGAIN_RE.search(r):
        return 0
    told = set(_topics(r))
    if not told:
        return 0
    n = 0
    for it in pl.open_list(owner, limit=10):
        if told & set(_topics(it["text"])):
            pl.settle(owner, idx=it["id"])
            n += 1
    return n


def settle_by_user(owner: str, user_text: str) -> int:
    """他说"讲完了/听完了" → 把最近一条结掉。"""
    if not _DONE_RE.search(str(user_text or "")):
        return 0
    items = pl.open_list(owner, limit=1)
    if not items:
        return 0
    pl.settle(owner, idx=items[0]["id"])
    return 1


if __name__ == "__main__":
    con = sqlite3.connect(str(pl.DB))
    print("   promises:", con.execute("SELECT COUNT(*) FROM promises").fetchone()[0])
    con.close()
