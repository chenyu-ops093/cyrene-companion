"""把"同一件事被记成好几条"合并回一条。

为什么
    11-17 她隔两个小时又问了一遍"你之前撒娇的时候，是想让人家叫你「妈妈」的呀"。
    库里的「称呼」被记成了六条，每条各有一本待确认的账（见 fact_topic）。
    新规则（fact_topic + facts_apply）只会**从今往后**不再造新键；
    已经拆开的那几条得合并一次，否则她读到的还是几条互相打架的账。

用法
    python fact_merge.py                      # 只看称呼，不写库
    python fact_merge.py --list               # 登记了哪些话题
    python fact_merge.py --topic 巧克力        # 只看巧克力那一组
    python fact_merge.py --topic 巧克力 --apply  # 备份后合并

合并成什么
    话题登记表里的 base 是底稿（称呼那段是照 11-05 ~ 11-17 他原话写的），
    然后把库里各条值里"底稿没有的"信息并进去。要改就改 fact_topic.TOPICS 里的 base 再跑（幂等）。

安全
    · 默认只打印，不写库
    · --apply 会先把这一组事实整条备份成 backup_facts_merge_<时间>.json
    · never_ask 的话题合并后标 settled（她不再核对）；其余保持 open（可以自然提起）
"""

from __future__ import annotations

import json
import sys
from datetime import datetime

import config
from session_store import store

import fact_topic

DEFAULT_TOPIC = "称呼"


def _rows(owner: str, topic: str) -> list[dict]:
    out = []
    canon = fact_topic.canonical_key(topic)
    for it in store.list_facts(owner, limit=200) or []:
        key = str(it.get("key") or "").split("::")[-1]
        val = str(it.get("value") or "")
        if key == canon or fact_topic.topic_of(key, val) == topic:
            out.append(
                {
                    "key": key,
                    "value": val,
                    "status": str(it.get("status") or "open"),
                    "updated_at": it.get("updated_at"),
                }
            )
    return out


def plan(owner: str, topic: str) -> dict:
    sp = fact_topic.spec(topic)
    rows = _rows(owner, topic)
    base = str(sp.get("base") or "")
    merged = base
    leftovers: list[str] = []
    if base:
        # base 是照原话写好的底稿：只把底稿没涵盖的说法并进去，并标出来给人看
        for r in rows:
            if not fact_topic.covered(base, r["value"]):
                merged = fact_topic.merge(merged, r["value"], topic)
                leftovers.append(r["key"])
    else:
        for r in rows:
            merged = fact_topic.merge(merged, r["value"], topic)
    merged = merged[:200]
    keep = [r for r in rows if r["key"] == fact_topic.canonical_key(topic)]
    drop = [r for r in rows if r["key"] != fact_topic.canonical_key(topic)]
    return {
        "rows": rows,
        "merged": merged,
        "keep": keep,
        "drop": drop,
        "settled": fact_topic.never_ask(topic),
        "leftovers": leftovers,
    }


def _print_plan(owner: str, topic: str, p: dict) -> None:
    print(f"owner={owner} 话题={topic}（正名「{fact_topic.canonical_key(topic)}」）命中 {len(p['rows'])} 条")
    for r in p["rows"]:
        print(f"  [{r['status']:7}] {r['key']:8} | {r['value']}")
    print(f"\n合并后：\n  {p['merged']}")
    print(f"\n状态：{'settled（她不会再核对）' if p['settled'] else 'open（允许她自然提起）'}")
    print(f"要删掉的旧键：{[r['key'] for r in p['drop']]}")
    if p.get("leftovers"):
        print(f"底稿没涵盖、额外并进去的：{p['leftovers']}（建议把它们补进 base 再跑一次）")


def main(argv: list[str]) -> int:
    if "--list" in argv:
        for name in fact_topic.topics():
            sp = fact_topic.spec(name)
            print(f"{name:6} → {sp.get('canonical')}  never_ask={bool(sp.get('never_ask'))}")
        return 0

    apply = "--apply" in argv
    topic = DEFAULT_TOPIC
    owner = "local"
    for i, a in enumerate(argv):
        if a == "--topic" and i + 1 < len(argv):
            topic = argv[i + 1]
        if a == "--owner" and i + 1 < len(argv):
            owner = argv[i + 1]

    if topic not in fact_topic.topics():
        print(f"没有登记「{topic}」这个话题。已有：{fact_topic.topics()}")
        print("要加话题：在 fact_topic.TOPICS 里写一条规则（键名/动作词/对象词 + base）。")
        return 2

    p = plan(owner, topic)
    _print_plan(owner, topic, p)
    if not p["rows"]:
        print("库里没有这个话题的事实，不用动。")
        return 0
    if len(p["rows"]) == 1 and p["merged"] == p["rows"][0]["value"]:
        # 已经是一条、内容也没变 → 只可能差一个状态
        if p["settled"] and p["rows"][0]["status"] != "settled":
            if apply:
                store.set_fact_status(owner, fact_topic.canonical_key(topic), "settled")
                print("值已是一条，状态补成 settled。")
            else:
                print("值已是一条；状态还差 settled，加 --apply 补上。")
        else:
            print("已经是一条了，不用动。")
        return 0

    if not apply:
        print("\n（只是看看。要真合并就加 --apply，会先备份。）")
        return 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = config.BASE_DIR / f"backup_facts_merge_{stamp}.json"
    backup.write_text(
        json.dumps(
            {"owner": owner, "topic": topic, "before": p["rows"]},
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    print(f"\n已备份：{backup.name}")

    canon = fact_topic.canonical_key(topic)
    if not store.upsert_fact(owner, canon, p["merged"]):
        print("写入失败，什么都没删。")
        return 1
    if p["settled"]:
        store.set_fact_status(owner, canon, "settled")
    for r in p["drop"]:
        store.delete_fact(owner, r["key"])
    print(f"已合并：{len(p['rows'])} 条 → 1 条")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
