"""冒烟测试：三段对照（trace 补归属 + output_pipeline + turn_dump + tools/why.py）。

不碰真实 trace.jsonl / logs/turns，全部走临时目录。
    python tests\test_turn_dump.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

failures: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        print(f"  OK   {name}")
    else:
        print(f"  FAIL {name}  {detail}")
        failures.append(name)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="why_"))
    trace = tmp / "trace.jsonl"
    turns = tmp / "turns"

    import trace_log
    import turn_dump

    trace_log.TRACE_PATH = trace
    turn_dump._DIR = turns

    turn_id = "20261105-234012-a1b2c3"
    session = "sess-test-001"

    # 1) bind 之后，只传 turn_id 的日志行也要带上 session_id
    trace_log.bind_turn(turn_id, session_id=session, owner="local")
    rec = trace_log.log_event({"event": "boundary_count", "n": 2}, turn_id=turn_id)
    check("log_event 自动补 session_id", rec.get("session_id") == session, str(rec.get("session_id")))
    check("log_event 自动补 owner", rec.get("owner") == "local", str(rec.get("owner")))

    # 显式传 None 也要被补上
    rec2 = trace_log.log_event({"event": "x", "session_id": None}, turn_id=turn_id)
    check("显式 None 也补", rec2.get("session_id") == session, str(rec2.get("session_id")))

    # 2) 一轮完整的事件序列
    trace_log.log_event(
        {
            "event": "turn_start",
            "task": "你说的爱，到底是什么样的？",
            "model": "test-model",
            "history_len": 6,
            "session_id": session,
            "owner": "local",
        },
        turn_id=turn_id,
    )
    trace_log.log_event(
        {"event": "retrieval", "memory_hits": 3, "lore_hits": 0, "recollection_hits": 1},
        turn_id=turn_id,
    )
    stages = [
        {"s": "care_trim", "skip": True, "hit": False, "before": 412, "after": 412, "why": "伤情不是 ambiguous"},
        {"s": "lore_clean", "skip": False, "hit": True, "before": 412, "after": 148, "why": "问来历·删元信息·截 150 字"},
        {"s": "cold_rewrite", "skip": False, "hit": True, "before": 148, "after": 96, "why": "第 2 档·软语气词 ×3"},
    ]
    trace_log.log_event(
        {
            "event": "output_pipeline",
            "mode": "buffer",
            "original_chars": 412,
            "final_chars": 96,
            "hits": ["lore_clean", "cold_rewrite"],
            "stages": stages,
        },
        turn_id=turn_id,
    )

    # 3) 输入指纹
    prompt = (
        "<system>\n你是昔涟，伙伴专属的陪伴者，语气软而暖。\n</system>\n"
        "<fact_attribution>\n事实归属：不要把她的喜好安到伙伴头上。\n</fact_attribution>\n"
        "<partner_facts>\n- 喜欢的颜色：粉\n</partner_facts>\n<her_promises>\n\n</her_promises>\n"
    )
    d = turn_dump.digest(prompt)
    names = [b["name"] for b in d["blocks"]]
    check("digest 认出 4 个块", len(d["blocks"]) == 4, str(names))
    check("digest 认出空块 her_promises", d["empty"] == ["her_promises"], str(d["empty"]))
    check("digest 总字数正确", d["chars"] == len(prompt), f"{d['chars']} vs {len(prompt)}")

    # 4) 抽样开关
    os.environ["XILIAN_TURN_DUMP"] = "0"
    check("mode=0 时 keep=False", turn_dump.should_keep(turn_id) is False)
    check("mode=0 时 force 也不落", turn_dump.maybe_dump(turn_id, force=True) is None)
    os.environ["XILIAN_TURN_DUMP"] = "2"
    check("mode=2 全量落盘", turn_dump.should_keep("anything") is True)
    kept = [t for t in (f"t{i}" for i in range(400)) if turn_dump.should_keep(t) is True]
    check("mode=2 下 400 轮全留", len(kept) == 400)
    os.environ["XILIAN_TURN_DUMP"] = "1"
    rate = sum(1 for i in range(2000) if turn_dump.should_keep(f"turn-{i}"))
    check("mode=1 抽样约 1%", 5 <= rate <= 45, f"2000 轮命中 {rate}")

    # 5) 落盘 + 读回
    path = turn_dump.maybe_dump(
        turn_id,
        prompt=prompt,
        draft="爱不是某个完美的人，就是现在认真说话的你。",
        final="爱是认真看你。",
        stages=stages,
        session_id=session,
        owner="local",
        mode_name="buffer",
        force=True,
    )
    check("强制落盘产生文件", bool(path) and Path(path).is_file(), str(path))
    saved = turn_dump.load(turn_id)
    check("能读回 dump", (saved or {}).get("turn_id") == turn_id)
    check("dump 里带 stages", len((saved or {}).get("stages") or []) == 3)
    check("dump 里带 prompt 指纹", ((saved or {}).get("prompt_digest") or {}).get("chars") == len(prompt))
    check("dump 记了 forced", (saved or {}).get("forced") is True)

    # 6) why.py 拿这两个临时路径跑得通
    env = dict(os.environ)
    env["XILIAN_TRACE"] = str(trace)
    env["XILIAN_TURNS"] = str(turns)
    env["XILIAN_TURN_DUMP"] = "1"
    out = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "why.py"), "--last", "--full"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        cwd=str(ROOT),
    )
    text = (out.stdout or "") + (out.stderr or "")
    check("why.py 退出码 0", out.returncode == 0, text[-300:])
    check("why.py 打出轮次 id", turn_id in text)
    check("why.py 打出检索行", "memory=3" in text)
    check("why.py 标出 hit 的那道", "✓ lore_clean" in text, text[-500:])
    check("why.py 打出三段对照", "原话" in text and "终稿" in text)
    check("why.py 打出 prompt 块", "<system>" in text)

    # 7) 没有 dump 时要给出明确提示
    trace2 = tmp / "trace2.jsonl"
    trace_log.TRACE_PATH = trace2
    other = "20261106-000000-zzzzzz"
    trace_log.log_event({"event": "turn_start", "task": "在吗", "session_id": session}, turn_id=other)
    env["XILIAN_TRACE"] = str(trace2)
    out2 = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "why.py"), "--last"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        cwd=str(ROOT),
    )
    t2 = (out2.stdout or "") + (out2.stderr or "")
    check("无 dump 时提示抽样没命中", "没落盘" in t2 and "XILIAN_TURN_DUMP" in t2, t2[-300:])

    print()
    if failures:
        print(f"FAILED {len(failures)}: {', '.join(failures)}")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
