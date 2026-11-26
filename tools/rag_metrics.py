"""RAG 评测：按书里那四个维度量一次（尽量不花钱）。

那四个维度出自《生成式搜索》那章的 RAG 评估小节：
    流畅性 fluency / 感知效用 perceived utility / 引用召回 citation recall / 引用精确 citation precision

这个脚本量的是**检索侧**和**文风侧**，不需要再跑一遍模型：

    引用召回率   题目要求的关键词，有没有出现在检索回来的上下文里
                 （上下文都没有 → 她不可能答对，这是检索的锅，不是她的）
    引用精确率   检索回来的几段里，有几段真的含关键词
                 （越低说明越像在"陪跑"，凑数段会把她的注意力带偏）
    流畅性       从历史回复里量：重复片段、句子数、长度、暗号率
    感知效用     这一项要人判，或者花一次模型当裁判；脚本只在 --judge 时才做

用法：
    python tools/rag_metrics.py                  # 只量检索 + 文风（不花钱）
    python tools/rag_metrics.py --judge --limit 5   # 再加一道 LLM 裁判（会调用模型）
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

CASES = BASE / "lore_eval_cases.json"


def norm(s: str) -> str:
    return (s or "").replace(" ", "").lower()


def _lcsub(a: str, b: str) -> int:
    """最长公共片段（量重复用）。"""
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    best = 0
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        ai = a[i - 1]
        for j in range(1, len(b) + 1):
            if ai == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best


def retrieval_metrics(limit: int = 0) -> dict:
    """引用召回 / 引用精确：只看"检索回来的东西"。"""
    import context_builder as cb

    data = json.loads(CASES.read_text(encoding="utf-8"))
    cases = data.get("cases", [])
    if limit:
        cases = cases[:limit]

    b = cb.ContextBuilder()
    rows = []
    for case in cases:
        try:
            r = b.retrieve(case["q"], session_id="rag-metrics", memory_scope="shared", owner="local")
        except Exception as exc:  # 检索本身挂了也要看得见
            rows.append({"id": case["id"], "recall": 0.0, "precision": 0.0, "error": str(exc)[:80]})
            continue
        ctx = "\n".join(str(v) for k, v in (r or {}).items() if k in ("memory", "lore", "recollection"))
        low = norm(ctx)
        keys = [k for k in case.get("must_have", []) if k]
        hit = [k for k in keys if norm(k) in low]
        # 精确率：把上下文按行拆成段，看几段真的命中
        segs = [s for s in ctx.split("\n") if s.strip()]
        good = [s for s in segs if any(norm(k) in norm(s) for k in keys)] if keys else []
        rows.append(
            {
                "id": case["id"],
                "recall": round(len(hit) / max(1, len(keys)), 3),
                "precision": round(len(good) / max(1, len(segs)), 3),
                "hits": hit,
                "missing": [k for k in keys if k not in hit],
                "segs": len(segs),
            }
        )

    n = max(1, len(rows))
    return {
        "题数": len(rows),
        "引用召回率": round(sum(r["recall"] for r in rows) / n, 3),
        "引用精确率": round(sum(r["precision"] for r in rows) / n, 3),
        "全命中题数": sum(1 for r in rows if r["recall"] >= 0.999),
        "一行没命中": sum(1 for r in rows if r["recall"] == 0),
        "rows": rows,
    }


def fluency_metrics(n: int = 200) -> dict:
    """流畅性：从她说过的话里量（不调模型）。"""
    import sqlite3

    import config

    con = sqlite3.connect(str(config.SESSION_DB))
    rows = [
        str(r[0])
        for r in con.execute(
            "SELECT content FROM messages WHERE role='assistant' ORDER BY id DESC LIMIT ?", (n,)
        )
    ]
    con.close()
    if not rows:
        return {"样本": 0}

    lens = [len(t) for t in rows]
    sents = [len([s for s in re.split(r"[。！？\n]", t) if s.strip()]) for t in rows]
    stickers = sum(1 for t in rows if re.search(r"\[[a-z_]+\]", t))
    # 重复：和它前面三条里任意一条的最长公共片段
    rep = 0
    for i, t in enumerate(rows):
        if any(_lcsub(t, o) >= 12 for o in rows[i + 1 : i + 4]):
            rep += 1
    return {
        "样本": len(rows),
        "平均字数": round(sum(lens) / len(lens), 1),
        "字数标准差": round((sum((x - sum(lens) / len(lens)) ** 2 for x in lens) / len(lens)) ** 0.5, 1),
        "平均句数": round(sum(sents) / len(sents), 2),
        "带表情": f"{round(stickers / len(rows) * 100)}%",
        "与前三轮高度重复": f"{round(rep / len(rows) * 100)}%",
    }


def judge_metrics(limit: int = 5) -> dict:
    """感知效用：用模型当裁判，只在 --judge 时做（会花钱、会等）。"""
    import json as _json

    import httpx

    import config

    data = _json.loads(CASES.read_text(encoding="utf-8"))
    cases = data.get("cases", [])[:limit]
    out = []
    try:
        from simple_agent.agent import react
    except Exception as exc:
        return {"错误": str(exc)[:80]}

    for case in cases:
        ans = "".join(react(case["q"], history=[], session_id="rag-judge", owner="local").get("answer_stream") or [])
        prompt = (
            "给这段回答打 1-5 分，只看它有没有用（信息价值 + 是否真的回答了这个问）。"
            "只回一个数字。\n问题：" + case["q"] + "\n回答：" + ans[:400]
        )
        try:
            import openai

            cli = openai.OpenAI(
                api_key=config.API_KEY, base_url=config.BASE_URL, http_client=httpx.Client(trust_env=False)
            )
            r = cli.chat.completions.create(
                model=config.MODEL,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=4,
                extra_body={"thinking": {"type": "disabled"}},
            )
            score = re.sub(r"[^0-9]", "", r.choices[0].message.content or "")[:1]
            out.append({"id": case["id"], "score": int(score) if score else 0})
        except Exception as exc:
            out.append({"id": case["id"], "error": str(exc)[:60]})
    vals = [x["score"] for x in out if x.get("score")]
    return {"题数": len(out), "平均分": round(sum(vals) / len(vals), 2) if vals else 0, "rows": out}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--judge", action="store_true")
    args = ap.parse_args()

    print("=" * 62)
    print("一、检索侧：引用召回 / 引用精确（不调模型）")
    print("=" * 62)
    r = retrieval_metrics(args.limit)
    for k in ("题数", "引用召回率", "引用精确率", "全命中题数", "一行没命中"):
        print(f"   {k}: {r[k]}")
    for row in r["rows"]:
        if row.get("recall", 0) < 0.999:
            print(f"   · {row['id']} 召回 {row['recall']} | 缺 {row.get('missing')}")

    print()
    print("=" * 62)
    print("二、文风侧：流畅性（从她的历史回复里量）")
    print("=" * 62)
    for k, v in fluency_metrics().items():
        print(f"   {k}: {v}")

    if args.judge:
        print()
        print("=" * 62)
        print("三、感知效用（模型当裁判，1-5）")
        print("=" * 62)
        j = judge_metrics(args.limit or 5)
        for k in ("题数", "平均分"):
            print(f"   {k}: {j[k]}")
        for row in j.get("rows", []):
            print(f"   · {row['id']}: {row.get('score') or row.get('error')}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
