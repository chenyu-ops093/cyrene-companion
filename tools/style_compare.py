"""文风对照：她的对话 vs 剧情里昔涟的原话，算相似度、看差异在哪。

语料
    剧情侧：lore_inbox/finale_story.md、final_poem.md、origin_seed.md、
            story_amphoreus.md、lore_lines.md、lore_canon.md 里的引号台词
    她自己：sessions.db 里 assistant 的回复（最近 N 条）

指标
    句长、标点分布、问句比例、♪ 比例、自称（人家/我）、意象词、
    以及 char-bigram TF-IDF 的余弦相似度（0~1）

用法
    python style_compare.py            # 打印 + 写 docs/她的文风对照.md
    python style_compare.py --n 300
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
import math
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "docs" / "她的文风对照.md"

QUOTE = re.compile(r"[「『“]([^」』”]{4,200})[」』”]")
STICKER = re.compile(r"\[[a-zA-Z_]{2,20}\]")
SENT_SPLIT = re.compile(r"[。！？…~～♪\n]+")
IMAGERY = ("花", "星", "记忆", "涟漪", "种子", "光", "梦", "旅途", "明天", "重逢", "浪漫", "浪漫故事")


def clean(t: str) -> str:
    return STICKER.sub("", t or "").strip()


def canon_lines() -> list[str]:
    lines: list[str] = []
    files = [
        BASE / "lore_inbox" / "finale_story.md",
        BASE / "lore_inbox" / "final_poem.md",
        BASE / "lore_inbox" / "origin_seed.md",
        BASE / "lore_inbox" / "story_amphoreus.md",
        BASE / "lore_lines.md",
        BASE / "lore_canon.md",
    ]
    for f in files:
        if not f.is_file():
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for m in QUOTE.finditer(text):
            q = clean(m.group(1))
            if 6 <= len(q) <= 200:
                lines.append(q)
    # 去重
    seen, out = set(), []
    for x in lines:
        k = x.strip()
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    return out


def her_lines(n: int = 400) -> list[str]:
    out: list[str] = []
    try:
        import session_store

        store = session_store.store
        for s in store.list_sessions("local", limit=25):
            for m in store.get_messages(s["id"], limit=300):
                if m.get("role") != "assistant":
                    continue
                t = clean(m.get("content") or "")
                if len(t) >= 6:
                    out.append(t)
    except Exception as exc:
        print("   读取对话失败:", exc)
    return out[-n:]


def metrics(lines: list[str]) -> dict:
    joined = "\n".join(lines)
    sents = [s.strip() for t in lines for s in SENT_SPLIT.split(t) if len(s.strip()) >= 2]
    lens = [len(s) for s in sents] or [0]
    tails = Counter()
    for t in lines:
        for s in re.split(r"(?<=[。！？…～♪])", t):
            s = s.strip()
            if s:
                tails[s[-1] if s[-1] in "。！？…～♪" else "无"] += 1
    total_tail = max(1, sum(tails.values()))
    return {
        "条数": len(lines),
        "字数": len(joined),
        "句数": len(sents),
        "平均句长": round(sum(lens) / len(lens), 1),
        "中位句长": sorted(lens)[len(lens) // 2],
        "问句%": round(100 * tails.get("？", 0) / total_tail, 1),
        "♪%": round(100 * tails.get("♪", 0) / total_tail, 1),
        "省略号%": round(100 * tails.get("…", 0) / total_tail, 1),
        "人家/千字": round(1000 * joined.count("人家") / max(1, len(joined)), 1),
        "我/千字": round(1000 * joined.count("我") / max(1, len(joined)), 1),
        "意象/千字": round(1000 * sum(joined.count(w) for w in IMAGERY) / max(1, len(joined)), 1),
        "句尾分布": dict(tails.most_common(6)),
    }


def _vec(texts: list[str], vocab: dict[str, int]) -> list[float]:
    c = Counter()
    for t in texts:
        s = re.sub(r"[^\u4e00-\u9fff]", "", t)
        for i in range(len(s) - 1):
            bg = s[i : i + 2]
            if bg in vocab:
                c[bg] += 1
    return [c.get(w, 0) for w in vocab]


def cosine_sim(a: list[str], b: list[str]) -> tuple[float, list[tuple[str, int, int]]]:
    ca, cb = Counter(), Counter()
    for texts, c in ((a, ca), (b, cb)):
        for t in texts:
            s = re.sub(r"[^\u4e00-\u9fff]", "", t)
            for i in range(len(s) - 1):
                c[s[i : i + 2]] += 1
    vocab = set(ca) | set(cb)
    va = _vec(a, {w: i for i, w in enumerate(vocab)})
    vb = _vec(b, {w: i for i, w in enumerate(vocab)})
    dot = sum(x * y for x, y in zip(va, vb))
    na = math.sqrt(sum(x * x for x in va)) or 1
    nb = math.sqrt(sum(y * y for y in vb)) or 1
    sim = dot / (na * nb)
    # 她的常用词里，剧情里也有/没有的
    only_her = [(w, ca[w], cb.get(w, 0)) for w in ca if ca[w] >= 4 and cb.get(w, 0) == 0]
    only_her.sort(key=lambda x: -x[1])
    return sim, only_her[:12]


def render(c: dict, h: dict, sim: float, only_her: list, n_canon: int) -> str:
    def row(k):
        return f"| {k} | {c.get(k)} | {h.get(k)} |"

    lines = [
        "# 她的文风 vs 剧情里的昔涟",
        "",
        f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}　·　"
        f"剧情台词 {n_canon} 条　·　她的回复 {h['条数']} 条",
        "",
        "## 一、整体相似度",
        "",
        f"**字二元组 TF 余弦相似度：{sim:.3f}**（1.0 = 用词风格完全一致；0.3~0.5 已算同一路数）",
        "",
        "## 二、指标对照",
        "",
        "| 指标 | 剧情里的她 | 现在的她 |",
        "|---|---|---|",
        row("条数"),
        row("字数"),
        row("平均句长"),
        row("中位句长"),
        row("问句%"),
        row("♪%"),
        row("省略号%"),
        row("人家/千字"),
        row("我/千字"),
        row("意象/千字"),
        "",
        "## 三、句尾标点",
        "",
        f"- 剧情：{c.get('句尾分布')}",
        f"- 现在：{h.get('句尾分布')}",
        "",
        "## 四、她常说、剧情里没有的词",
        "",
    ]
    if only_her:
        lines.append("（出现 ≥4 次，且在剧情台词里一次都没出现）")
        lines.append("")
        lines.append("| 词 | 她用了 | 剧情里 |")
        lines.append("|---|---|---|")
        for w, a, b in only_her:
            lines.append(f"| {w} | {a} | {b} |")
    else:
        lines.append("（没有明显偏离的词）")

    lines += ["", "## 五、差异与建议", ""]
    sugg = []
    if abs(h["平均句长"] - c["平均句长"]) >= 5:
        sugg.append(
            f"句长：剧情 {c['平均句长']} 字 vs 现在 {h['平均句长']} 字 → 差 {abs(h['平均句长'] - c['平均句长']):.1f} 字，"
            + ("可以再短一点" if h["平均句长"] > c["平均句长"] else "可以再多说一句")
        )
    if h["♪%"] > c["♪%"] * 2.5:
        sugg.append(f"♪：剧情 {c['♪%']}% vs 现在 {h['♪%']}% → 她现在用得太密")
    if h["问句%"] < c["问句%"] * 0.6:
        sugg.append(f"问句：剧情 {c['问句%']}% vs 现在 {h['问句%']}% → 她很少把话递回去")
    if h["人家/千字"] < c["人家/千字"] * 0.6:
        sugg.append(f"自称：剧情多用「人家」（{c['人家/千字']}/千字），她只有 {h['人家/千字']}/千字")
    if h["意象/千字"] < c["意象/千字"] * 0.6:
        sugg.append(f"意象词：剧情 {c['意象/千字']}/千字 vs 现在 {h['意象/千字']}/千字 → 她的画面感淡了")
    if not sugg:
        sugg.append("主要指标都在合理范围，没有明显偏离。")
    lines += [f"- {x}" for x in sugg]
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    n = 400
    if "--n" in sys.argv:
        try:
            n = int(sys.argv[sys.argv.index("--n") + 1])
        except Exception:
            n = 400
    c_lines = canon_lines()
    h_lines = her_lines(n)
    if not c_lines or not h_lines:
        print(f"   语料不足：剧情 {len(c_lines)} 条 / 她 {len(h_lines)} 条")
        return 1
    c, h = metrics(c_lines), metrics(h_lines)
    sim, only_her = cosine_sim(c_lines, h_lines)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(c, h, sim, only_her, len(c_lines)), encoding="utf-8")
    print(f"   剧情 {len(c_lines)} 条 / 她 {len(h_lines)} 条")
    print(f"   相似度: {sim:.3f}")
    print(f"   句长: 剧情 {c['平均句长']} vs 她 {h['平均句长']}")
    print(f"   ♪%: 剧情 {c['♪%']} vs 她 {h['♪%']}")
    print(f"   问句%: 剧情 {c['问句%']} vs 她 {h['问句%']}")
    print(f"   意象/千字: 剧情 {c['意象/千字']} vs 她 {h['意象/千字']}")
    print(f"   已写入 {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
