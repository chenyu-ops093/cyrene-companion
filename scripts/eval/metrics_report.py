"""离线体检：从 sessions.db 算几个**不需要模型判分**的指标。

为什么要有这个
- 现有的 principles_eval / lore_eval 都是"单轮问答 + 判分"，通过率已经 100%，
  再跑也测不出新东西；
- 但"她像不像活的"这类问题，其实是可统计的：重复率、主动提起率、长度分布。
  这些都不花钱、不用人判、可重复跑。

用法
    python metrics_report.py                 # 默认读 sessions.db
    python metrics_report.py 别的.db

输出
    控制台一份报告（纯统计，不调模型、不写文件）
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

import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

STICKER_RE = re.compile(r"\[[a-zA-Z_]{2,20}\]")
RECALL_WORDS = ("上次", "之前", "那天", "你说过", "你说的", "你跟我说过", "记得你说")


def normalize(text: str) -> str:
    text = STICKER_RE.sub("", text or "")
    text = re.sub(r"[\s\u3000]+", "", text)
    text = re.sub(r"[，。！？、；：「」『』（）()~～♪…·,.!?;:\"'`*—\-]", "", text)
    return text.lower()


def shingles(text: str, n: int = 2) -> set[str]:
    return {text[i : i + n] for i in range(max(0, len(text) - n + 1))} if len(text) >= n else set()


def pct(n: int, total: int) -> float:
    return (n * 100.0 / total) if total else 0.0


def quantile(values: list[int], q: float) -> int:
    if not values:
        return 0
    vals = sorted(values)
    idx = min(len(vals) - 1, max(0, int(round(q * (len(vals) - 1)))))
    return vals[idx]


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "sessions.db")
    if not path.is_file():
        print(f"找不到数据库：{path}")
        return 1

    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row

    rows = con.execute(
        "SELECT id, session_id, role, content, created_at FROM messages ORDER BY id ASC"
    ).fetchall()
    if not rows:
        print("库里没有消息")
        return 0

    assistant = [r for r in rows if r["role"] == "assistant" and (r["content"] or "").strip()]
    user = [r for r in rows if r["role"] == "user" and (r["content"] or "").strip()]
    sessions = defaultdict(int)
    for r in rows:
        sessions[r["session_id"]] += 1

    print("=" * 62)
    print("昔涟 · 离线体检报告")
    print("=" * 62)
    print(f"数据库      : {path}")
    print(f"时间范围    : {rows[0]['created_at']}  →  {rows[-1]['created_at']}")
    print(f"会话数      : {len(sessions)}")
    print(f"消息总数    : {len(rows)}（用户 {len(user)} / 她 {len(assistant)}）")

    # ---------- 1. 长度分布 ----------
    lens = [len(r["content"].strip()) for r in assistant]
    over50 = sum(1 for x in lens if x > 50)
    over100 = sum(1 for x in lens if x > 100)
    over200 = sum(1 for x in lens if x > 200)
    print("\n【1】她的回复长度")
    print(f"  中位数 {quantile(lens, 0.5)} 字 ｜ 均值 {sum(lens) // max(1, len(lens))} 字"
          f" ｜ p90 {quantile(lens, 0.9)} 字 ｜ 最长 {max(lens)} 字")
    print(f"  >50 字: {over50} 条（{pct(over50, len(lens)):.1f}%）  "
          f">100 字: {over100} 条（{pct(over100, len(lens)):.1f}%）  "
          f">200 字: {over200} 条（{pct(over200, len(lens)):.1f}%）")
    print("  （卡里写的是「1~2 句、≤50 字」——上面这个比例就是它守住的真实程度）")

    # ---------- 2. 表情与 ♪ ----------
    with_sticker = sum(1 for r in assistant if STICKER_RE.search(r["content"] or ""))
    with_note = sum(1 for r in assistant if "♪" in (r["content"] or ""))
    print("\n【2】表情暗号与 ♪")
    print(f"  带表情暗号: {with_sticker} 条（{pct(with_sticker, len(assistant)):.1f}%）")
    print(f"  带 ♪      : {with_note} 条（{pct(with_note, len(assistant)):.1f}%）")

    # ---------- 3. 主动提起过去 ----------
    recall = sum(1 for r in assistant if any(w in (r["content"] or "") for w in RECALL_WORDS))
    print("\n【3】她主动提起过去")
    print(f"  含「上次/之前/那天/你说过…」: {recall} 条"
          f"（{pct(recall, len(assistant)):.1f}%，约每 {max(1, len(assistant) // max(1, recall))} 条一次）")

    # ---------- 4. 重复率 ----------
    normed = [(r["id"], normalize(r["content"])) for r in assistant]
    normed = [(i, t) for i, t in normed if len(t) >= 8]
    exact = Counter(t for _, t in normed)
    dup_exact = [(t, c) for t, c in exact.most_common(8) if c > 1]

    # 近似重复：先用 4-gram 倒排找候选，再算 2-gram Jaccard
    index: dict[str, list[int]] = defaultdict(list)
    grams4 = [shingles(t, 4) for _, t in normed]
    for pos, gs in enumerate(grams4):
        for g in gs:
            index[g].append(pos)

    pairs: list[tuple[float, int, int]] = []
    seen_pairs: set[tuple[int, int]] = set()
    for pos, gs in enumerate(grams4):
        cand: set[int] = set()
        for g in gs:
            bucket = index[g]
            if 1 < len(bucket) <= 60:      # 跳过超高频片段，避免组合爆炸
                cand.update(bucket)
        cand.discard(pos)
        for other in cand:
            key = (min(pos, other), max(pos, other))
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            a, b = normed[pos][1], normed[other][1]
            sa, sb = shingles(a, 2), shingles(b, 2)
            if not sa or not sb:
                continue
            jac = len(sa & sb) / len(sa | sb)
            if jac >= 0.55:
                pairs.append((jac, key[0], key[1]))

    pairs.sort(reverse=True)
    print("\n【4】重复程度")
    print(f"  完全相同的回复: {sum(c for _, c in dup_exact)} 条（{len(dup_exact)} 种）")
    for text, count in dup_exact[:3]:
        print(f"    ×{count}  {text[:38]}")
    print(f"  高相似（2-gram Jaccard ≥0.55）的回复对: {len(pairs)} 对")
    for jac, i, j in pairs[:5]:
        print(f"    {jac:.2f}  「{normed[i][1][:26]}」≈「{normed[j][1][:26]}」")

    # ---------- 5. 会话规模 ----------
    sizes = sorted(sessions.values(), reverse=True)
    print("\n【5】会话规模")
    print(f"  最大的 5 个会话消息数: {sizes[:5]}")
    print(f"  只有 1~2 条消息的会话: {sum(1 for v in sizes if v <= 2)} 个")

    con.close()
    print("\n说明：这些是**客观统计**，不判断好坏。用来做「改之前 / 改之后」的对比基线。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
