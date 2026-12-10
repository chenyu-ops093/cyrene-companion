"""看/审记忆候选：模型提的东西在这里过一遍，通过的才进向量库。

用法
    python tools/memory_review.py                 # 列待审
    python tools/memory_review.py --owner local   # 指定 owner
    python tools/memory_review.py --approve 12
    python tools/memory_review.py --reject 12
    python tools/memory_review.py --all-approve   # 全部通过（只建议显式来源）
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
while BASE != BASE.parent and not (BASE / "config.py").exists():
    BASE = BASE.parent
sys.path.insert(0, str(BASE))

import memory_candidates as mc  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--owner", default="local")
    ap.add_argument("--approve", type=int)
    ap.add_argument("--reject", type=int)
    ap.add_argument("--all-approve", action="store_true")
    args = ap.parse_args()

    if args.approve:
        ok = mc.approve(args.approve)
        print(f"   #{args.approve} → {'已入库' if ok else '未通过（推断来源或写入失败）'}")
        return 0
    if args.reject:
        ok = mc.reject(args.reject)
        print(f"   #{args.reject} → {'已丢弃' if ok else '没找到'}")
        return 0

    items = mc.pending_list(args.owner)
    print(f"   待审 {len(items)} 条（owner={args.owner}）")
    for it in items:
        flag = "⚠️推断" if it["source"] == "user_inferred" else "  "
        print(f"   #{it['id']:>3} {flag} {it['source']:18s} conf={it['confidence']:.2f} "
              f"imp={it['importance']} | {it['content'][:44]}")
    if args.all_approve:
        n = 0
        for it in items:
            if it["source"] != "user_inferred" and mc.approve(it["id"]):
                n += 1
        print(f"   批量通过 {n} 条（推断类会跳过）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
