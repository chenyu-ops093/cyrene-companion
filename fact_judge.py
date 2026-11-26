"""事实有没有"冲突"，交给模型判，不交给"键名不等"这种死规则。

为什么
    11-17 那个死循环的源头之一：facts_apply 的规则是"同一个键、值不一样 = 冲突"，
    于是"撒娇时叫妈妈"和"平时叫伙伴"这种本来可以并存的话，被当成改口，
    提示词里写一句"这一轮先问一句"，她就真去问了。

    可"是不是冲突"是语义判断，代码判断不了：
        粉色 → 蓝色          改口（问他一句有意义）
        妈妈 / 伙伴           并存（都对，不该问）
        不太喜欢吃巧克力 / 不太喜欢吃但留着   同义（同一句话的两种说法）
        「称呼」既指他叫她、也指她叫他         其实是两件事（键名撞了）

做法
    · 写入时**不问**：先按"合并"记下（信息不丢），把这对候选丢进待判队列；
    · 后台（不占回复时间）用一次很短的模型调用判一下：
          change  改口      → 恢复旧值，挂一条"问一句"（同一话题 7 天内最多一次）
          both    并存      → 写成合并后的值，不问
          same    同义      → 留更完整的那条，不问
    · 判官只能"重组这两句话"，不能编新信息：结果里出现的二字片段必须基本来自旧值或新值，
      不满足就退回"合并"（保守，不丢、不问）。
    · 判不出来 / 调用失败 → 保持合并态，不问。默认就是"不问"。

放在哪跑
    _learn_facts 拿到候选后开一个 daemon 线程跑；不阻塞这一轮回复。
    没有候选就什么都不做（零调用）。
"""

from __future__ import annotations

import json
import threading
from datetime import datetime

PENDING_KEY = "fact_pending:"
JUDGE_KEY = "fact_judge:last"
MAX_CANDIDATES = 5          # 一次最多判几条，避免一次扫描把上下文撑爆

PROMPT = """下面是几条"他新说的话"和"你原来记的"，请逐条判断它们是什么关系。

**先问一句：这两句能不能同时成立？**
- 能 → both（这是默认）。又添了一样，不是换了：想吃蛋炒饭 / 想吃炸鸡；
  喜欢番茄 / 喜欢土豆；撒娇叫妈妈 / 平时叫伙伴。
  「想吃」「喜欢」「想买」这类是**清单，不是单选题**，多几样很正常。
- 不能 → 再看他是不是**明确否定了旧的**：
  · 说了"不喜欢了 / 不吃了 / 换了 / 不要了 / 戒了" → change；
  · 只是两次提到的不是同一件事 → 也用 both，别硬凑成改口。
- same：同一件事换了个说法（不太喜欢吃巧克力 / 不太喜欢吃但留着）。

只输出 JSON，不要解释：
{{"items":[{{"i":1,"kind":"both","value":"合并成一句该记下的话"}}]}}

value 的规矩：
- 只能用这两句里已经出现过的话来组织，**不许添加新的信息**；
- change 时 value 给应采用的新说法；same 时给更完整的那句；
- both 时给一句能同时装下两个说法的；实在装不下就用"；"连起来。

待判：
{items}
"""

# "明确否定"的证据。判成 change 时，两句里至少得有一个这样的字眼，
# 否则一律按 both（并存）处理——宁可多记一样，也不要去审问他"到底要哪个"。
_NEGATE = ("不", "没", "别", "换", "改", "戒", "不再", "取消", "算了", "腻")

# 吃喝喜好：清单式，多几样很正常。判成"改口"也直接记下，不去问。
_CASUAL = ("想吃", "想喝", "想买", "喜欢", "口味", "零食", "馋", "好吃")


# ---------------------------------------------------------------- 待判队列
def _store():
    from session_store import store

    return store


def _key(owner: str) -> str:
    return PENDING_KEY + (owner or "local")


def candidates(owner: str) -> list[dict]:
    try:
        raw = _store().get_meta(_key(owner))
        data = json.loads(raw) if raw else []
        return data if isinstance(data, list) else []
    except Exception:
        return []


def add_candidate(
    owner: str, key: str, old: str, new: str, turn: str = ""
) -> None:
    """记下"同一个键出现了两种说法"，等后台判官看。不阻塞、不提问。"""
    old = str(old or "").strip()[:120]
    new = str(new or "").strip()[:120]
    key = str(key or "").strip()[:40]
    if not key or not old or not new or old == new:
        return
    items = candidates(owner)
    for it in items:
        if it.get("key") == key and it.get("new") == new:
            return                              # 已经在队里了
    items.append(
        {
            "key": key,
            "old": old,
            "new": new,
            "turn": str(turn or "")[:32],
            "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
    )
    items = items[-MAX_CANDIDATES:]
    try:
        _store().set_meta(_key(owner), json.dumps(items, ensure_ascii=False))
    except Exception:
        pass


def clear(owner: str) -> None:
    try:
        _store().set_meta(_key(owner), "")
    except Exception:
        pass


# ---------------------------------------------------------------- 判官
def _grams(x: str) -> set[str]:
    s = "".join(str(x or "").split())
    return {s[i : i + 2] for i in range(len(s) - 1)}


def _cover(side: str, value: str) -> float:
    """value 里包含了 side 的多少（按二字片段算）。"""
    gs = _grams(side)
    if not gs:
        return 0.0
    return len(gs & _grams(value)) / len(gs)


def _trusted(value: str, old: str, new: str, kind: str = "both") -> bool:
    """判官写出来的话，得真的装着原来的意思，不能顺手编新信息。

    change：新值要基本等于新说法
    same  ：要基本等于旧值或新值其中之一
    both  ：旧值、新值的意思都得还在里面
    """
    value = str(value or "").strip()
    if not value:
        return False
    if kind == "change":
        return _cover(new, value) >= 0.6
    if kind == "same":
        return max(_cover(old, value), _cover(new, value)) >= 0.6
    return _cover(old, value) >= 0.6 and _cover(new, value) >= 0.6


def _default_ask(prompt: str) -> str:
    from simple_agent.agent import plain_completion

    return plain_completion(prompt, temperature=0.2, max_tokens=300)


def _explicit_change(old: str, new: str) -> bool:
    """这两句里有没有"明确否定"的字眼。没有就不算改口。"""
    blob = f"{old}{new}"
    return any(w in blob for w in _NEGATE)


def _casual(key: str, old: str, new: str) -> bool:
    """吃喝喜好这类"清单"式的闲聊事实：改了就改，不值得问一句。"""
    blob = f"{key}{old}{new}"
    return any(w in blob for w in _CASUAL)


def judge(owner: str, ask=None) -> dict:
    """把待判队列判一遍并落库。返回 {kind: 次数} 统计（失败返回空）。"""
    import fact_conflict
    import fact_topic

    owner = owner or "local"
    items = candidates(owner)
    if not items:
        return {}
    ask = ask or _default_ask
    listing = "\n".join(
        f'{i + 1}. 键「{it["key"]}」\n   原来记的：{it["old"]}\n   他这回说的：{it["new"]}'
        for i, it in enumerate(items)
    )
    try:
        raw = ask(PROMPT.format(items=listing))
    except Exception:
        return {}
    data = {}
    try:
        i, j = str(raw).find("{"), str(raw).rfind("}")
        if i >= 0 and j > i:
            data = json.loads(str(raw)[i : j + 1])
    except Exception:
        data = {}
    verdicts = data.get("items") if isinstance(data, dict) else None
    if not isinstance(verdicts, list):
        return {}

    stats: dict[str, int] = {}
    handled: set[int] = set()
    by_index: dict[int, dict] = {}
    for v in verdicts:
        if not isinstance(v, dict):
            continue
        try:
            idx = int(v.get("i"))
        except Exception:
            continue
        if 1 <= idx <= len(items):
            by_index[idx] = v

    for idx, it in enumerate(items, start=1):
        v = by_index.get(idx) or {}
        kind = str(v.get("kind") or "").strip().lower()
        value = str(v.get("value") or "").strip()
        key, old, new = it["key"], it["old"], it["new"]
        if not kind:
            kind = "both"
        if kind not in ("change", "both", "same"):
            kind = "both"
        # "改口"必须说得明确：两句里没有"不/换/戒…"这种否定，就按并存处理。
        # 11-26 那次："想吃蛋炒饭" → "想吃炸鸡"，判官判成 change，她就去问
        # "是又添了一样，还是换口味啦" —— 人家只是又想吃一样东西。
        if kind == "change" and not _explicit_change(old, new):
            kind = "both"
        if value and not _trusted(value, old, new, kind):
            value = ""                       # 判官开始编了 → 退回合并

        try:
            if kind == "change":
                if _casual(key, old, new):
                    # 吃喝喜好是清单：真改口也直接记，不问"是换口味了吗"
                    _store().upsert_fact(owner, key, value or new)
                else:
                    # 改口：先把旧值摆回去（提示词里"你记得的是"才是真的），再挂一次问
                    _store().upsert_fact(owner, key, old)
                    topic = fact_topic.topic_of(key, f"{old}{new}")
                    if not (topic and fact_topic.never_ask(topic)):
                        fact_conflict.set_pending(owner, key, old, new, it.get("turn", ""))
                handled.add(idx)
            elif kind == "same":
                best = value or (old if len(old) >= len(new) else new)
                _store().upsert_fact(owner, key, best)
                handled.add(idx)
            else:                             # both：合并，不问
                merged = value or fact_topic.merge(old, new)
                _store().upsert_fact(owner, key, merged)
                handled.add(idx)
        except Exception:
            continue
        stats[kind] = stats.get(kind, 0) + 1

    clear(owner)
    try:
        _store().set_meta(
            JUDGE_KEY + owner,
            json.dumps(
                {"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "stats": stats, "n": len(items)},
                ensure_ascii=False,
            ),
        )
    except Exception:
        pass
    return stats


_LOCK = threading.Lock()


def maybe_run(owner: str = "local") -> None:
    """有候选就判一遍；没有就什么都不做。任何异常都不外抛。"""
    try:
        if not candidates(owner):
            return
        if not _LOCK.acquire(blocking=False):
            return                            # 已经有人在判了
        try:
            judge(owner)
        finally:
            _LOCK.release()
    except Exception:
        pass


def run_in_background(owner: str = "local") -> None:
    """开个 daemon 线程判，别挡着这一轮回复。"""
    try:
        threading.Thread(target=maybe_run, args=(owner,), daemon=True).start()
    except Exception:
        pass


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    owner = "local"
    print("待判候选：")
    for it in candidates(owner):
        print(f"  {it['key']}: {it['old']}  →  {it['new']}")
    if not candidates(owner):
        print("  （空）")
