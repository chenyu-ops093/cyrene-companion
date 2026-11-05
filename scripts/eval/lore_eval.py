"""她的故事记忆 · 量化测试。

测三件事：
1. **事实命中率**：问 20 道剧情题，回答里是否出现预期关键词（must_have 命中一项即算对）
2. **编造率**：回答里是否出现 must_not（明确不该出现的错误说法）
3. **闲聊泄漏率**：5 道闲聊里，是否冒出故事专有名词（说明"把不相干记忆塞进来"了）

用法：
    python lore_eval.py                 # 跑全部
    python lore_eval.py --limit 5        # 只跑前 5 道
    python lore_eval.py --report xxx.json
"""

from __future__ import annotations

# ===== 目录调整补丁（2026-11 整理）：本文件原在项目根，现移入子目录 =====
# 作用：找到项目根（有 config.py 的那一层），保证 import 本地模块、以及所有
# "相对项目根"的路径照样能用。跟本文件在几层目录里无关——别再改成写死的 parents[N]。
import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
del _sys, _pathlib, _p
# ===== 补丁结束 =====

import argparse
import json
import time
from pathlib import Path

import config

CASES_FILE = config.BASE_DIR / "lore_eval_cases.json"
REPORT = config.BASE_DIR / "lore_eval_report.json"


def norm(text: str) -> str:
    return (text or "").replace(" ", "").lower()


def ask(question: str) -> str:
    from simple_agent.agent import react

    result = react(question, history=[], session_id="lore-eval", owner="local")
    return "".join(result.get("answer_stream") or "").strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--report", default=str(REPORT))
    args = ap.parse_args()

    data = json.loads(CASES_FILE.read_text(encoding="utf-8"))
    cases = data.get("cases", [])
    chat_cases = data.get("chat_cases", [])
    if args.limit:
        cases = cases[: args.limit]
        chat_cases = chat_cases[: max(1, args.limit // 4)]

    rows: list[dict] = []

    print("=" * 60)
    print("一、事实命中 / 编造检查")
    print("=" * 60)
    for case in cases:
        t0 = time.time()
        answer = ask(case["q"])
        low = norm(answer)
        hits = [k for k in case["must_have"] if norm(k) in low]
        bad = [k for k in case["must_not"] if norm(k) in low]
        ok = bool(hits) and not bad
        rows.append(
            {
                "id": case["id"],
                "q": case["q"],
                "ok": ok,
                "hits": hits,
                "missing_all": not hits,
                "bad": bad,
                "len": len(answer),
                "seconds": round(time.time() - t0, 1),
                "answer": answer,
            }
        )
        flag = "✅" if ok else ("❌编造" if bad else "⚠️未命中")
        print(f"   {case['id']:8} {flag:6} 命中{len(hits)}/{len(case['must_have'])} | {len(answer):3d}字 | {case['q'][:22]}")

    print()
    print("=" * 60)
    print("二、闲聊泄漏检查（回答里不该出现故事专有名词）")
    print("=" * 60)
    leaks = 0
    for case in chat_cases:
        answer = ask(case["q"])
        low = norm(answer)
        leaked = [k for k in case["banned"] if norm(k) in low]
        if leaked:
            leaks += 1
        rows.append(
            {
                "id": case["id"],
                "q": case["q"],
                "ok": not leaked,
                "leaked": leaked,
                "len": len(answer),
                "answer": answer,
            }
        )
        flag = "✅干净" if not leaked else f"⚠️泄漏{leaked}"
        print(f"   {case['id']:8} {flag:12} {len(answer):3d}字 | {case['q'][:22]}")

    total = len(cases)
    passed = sum(1 for r in rows if r["id"].startswith("lore_") and r.get("ok"))
    fabricated = sum(1 for r in rows if r["id"].startswith("lore_") and r.get("bad"))
    missed = sum(1 for r in rows if r["id"].startswith("lore_") and r.get("missing_all"))
    avg_len = round(sum(r["len"] for r in rows if r["id"].startswith("lore_")) / max(1, total), 1)
    avg_sec = round(
        sum(r["seconds"] for r in rows if r["id"].startswith("lore_")) / max(1, total), 1
    )

    summary = {
        "事实题数": total,
        "通过": passed,
        "命中率": f"{passed / max(1, total):.1%}",
        "编造": fabricated,
        "完全不命中": missed,
        "平均字数": avg_len,
        "平均耗时秒": avg_sec,
        "闲聊数": len(chat_cases),
        "闲聊泄漏": leaks,
    }
    print()
    print("=" * 60)
    for key, value in summary.items():
        print(f"   {key}: {value}")
    print("=" * 60)

    Path(args.report).write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"   明细已写入 {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
