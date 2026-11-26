"""把评测数据导出成 RAGAS 要的格式（在主环境跑，不依赖 ragas）。

RAGAS 要四条：question / answer / contexts / ground_truth

    contexts     这一轮检索回来的原文（她真正看到的东西）
    ground_truth 标准答案（从 lore_eval_cases.json 的 must_have 拼出来）

用法：
    python scripts/eval/export_ragas.py --limit 8
    → ragas_dataset.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

CASES = BASE / "lore_eval_cases.json"
OUT = BASE / "ragas_dataset.jsonl"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--no-answer", action="store_true", help="只导检索上下文，不跑模型生成回答")
    args = ap.parse_args()

    import context_builder as cb

    data = json.loads(CASES.read_text(encoding="utf-8"))
    cases = data.get("cases", [])
    if args.limit:
        cases = cases[: args.limit]

    b = cb.ContextBuilder()
    rows = []
    for i, case in enumerate(cases, 1):
        q = case["q"]
        _sid = f"ragas-{case['id']}"   # 每题一个会话：连问 20 道设定题她会开始拒答
        r = b.retrieve(q, session_id=_sid, memory_scope="shared", owner="local") or {}
        ctx = []
        for key in ("lore", "memory", "recollection"):
            for seg in str(r.get(key) or "").split("\n"):
                if seg.strip():
                    ctx.append(seg.strip())
        answer = ""
        if not args.no_answer:
            try:
                from simple_agent.agent import react

                res = react(q, history=[], session_id=_sid, owner="local")
                answer = "".join(res.get("answer_stream") or []).strip()
            except Exception as exc:
                print(f"   [{case['id']}] 生成失败：{exc}")
        rows.append(
            {
                "question": q,
                "answer": answer,
                "contexts": ctx,
                "ground_truth": "；".join(case.get("must_have", [])),
            }
        )
        print(f"   {i}/{len(cases)} {case['id']} 上下文 {len(ctx)} 段 | 回答 {len(answer)} 字")

    with open(args.out, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"   已写入 {args.out}（{len(rows)} 条）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
