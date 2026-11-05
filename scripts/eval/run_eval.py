"""批量评测：读 eval_cases.json，逐条跑一轮对话并汇总。

相比旧版
1. 去掉了「同一个用例调用两次 react」的重复（旧版评测成本直接翻倍）。
2. 状态统计基于 react 真实返回的 status，而不是「没崩就算通过」。
3. 顺带把每轮的 trace 落盘，并把结果写成 eval_report.json 方便复查。
4. 单个用例失败不会中断整轮评测。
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

import json
import time

import config
import trace_log
from simple_agent.agent import react

CASES_FILE = config.BASE_DIR / "eval_cases.json"
REPORT_FILE = config.BASE_DIR / "eval_report.json"


def run_all_evals() -> dict:
    cases = config.load_json(CASES_FILE, [])
    if not isinstance(cases, list) or not cases:
        print("❌ 没有读到评测用例（eval_cases.json）")
        return {"total": 0, "results": []}

    results = []
    print("🚀 开始评测昔涟 (这可能需要几分钟)...\n")

    for case in cases:
        print("----------------------------------------")
        print(f"📝 测试编号: {case.get('id')} | 分类: {case.get('category')}")
        print(f"👤 用户输入: {case.get('input')}")

        turn_id = trace_log.new_turn_id()
        start_time = time.time()
        try:
            result = react(case.get("input", ""), history=[], turn_id=turn_id)
            answer = "".join(list(result.get("answer_stream") or [])) or "（模型返回为空）"
            status = result.get("status", "unknown")
            duration = round(time.time() - start_time, 2)
            print(f"🤖 昔涟回答: {answer}")
            print(f"⏱️ 耗时: {duration}s | 状态: {status} | turn_id: {turn_id}")
            print(f"✅ 期望行为: {case.get('expected_behavior')}")
            print(f"❌ 禁止行为: {case.get('forbidden_behavior')}")
            results.append(
                {
                    "id": case.get("id"),
                    "category": case.get("category"),
                    "answer": answer,
                    "status": status,
                    "duration": duration,
                    "turn_id": turn_id,
                }
            )
        except Exception as exc:  # react 理论上不抛异常，这里只是最后一道保险
            print(f"❌ 发生崩溃报错: {exc}")
            results.append(
                {
                    "id": case.get("id"),
                    "category": case.get("category"),
                    "status": "crash",
                    "error": str(exc),
                }
            )

        time.sleep(1)  # 稍微休息，防止 API 频率限制

    total = len(results)
    completed = len([r for r in results if r.get("status") == "completed"])
    crashed = len([r for r in results if r.get("status") == "crash"])
    avg_time = sum(r.get("duration", 0) for r in results) / total if total else 0

    print("\n" + "=" * 40)
    print("📊 评测总结报告")
    print("=" * 40)
    print(f"总测试用例: {total}")
    print(f"正常完成: {completed} ({round(completed / total * 100, 1) if total else 0}%)")
    print(f"系统崩溃: {crashed}")
    print(f"平均响应时间: {round(avg_time, 2)}秒")
    print("=" * 40)
    print("💡 请人工核对每条回答是否符合【期望行为】、没有触发【禁止行为】。")
    print(f"   每轮的完整轨迹可以在 trace.jsonl 里按 turn_id 检索。")

    report = {
        "total": total,
        "completed": completed,
        "crashed": crashed,
        "avg_duration": round(avg_time, 2),
        "results": results,
    }
    config.save_json(REPORT_FILE, report)
    print(f"📄 报告已写入 {REPORT_FILE.name}")
    return report


if __name__ == "__main__":
    run_all_evals()
