"""补判：把 RAGAS 并发 4 时超时判成 0 的 faithfulness 重判一遍（单线程）。

为什么
    并发 4 跑 20 条时，有 10 条 faithfulness 恰好是 0.0，但 context_recall 是 1.0
    —— 上下文里明明有依据。那是判分调用超时被记成了 0，不是她的问题。

用法（在 .venv-ragas 里）：
    .venv-ragas/Scripts/python.exe scripts/eval/repair_faithfulness.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent.parent
DATASET = BASE / "ragas_dataset.jsonl"
REPORT = BASE / "ragas_report.json"


def main() -> int:
    sys.path.insert(0, str(BASE))
    import config

    rows = [json.loads(x) for x in DATASET.read_text(encoding="utf-8").splitlines() if x.strip()]
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    by_q = {str(r.get("user_input") or ""): r for r in report}

    todo = [
        r
        for r in rows
        if r.get("answer") and (by_q.get(r["question"], {}).get("faithfulness") or 0) == 0
    ]
    print(f"   需要重判: {len(todo)} 条")

    from datasets import Dataset
    from langchain_openai import ChatOpenAI
    from ragas import RunConfig, evaluate
    from ragas.llms import LangchainLLMWrapper
    from ragas.metrics import faithfulness

    llm = LangchainLLMWrapper(
        ChatOpenAI(
            model=config.model_name(),
            api_key=config.api_key(),
            base_url=config.base_url(),
            temperature=0,
            timeout=300,
        )
    )

    fixed = 0
    for i, r in enumerate(todo, 1):
        ds = Dataset.from_list(
            [
                {
                    "question": r["question"],
                    "answer": r["answer"],
                    "contexts": r["contexts"] or ["（没有检索到内容）"],
                    "ground_truth": r["ground_truth"],
                }
            ]
        )
        try:
            res = evaluate(
                ds,
                metrics=[faithfulness],
                llm=llm,
                run_config=RunConfig(max_workers=1, timeout=300),
                raise_exceptions=False,
            )
            df = res.to_pandas()
            val = float(df.select_dtypes("number")["faithfulness"].iloc[0])
            print(f"   {i}/{len(todo)} {r['question'][:18]} → {round(val, 3)}")
            if r["question"] in by_q:
                by_q[r["question"]]["faithfulness"] = val
                fixed += 1
        except Exception as exc:
            print(f"   {i}/{len(todo)} {r['question'][:18]} → 仍失败：{str(exc)[:60]}")

    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    vals = [float(x.get("faithfulness") or 0) for x in report]
    print(f"   重判 {fixed} 条 | 新的 faithfulness 平均: {round(sum(vals) / max(1, len(vals)), 3)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
