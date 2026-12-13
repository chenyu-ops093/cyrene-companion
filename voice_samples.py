"""她的语气范本：从 `lore_lines.md` 里挑原台词，按会话轮换。

为什么要轮换
    固定 5 句会把她的语感往同一个方向带，久了就成新口癖。
    每次换几组，她学到的是"这一类句子的长度和落点"，不是某几句话。

为什么不每轮换
    这段在提示词的稳定前缀里（吃供应商的上下文缓存）。每轮换一次，
    后面的整段 prefix 都要重新计费——延迟和成本都会上去。
    所以默认**按会话轮换**：同一场对话里稳定，换一场就换一组。

想每轮都换的话：设 XILIAN_VOICE_PER_TURN=1，它会挪到易变区（缓存会失效，自己权衡）。
"""

from __future__ import annotations

import hashlib
import os
import random
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent
LINES = BASE / "lore_lines.md"
PER_TURN = (os.environ.get("XILIAN_VOICE_PER_TURN", "") or "") in ("1", "true", "on")

N_SAMPLES = 4
MIN_CHARS, MAX_CHARS = 4, 22          # 22 字上限：超过就不是日常说话的句子了
MAX_COMMAS = 2                        # 逗号多于两个，读完要换气——会教她把话说长

# 带这些名字的句子不当范本：她可能把名字也学过去
_SKIP = ("黑塔", "白厄", "丹恒", "开拓者", "无名客", "迷迷", "德谬歌", "螺丝", "来古士", "三月七", "铁墓")

FRAME = (
    "（学的是**长短和落点**：一句话就够，落在人或事上，不解释、不升华。\n"
    " 这些话不要说给伙伴听，也别改一个词就拿来用。）"
)


def _pool() -> list[str]:
    """从原台词里挑出适合当范本的短句。"""
    try:
        text = LINES.read_text(encoding="utf-8")
    except Exception:
        return []
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not (line.startswith("「") and line.endswith("」")):
            continue
        s = line[1:-1].strip()
        n = len(re.findall(r"[\u4e00-\u9fff]", s))
        if not (MIN_CHARS <= n <= MAX_CHARS):
            continue
        if any(k in s for k in _SKIP):
            continue
        if s.count("…") >= 2:          # 半句停顿太多的，学过去会变成喘气
            continue
        if s.count("，") > MAX_COMMAS:
            continue
        if "——" in s:                  # 破折号是她现在最重的毛病，别拿它当范例
            continue
        if "/" in s:                   # "他/她"这类转录残留，看着就不像台词
            continue
        out.append(s)
    # 去重保序
    seen, uniq = set(), []
    for s in out:
        if s not in seen:
            seen.add(s)
            uniq.append(s)

    # 优先挑"不带书名号概念词"的句子：那些更像日常说话，不会把术语带进闲聊。
    # 不足 12 句就退回全集，别把池子缩死。
    plain = [s for s in uniq if "「" not in s and "『" not in s]
    return plain if len(plain) >= 12 else uniq


def pick(key: str, n: int = N_SAMPLES) -> list[str]:
    """按 key 稳定地挑一组。同一个 key 永远同一组（缓存友好）。

    用 key 做种子的随机抽样，而不是"从头取连续 4 句"——后者会让相邻会话
    抽到大半相同的句子，轮换形同虚设。
    """
    pool = _pool()
    if not pool:
        return []
    if n >= len(pool):
        return list(pool)
    rnd = random.Random(str(key or ""))
    return rnd.sample(pool, n)


def block(key: str = "", n: int = N_SAMPLES) -> str:
    """给提示词用的一段。key 传会话 id（默认按会话轮换）。"""
    samples = pick(key, n)
    if not samples:
        return ""
    lines = "\n".join(f"- {s}" for s in samples)
    return (
        "\n<voice_samples>\n"
        "【她自己说过的几句话】（原台词）\n"
        f"{lines}\n"
        f"{FRAME}\n"
        "</voice_samples>\n"
    )
