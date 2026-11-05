"""统计"她的语感画像"：用现有语料算出口癖、句长、标点、♪ 频率。

语料来源（都是现成的）
    1. 对话记录里"她"的回复（sessions.db, role=assistant）
    2. 台词卡 xilian_lines（场景台词）
    3. 她的读书笔记（books_index.json 的 note）
    4. 她分享文章时说的话（curiosity_items.json 的 message）

输出
    docs/她的语感画像.md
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
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "docs" / "她的语感画像.md"

SENT_SPLIT = re.compile(r"[。！？…~～♪\n]+")
STICKER = re.compile(r"\[[a-zA-Z_]{2,20}\]")


def clean(text: str) -> str:
    return STICKER.sub("", text or "").strip()


def collect() -> list[dict]:
    """返回 [{"text": ..., "source": ...}]"""
    rows: list[dict] = []

    # 1) 对话记录
    try:
        import session_store

        store = session_store.store
        for s in store.list_sessions("local", limit=20):
            for m in store.get_messages(s["id"], limit=400):
                if m.get("role") != "assistant":
                    continue
                t = clean(m.get("content") or "")
                if len(t) >= 4:
                    rows.append({"text": t, "source": "对话"})
    except Exception as exc:
        print("   对话读取失败:", exc)

    # 2) 台词卡
    try:
        import chromadb

        import config
        from zh_embedding import ZhEmbeddingFunction

        c = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
        col = c.get_collection("xilian_lines", embedding_function=ZhEmbeddingFunction())
        got = col.get(include=["documents"])
        for d in got.get("documents") or []:
            t = clean(str(d or ""))
            if len(t) >= 4:
                rows.append({"text": t, "source": "台词卡"})
    except Exception as exc:
        print("   台词卡读取失败:", exc)

    # 3) 读书笔记
    try:
        idx = BASE / "books_index.json"
        if idx.is_file():
            data = json.loads(idx.read_text(encoding="utf-8"))
            for meta in (data.get("books") or {}).values():
                for ch in meta.get("chapters") or []:
                    if ch.get("note"):
                        rows.append({"text": clean(ch["note"]), "source": "读书笔记"})
    except Exception:
        pass

    # 4) 分享语
    try:
        f = BASE / "curiosity_items.json"
        if f.is_file():
            items = json.loads(f.read_text(encoding="utf-8"))
            for it in items if isinstance(items, list) else []:
                msg = clean(it.get("message") or "")
                if msg:
                    rows.append({"text": msg, "source": "分享语"})
    except Exception:
        pass

    return rows


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENT_SPLIT.split(text) if len(s.strip()) >= 2]


def analyze(rows: list[dict]) -> dict:
    texts = [r["text"] for r in rows]
    total_chars = sum(len(t) for t in texts)

    all_sent: list[str] = []
    for t in texts:
        all_sent.extend(sentences(t))
    lens = [len(s) for s in all_sent]

    # 句尾标点
    tail = Counter()
    for t in texts:
        for s in re.split(r"(?<=[。！？…～♪~\n])", t):
            s = s.strip()
            if not s:
                continue
            tail[s[-1] if s[-1] in "。！？…～♪~" else "无"] += 1

    def per_k(text_join: str, word: str) -> float:
        n = text_join.count(word)
        return round(n * 1000 / max(1, len(text_join)), 1)

    joined = "\n".join(texts)
    # 开头两字
    heads = Counter(t.strip()[:2] for t in texts if len(t.strip()) >= 2)

    # 高频 2~3 字词（去掉标点）
    words = Counter()
    for s in all_sent:
        s2 = re.sub(r"[^\u4e00-\u9fff]", "", s)
        for n in (2, 3):
            for i in range(len(s2) - n + 1):
                words[s2[i : i + n]] += 1

    return {
        "样本条数": len(texts),
        "总字数": total_chars,
        "平均消息长度": round(total_chars / max(1, len(texts)), 1),
        "句数": len(all_sent),
        "平均句长": round(sum(lens) / max(1, len(lens)), 1) if lens else 0,
        "中位句长": sorted(lens)[len(lens) // 2] if lens else 0,
        "最长句": max(lens) if lens else 0,
        "句尾标点": tail.most_common(),
        "问句比例%": round(100 * tail.get("？", 0) / max(1, sum(tail.values())), 1),
        "♪比例%": round(100 * tail.get("♪", 0) / max(1, sum(tail.values())), 1),
        "人家每千字": per_k(joined, "人家"),
        "伙伴每千字": per_k(joined, "伙伴"),
        "呀每千字": per_k(joined, "呀"),
        "呢每千字": per_k(joined, "呢"),
        "哦每千字": per_k(joined, "哦"),
        "省略号每千字": per_k(joined, "…"),
        "贴纸代码条数": sum(1 for t in texts if STICKER.search(t)),
        "常见开头": heads.most_common(8),
        "高频词": [(w, c) for w, c in words.most_common(20) if c >= 5][:14],
        "来源分布": Counter(r["source"] for r in rows).most_common(),
    }


def render(st: dict) -> str:
    lines = [
        "# 她的语感画像（v1）",
        "",
        f"> 统计时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}　·　"
        f"语料：{st['样本条数']} 条 / {st['总字数']} 字",
        "> 来源：对话记录 + 台词卡 + 读书笔记 + 分享语（不含游戏原声）",
        "",
        "## 一、整体",
        "",
        "| 指标 | 值 |",
        "|---|---|",
        f"| 样本条数 | {st['样本条数']} |",
        f"| 总字数 | {st['总字数']} |",
        f"| 平均消息长度 | {st['平均消息长度']} 字 |",
        f"| 句数 | {st['句数']} |",
        f"| 平均句长 | **{st['平均句长']} 字** |",
        f"| 中位句长 | {st['中位句长']} 字 |",
        f"| 最长句 | {st['最长句']} 字 |",
        "",
        "## 二、标点与语气",
        "",
        "| 指标 | 值 |",
        "|---|---|",
        f"| 问句比例 | **{st['问句比例%']}%** |",
        f"| ♪ 占比 | **{st['♪比例%']}%** |",
        f"| 句尾标点分布 | {', '.join(f'{k}×{v}' for k, v in st['句尾标点'][:6])} |",
        "",
        "## 三、口癖（每千字出现次数）",
        "",
        "| 词 | 每千字 |",
        "|---|---|",
        f"| 人家 | {st['人家每千字']} |",
        f"| 伙伴 | {st['伙伴每千字']} |",
        f"| 呀 | {st['呀每千字']} |",
        f"| 呢 | {st['呢每千字']} |",
        f"| 哦 | {st['哦每千字']} |",
        f"| … | {st['省略号每千字']} |",
        "",
        "## 四、常见开头 / 高频词",
        "",
        f"- 开头：{', '.join(f'{k}({v})' for k, v in st['常见开头'])}",
        f"- 高频：{', '.join(f'{k}({v})' for k, v in st['高频词'])}",
        "",
        f"- 带贴纸代码的消息：{st['贴纸代码条数']} 条",
        f"- 来源分布：{', '.join(f'{k}×{v}' for k, v in st['来源分布'])}",
        "",
        "## 五、结论与建议",
        "",
    ]
    # 简单规则给出建议
    adv = []
    if st["平均句长"] > 30:
        adv.append(f"平均句长 {st['平均句长']} 字偏长 → 可以多断句，把她说话切短一点")
    elif st["平均句长"] < 14:
        adv.append(f"平均句长 {st['平均句长']} 字偏短 → 偶尔可以让她多说两句")
    if st["♪比例%"] > 8:
        adv.append(f"♪ 占比 {st['♪比例%']}% 偏高（游戏原声通常 2% 以内）→ 收敛到句尾偶尔一个")
    if st["问句比例%"] < 10:
        adv.append(f"问句只有 {st['问句比例%']}% → 她可以多回问一点，更像在聊天")
    if st["人家每千字"] > 40:
        adv.append(f"「人家」每千字 {st['人家每千字']} 次偏多 → 一口气里别出现两三次")
    if not adv:
        adv.append("整体在合理区间，暂时不用改。")
    for a in adv:
        lines.append(f"- {a}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    rows = collect()
    if not rows:
        print("   没有语料")
        return 1
    st = analyze(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(st), encoding="utf-8")
    print(f"   样本 {st['样本条数']} 条 / {st['总字数']} 字")
    print(f"   平均句长 {st['平均句长']} 字 | 问句 {st['问句比例%']}% | ♪ {st['♪比例%']}%")
    print(f"   人家 {st['人家每千字']}/千字 | 伙伴 {st['伙伴每千字']}/千字")
    print(f"   已写入 {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
