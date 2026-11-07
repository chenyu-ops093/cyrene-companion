"""不改 .env 也能对比模型：同一批问题，跑两个模型，并排看输出。

用法（DeepSeek 的 key 用环境变量传，不写进任何文件）
    $env:DEEPSEEK_API_KEY = "sk-..."
    python tools/compare_models.py --other-key-env DEEPSEEK_API_KEY --other-base https://api.deepseek.com/v1 --other-model deepseek-chat

    # 只想看裸模型（不走她的完整流程，只发同一段提示词）：
    python tools/compare_models.py ... --mode raw

    # 想跑她的完整一轮（决策 JSON + 工具 + 语气）：
    python tools/compare_models.py ... --mode full

注意
    · 两边都**不改** .env，也不改任何文件；只在这次进程里换 client
    · 每条问题都会真的调用模型（花钱），默认 3 条
"""

from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")

QUESTIONS = [
    "在吗",
    "我觉得人活着就是在跟时间讨价还价",
    "你说的爱，到底是什么样的？",
]


def ask_raw(model: str, base: str, key: str, prompt: str) -> tuple[str, dict]:
    from openai import OpenAI

    c = OpenAI(api_key=key, base_url=base)
    t0 = time.time()
    # 和生产一致：稳定前缀 → system，任务/易变段 → user
    from simple_agent.agent import _messages_for

    r = c.chat.completions.create(
        model=model,
        messages=_messages_for(prompt),
        temperature=0.7,
    )
    u = r.usage
    d = u.model_dump() if hasattr(u, "model_dump") else {}
    return (
        (r.choices[0].message.content or "").strip(),
        {
            "in": u.prompt_tokens,
            "cached": d.get("prompt_tokens_details", {}).get("cached_tokens") or 0,
            "out": u.completion_tokens,
            "sec": round(time.time() - t0, 1),
        },
    )


def run_full(questions: list[str], model: str, base: str, key: str) -> list[tuple[str, str, dict]]:
    """在她的完整流程里换掉模型（只改这次进程的 client / MODEL）。"""
    import simple_agent.agent as A
    from openai import OpenAI

    A.client = OpenAI(api_key=key, base_url=base)
    A.MODEL = model
    out = []
    for q in questions:
        t0 = time.time()
        r = A.react(q, history=[], session_id=f"cmp-{model[:8]}", owner="local")
        text = "".join(str(x) for x in r["answer_stream"]).strip()
        fails = sum(1 for e in r["trace"] if e.get("event") == "parse_failed")
        out.append((q, text, {"sec": round(time.time() - t0, 1), "parse_failed": fails}))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--other-model", required=True)
    ap.add_argument("--other-base", required=True)
    ap.add_argument("--other-key-env", default="DEEPSEEK_API_KEY")
    ap.add_argument("--mode", choices=("raw", "full"), default="raw")
    ap.add_argument("--n", type=int, default=3)
    args = ap.parse_args()

    other_key = os.getenv(args.other_key_env, "")
    if not other_key:
        print(f"   没找到 {args.other_key_env} 环境变量 —— 先 set 一下")
        return 1

    import config

    cur_model, cur_base, cur_key = config.model_name(), config.base_url(), config.api_key()
    if not cur_key:
        print("   当前模型没配 key")
        return 1

    qs = QUESTIONS[: args.n]
    print(f"   对比：{cur_model}（现在） vs {args.other_model}（候选） · 模式={args.mode}")
    print("")

    if args.mode == "raw":
        import context_builder as cb
        from simple_agent.agent import style_card

        prompt = cb.ContextBuilder().build(
            task=qs[0], history=[], observations=[], tool_desc="-", session_id="cmp", owner="local",
            style=style_card(),
        )
        print("   同一段提示词，两边各答一次\n")
        for name, model, base, key in (
            ("现在", cur_model, cur_base, cur_key),
            ("候选", args.other_model, args.other_base, other_key),
        ):
            try:
                text, meta = ask_raw(model, base, key, prompt)
            except Exception as exc:
                print(f"   [{name}] 失败：{exc}")
                continue
            print(f"   [{name}] {meta}")
            print(f"      {text[:300]}")
            print("")
        return 0

    for name, model, base, key in (
        ("现在", cur_model, cur_base, cur_key),
        ("候选", args.other_model, args.other_base, other_key),
    ):
        print(f"   ── {name}（{model}）──")
        for q, text, meta in run_full(qs, model, base, key):
            print(f"      Q: {q}")
            print(f"      A: {text[:240]}   {meta}")
        print("")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
