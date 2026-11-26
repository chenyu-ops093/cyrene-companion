"""用真正的 RAGAS 跑一次评测（在 .venv-ragas 里跑）。

    .venv-ragas/Scripts/python.exe scripts/eval/run_ragas.py --limit 8

为什么单独一个 venv
    ragas 会拖进 langchain / datasets 一大串，主环境里 openai 还是 1.30，装完容易打架。
    评测在隔离环境里跑，主程序一点不受影响。

判分模型用她自己的那个（deepseek），不额外开账号。
指标（对应书里那四个维度）：
    faithfulness       回答里的说法，能不能在检索到的上下文里找到依据  → 引用精确
    context_recall     该说的关键点，上下文里有没有                        → 引用召回
    context_precision  检索回来的内容，有多少是真相关的                    → 引用精确
    answer_relevancy   回答有没有答到点上                                  → 感知效用
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent.parent
DATASET = BASE / "ragas_dataset.jsonl"
OUT = BASE / "ragas_report.json"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--in", dest="inp", default=str(DATASET))
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--relevancy", action="store_true")
    args = ap.parse_args()

    rows = [json.loads(x) for x in Path(args.inp).read_text(encoding="utf-8").splitlines() if x.strip()]
    rows = [r for r in rows if r.get("answer")]
    if args.limit:
        rows = rows[: args.limit]
    if not rows:
        print("   没有可评的数据（先跑 export_ragas.py，别加 --no-answer）")
        return 1

    # 主环境的 config 读不到就退化到环境变量
    try:
        sys.path.insert(0, str(BASE))
        import config

        key, base, model = config.api_key(), config.base_url(), config.model_name()
    except Exception:
        key = os.environ.get("DEEPSEEK_API_KEY", "")
        base = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
        model = os.environ.get("DEEPSEEK_MODEL", "deepseek-flash")

    from datasets import Dataset
    from langchain_openai import ChatOpenAI
    from ragas import RunConfig, evaluate
    from ragas.llms import LangchainLLMWrapper
    from ragas.metrics import context_precision, context_recall, faithfulness

    # answer_relevancy 要 embedding，默认不跑（--relevancy 才加）

    llm = LangchainLLMWrapper(
        ChatOpenAI(
            model=model,
            api_key=key,
            base_url=base,
            temperature=0,
            timeout=120,
        )
    )

    ds = Dataset.from_list(
        [
            {
                "question": r["question"],
                "answer": r["answer"],
                "contexts": r["contexts"] or ["（没有检索到内容）"],
                "ground_truth": r["ground_truth"],
            }
            for r in rows
        ]
    )

    _metrics = [faithfulness, context_recall, context_precision]
    if args.relevancy:
        from ragas.metrics import answer_relevancy

        _metrics.append(answer_relevancy)

    result = evaluate(
        ds,
        metrics=_metrics,
        run_config=RunConfig(max_workers=4, timeout=300),
        llm=llm,
        raise_exceptions=False,
    )
    print("=" * 60)
    df = None
    try:
        df = result.to_pandas()
    except Exception as exc:
        print(f"   to_pandas 失败：{exc}")
    if df is not None:
        num = df.select_dtypes("number")
        for col in num.columns:
            print(f"   {col}: {round(float(num[col].mean()), 3)}")
        try:
            df.to_json(args.out, orient="records", force_ascii=False, indent=2)
            print(f"   明细已写入 {args.out}")
        except Exception as exc:
            print(f"   明细写入失败：{exc}")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
