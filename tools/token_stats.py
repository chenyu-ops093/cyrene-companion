"""看她的 token 花在哪：按会话 / 按天 / 按环节。

用法
    python token_stats.py               # 最近 7 天，按会话汇总
    python token_stats.py --days 30
    python token_stats.py --detail       # 再按事件类型拆（决策/润色/思考）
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
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

TRACE = Path(__file__).resolve().parents[1] / "trace.jsonl"

# MiniMax-M3（≤512k 输入，五折后）单位：元/百万 tokens
IN_PRICE = 2.10
OUT_PRICE = 8.40
CACHE_PRICE = 0.42
OUTPUT_RATIO = 0.15   # 按经验：输出约占 15%


def load(days: int) -> list[dict]:
    if not TRACE.is_file():
        return []
    cutoff = (datetime.now() - timedelta(days=days)).isoformat()
    out = []
    for ln in TRACE.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            e = json.loads(ln)
        except Exception:
            continue
        ts = str(e.get("timestamp") or "")
        if ts and ts < cutoff:
            continue
        out.append(e)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--detail", action="store_true")
    args = ap.parse_args()

    rows = load(args.days)
    if not rows:
        print("   这段时间没有 trace")
        return 0

    by_session: dict[str, int] = defaultdict(int)
    by_day: dict[str, int] = defaultdict(int)
    calls: Counter = Counter()
    turns: set[str] = set()

    for e in rows:
        tok = e.get("actual_tokens")
        tok = int(tok) if isinstance(tok, (int, float)) else 0
        sid = str(e.get("session_id") or "-")
        ts = str(e.get("timestamp") or "")[:10]
        if tok:
            by_session[sid] += tok
            if ts:
                by_day[ts] += tok
        if "decision" in e:
            calls["决策"] += 1
        ev = e.get("event")
        if ev == "polish_done":
            calls["润色"] += 1
        elif ev == "self_think":
            calls["思考门"] += 1
        elif ev == "retrieval":
            calls["检索"] += 1
        if e.get("turn_id"):
            turns.add(e["turn_id"])

    total = sum(by_session.values())
    print(f"   最近 {args.days} 天：{len(turns)} 轮 · 约 {total/10000:.1f} 万 tokens")
    if turns:
        print(f"   平均每轮 {total/max(1,len(turns)):.0f} tokens")
    print()
    print("   调用次数：", dict(calls))
    print()
    print("   最费 token 的会话：")
    for sid, tok in sorted(by_session.items(), key=lambda x: -x[1])[:8]:
        tag = "我的测试" if sid in ("qa-check", "greet-check", "lore-eval") or sid.startswith("dbg") else ""
        print(f"     {tok/10000:>7.1f} 万  {sid[:36]:<36} {tag}")
    # 花钱估算
    inp = total * (1 - OUTPUT_RATIO)
    out = total * OUTPUT_RATIO
    money = inp / 1e6 * IN_PRICE + out / 1e6 * OUT_PRICE
    print()
    print(f"   按 MiniMax-M3 五折价估算：约 ¥{money:.2f}（{inp/1e4:.0f} 万输入 + {out/1e4:.0f} 万输出）")
    if turns:
        print(f"   每轮约 ¥{money/max(1,len(turns)):.3f}")

    if by_day:
        print()
        print("   按天：")
        for d, tok in sorted(by_day.items())[-7:]:
            print(f"     {d}  {tok/10000:>6.1f} 万")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
