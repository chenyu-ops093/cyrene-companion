"""童年故事讲过了就别反复端出来。

现象
    她说「等人家读完，给你讲讲小时候的事」→ 过几轮又「今天翻到第十七章，
    正好读到一段小时候的事，等会儿讲给你听」——同一件事被反复承诺/重讲。

做法
    记「讲过童年的事」的日期；14 天内再聊到，提示词里写清楚：
    已经讲过了，别再主动提；他问就用一句话认了（"讲过啦"），或者换个细节，别重讲一遍。

对外
    note(owner, reply)  -> 这轮要是真讲了童年的事，记一笔
    hint(owner)         -> 14 天内讲过就返回提示，否则空
    told_days(owner)    -> 距上次几天
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import config

STATE = config.BASE_DIR / "story_log.json"
KEEP_DAYS = 14

# "讲童年的事"的迹象：小时候/童年 + 讲的动词
_CHILD = re.compile(r"(小时候|童年|小的时候|年幼)")
_TELL = re.compile(r"(讲|说|聊|那回|有一回|那时候|人家在)")
# 只是提到、并不是在讲：带有"等会儿/下次/答应"的算承诺，不算讲过
_PROMISE_ONLY = re.compile(r"(等会儿|等会|下次|改天|回头|答应|欠你|再讲)")


def _load() -> dict[str, str]:
    try:
        if STATE.is_file():
            d = json.loads(STATE.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return {str(k): str(v) for k, v in d.items()}
    except Exception:
        pass
    return {}


def _save(d: dict[str, str]) -> None:
    try:
        cutoff = time.time() - KEEP_DAYS * 86400
        out = {}
        for k, v in d.items():
            try:
                if time.mktime(time.strptime(v, "%Y-%m-%d")) >= cutoff:
                    out[k] = v
            except Exception:
                continue
        STATE.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def note(owner: str, reply: str) -> None:
    t = str(reply or "")
    if not t or not _CHILD.search(t):
        return
    if _PROMISE_ONLY.search(t) and not re.search(r"(讲啦|讲完|那回|有一回)", t):
        return  # 只是又答应一次，不算讲过
    if not _TELL.search(t) or len(t) < 40:
        return
    d = _load()
    d[str(owner or "local")] = time.strftime("%Y-%m-%d")
    _save(d)


def told_days(owner: str) -> float:
    d = _load()
    v = d.get(str(owner or "local"))
    if not v:
        return 999.0
    try:
        return (time.time() - time.mktime(time.strptime(v, "%Y-%m-%d"))) / 86400
    except Exception:
        return 999.0


def hint(owner: str) -> str:
    days = told_days(owner)
    if days > KEEP_DAYS:
        return ""
    when = "今天" if days < 1 else ("昨天" if days < 2 else f"{int(days)} 天前")
    return (
        "\n<story_told>\n"
        f"【童年的事】{when}你已经讲过了。**别再主动提**，也别再说「等会儿给你讲小时候的事」。\n"
        "他要是问起：一句话认了（「讲过啦，你还没听够呀」），或者只补一个新细节，别重讲一遍。\n"
        "</story_told>\n"
    )
