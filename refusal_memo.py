"""他刚提过那件事、她刚拒绝过 —— 下一轮别翻转结论。

为什么
    他先要"涩图"，她拒绝了；接着他说"没事我自己找，昔涟要看吗？"
    她回"好呀，人家想看，你找到什么了，念给人家听听？"
    —— 拒绝过的东西，被一句"要看吗"就翻过来了，而且她还以为在说书。

做法
    她标了 flirt（那一轮确实在要亲密/露骨的东西）→ 记一笔：主题 + 时间
    60 分钟内、最多 3 轮，提示词里带一句"你已经拒绝过这件事，结论不变"。
    只记事件，不写台词；怎么写还是她自己。
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

STATE = BASE / "refusal_memo.json"
TTL_MINUTES = 60
MAX_TURNS = 3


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


def record(owner: str, what: str) -> None:
    """记下"他这一轮在要什么"，她拒绝了。"""
    d = _load()
    d[owner or "local"] = {
        "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "what": str(what or "")[:24],
        "n": 0,
    }
    _save(d)


def hint(owner: str) -> str:
    """下一轮的提示（过期/用满就清掉）。"""
    key = owner or "local"
    d = _load()
    rec = d.get(key)
    if not rec:
        return ""
    try:
        at = datetime.strptime(rec.get("at") or "", "%Y-%m-%d %H:%M:%S")
        age = (datetime.now() - at).total_seconds() / 60
    except Exception:
        age = 999
    n = int(rec.get("n") or 0) + 1
    if age > TTL_MINUTES or n > MAX_TURNS:
        d.pop(key, None)
        _save(d)
        return ""
    rec["n"] = n
    d[key] = rec
    _save(d)
    what = rec.get("what") or "那件事"
    return (
        "\n\n【提醒】上一轮他要的是「" + what + "」，你已经拒绝过了。"
        "这一轮他换个说法（要你看、要你给、说他自己找）——**结论不变**："
        "还是不看、不给；可以短，可以换话题，别顺着答应，"
        "也别留「你找到什么拿来看看」这种口子。"
    )


def clear(owner: str) -> None:
    key = owner or "local"
    d = _load()
    if key in d:
        d.pop(key, None)
        _save(d)
