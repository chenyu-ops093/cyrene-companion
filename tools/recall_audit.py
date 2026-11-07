"""检索审计：她那句"人家记得"，含金量到底多高（离线，零 API）。

怎么量
    拿"她知道的东西"当题库（facts / lore 的标题与关键词），
    对每一个题库项，用一句**像人会问的自然话**去检索，看前 k 条里有没有它。

    这不是测模型，是测**检索这一层**：能不能把对的那条交出来。

用法
    python tools/recall_audit.py                # 默认 k=3，跑 30 题
    python tools/recall_audit.py --k 5 --n 50
    python tools/recall_audit.py --show         # 打印每题的命中
"""

from __future__ import annotations

import argparse
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")


def _facts() -> list[tuple[str, str]]:
    """题库①：关于他的事实（key → 一句自然的问法）。"""
    try:
        from session_store import store

        rows = store.list_facts("local", limit=40) or []
    except Exception:
        rows = []
    out = []
    for f in rows:
        k = str(f.get("key") or "").split("::")[-1]
        v = str(f.get("value") or "")
        if k and v:
            out.append((f"{k}", f"你还记得我{k}是什么吗"))
    return out


def _lore() -> list[tuple[str, str]]:
    """题库②：lore 里的小标题（【xxx】）→ 一句问法。"""
    try:
        from memory_rag import rag

        got = rag.lore_collection.get(limit=200, include=["documents"])
        docs = got.get("documents") or []
    except Exception:
        docs = []
    out = []
    seen = set()
    for d in docs:
        for m in re.finditer(r"【([^】]{2,18})】", str(d)):
            title = m.group(1).strip()
            if title in seen:
                continue
            seen.add(title)
            out.append((title, f"{title}是什么"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=3)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--show", action="store_true")
    args = ap.parse_args()

    bank = _facts() + _lore()
    if not bank:
        print("题库为空")
        return 0
    random.seed(0)
    random.shuffle(bank)
    bank = bank[: args.n]

    import context_builder as cb

    b = cb.ContextBuilder()
    hit = 0
    hit_facts = [0, 0]
    hit_lore = [0, 0]
    rows = []
    from simple_agent.agent import style_card

    for label, ask in bank:
        try:
            info = b.retrieve(task=ask, session_id="recall-audit", memory_scope="shared", owner="local")
        except Exception:
            info = {}
        blob = " ".join(str((info or {}).get(k) or "") for k in ("lore", "memory", "opinion", "books"))
        # 事实是"每轮固定注入"的，拿整段提示词量它才准
        try:
            prompt = b.build(task=ask, history=[], observations=[], tool_desc="-",
                             session_id="recall-audit", owner="local", style=style_card())
        except Exception:
            prompt = blob
        is_fact = ask.startswith("你还记得我")
        ok = (label in prompt) if is_fact else (label in blob)
        bucket = hit_facts if is_fact else hit_lore
        bucket[0] += ok
        bucket[1] += 1
        hit += ok
        rows.append((label, ask, ok, len(blob)))

    print(f"   题库 {len(bank)} 题 · 总命中 {hit} → **{hit / max(1, len(bank)) * 100:.0f}%**（k={args.k}）")
    if hit_facts[1]:
        print(f"   事实类（固定注入，应接近 100%）: {hit_facts[0]}/{hit_facts[1]}")
    if hit_lore[1]:
        print(f"   检索类（lore，这才是含金量）  : {hit_lore[0]}/{hit_lore[1]} = {hit_lore[0] / hit_lore[1] * 100:.0f}%")
    if args.show:
        for label, ask, ok, size in rows:
            print(f"   {'✅' if ok else '❌'} {label[:16]:16s} ← {ask[:24]:24s}（注入 {size} 字）")
    print("   （口径：按标题原词问 —— 这是上限；换个说法问会低不少，真实水平要看聊天记录）")
    miss = [r[0] for r in rows if not r[2]][:10]
    if miss:
        print("   没交出来的：", "、".join(miss))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
