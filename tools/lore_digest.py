"""让她把素材"消化"成自己的记忆。

流程
   lore_inbox/*.md|txt  →  按 `## ` 分节  →  每一节问她两个问题
       ① 回忆卡：第一人称、有画面、她自己的口吻（回答时主要用这个 —— "活"）
       ② 事实卡：要点清单、可核对（回答时兜底 —— "准"）
   → 回忆卡写入 xilian_recollection，事实卡写入 xilian_lore

用法
   python lore_digest.py                 # 全部素材
   python lore_digest.py --limit 3       # 只跑前 3 节（先看效果）
   python lore_digest.py --dry-run       # 只生成不写库，输出到 lore_digest_out.md
   python lore_digest.py --file lore_inbox/xxx.md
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
import hashlib
import json
import re
import time
from pathlib import Path

import config

INBOX = config.BASE_DIR / "lore_inbox"
OUT_PREVIEW = config.BASE_DIR / "lore_digest_out.md"
RECALL_COLLECTION = "xilian_recollection"
FACT_COLLECTION = "xilian_lore"

RECALL_PROMPT = """你是昔涟。下面是一段关于你自己的资料（别人整理的，语气像百科条目）。

请把它变成"你自己记得的样子"，写一张**回忆卡**：

- 用第一人称，自称"人家"，语气温柔、俏皮但知性，句尾偶尔一个 ♪
- 2~5 句，最好有一个具体的画面、动作或感受
- **只写资料里确实有的内容**，不许编造资料没有的事；资料没提到的细节就略过
- 不要写成条目、不要出现"资料显示""根据记载""设定"这类词
- 不要提"游戏""官方""wiki""玩家""角色"
- 你不是在介绍自己，你是在回想

资料：
{section}

只输出这一小段文字，不要任何前缀。"""

FACT_PROMPT = """把下面的资料提炼成事实要点，用于准确回答提问。

要求：
- 每行一条，以"- "开头
- 保留专有名词、数字、地名、人名（如 33550336、PhiLia093、哀丽秘榭）
- 忠实原意，不评论、不扩写、不删关键信息
- 6~12 条

资料：
{section}

只输出要点列表。"""


def split_sections(text: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    title = ""
    lines: list[str] = []

    def flush() -> None:
        body = "\n".join(lines).strip()
        if body and len(body) > 40:
            sections.append((title or "未命名", body))

    seen_heading = False
    for line in text.splitlines():
        if line.startswith("## "):
            flush()
            title = line[3:].strip()
            lines = []
            seen_heading = True
        elif line.startswith("# "):
            continue
        elif line.startswith(">"):
            continue          # 文件头部的说明/引用，不当素材
        elif not seen_heading:
            continue          # 第一个 ## 之前的内容（文件说明）跳过
        else:
            lines.append(line)
    flush()
    return sections


def _client_call(prompt: str) -> str:
    """调模型（关思考），失败返回空串。"""
    try:
        from simple_agent.agent import MODEL, client

        if client is None:
            return ""
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.85,
            max_tokens=800,
            extra_body={"thinking": {"type": "disabled"}},
        )
        raw = (resp.choices[0].message.content or "") if getattr(resp, "choices", None) else ""
        try:
            from text_utils import strip_thinking

            raw = strip_thinking(str(raw))
        except Exception:
            pass
        return str(raw or "").strip()
    except Exception as exc:
        print(f"      模型调用失败：{type(exc).__name__} {str(exc)[:80]}")
        return ""


def digest_section(title: str, body: str) -> tuple[str, str]:
    recall = _client_call(RECALL_PROMPT.format(section=f"【{title}】\n{body}"))
    fact = _client_call(FACT_PROMPT.format(section=f"【{title}】\n{body}"))
    # 清理：去掉可能的引号包裹与标题行
    recall = recall.strip().strip('"').strip("「」").strip()
    recall = re.sub(r"^(回忆卡|昔涟)[:：]\s*", "", recall)
    return recall, fact


def upsert(collection_name: str, items: list[tuple[str, str, str]]) -> int:
    """items: [(id_key, text, source_title)]"""
    import chromadb

    from zh_embedding import ZhEmbeddingFunction

    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    col = client.get_or_create_collection(name=collection_name, embedding_function=ZhEmbeddingFunction())
    ids, docs, metas = [], [], []
    for key, text, source in items:
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
        ids.append(f"{key}_{digest}")
        docs.append(text)
        metas.append({"type": collection_name, "source": source})
    if not ids:
        return 0
    col.upsert(ids=ids, documents=docs, metadatas=metas)
    return len(ids)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 节")
    ap.add_argument("--dry-run", action="store_true", help="只生成不写库")
    ap.add_argument("--file", default="", help="只处理指定素材文件")
    args = ap.parse_args()

    if args.file:
        files = [Path(args.file)]
    else:
        files = sorted([*INBOX.glob("*.md"), *INBOX.glob("*.txt")])
    if not files:
        print(f"   {INBOX} 里没有素材（放 .md 或 .txt 进去）")
        return 1

    all_sections: list[tuple[str, str, str]] = []   # (来源文件, 标题, 正文)
    for path in files:
        text = config.read_text(path, "")
        sections = split_sections(text)
        print(f"   {path.name}: {len(sections)} 节")
        for title, body in sections:
            all_sections.append((path.name, title, body))

    if args.limit:
        all_sections = all_sections[: args.limit]
    print(f"   共处理 {len(all_sections)} 节\n")

    recalls: list[tuple[str, str, str]] = []
    facts: list[tuple[str, str, str]] = []
    preview: list[str] = []

    for index, (source, title, body) in enumerate(all_sections, 1):
        t0 = time.time()
        recall, fact = digest_section(title, body)
        ok_r = "✅" if recall else "❌"
        ok_f = "✅" if fact else "❌"
        print(f"   [{index}/{len(all_sections)}] {title[:26]:28} 回忆{ok_r} 事实{ok_f} ({time.time() - t0:.0f}s)")
        if recall:
            recalls.append((f"recall_{index}", recall, title))
        if fact:
            facts.append((f"fact_{index}", fact, title))
        preview.append(f"## {title}\n\n**回忆卡**\n\n{recall or '（空）'}\n\n**事实卡**\n\n{fact or '（空）'}\n")

    OUT_PREVIEW.write_text("\n".join(preview), encoding="utf-8")
    print(f"\n   预览已写到 {OUT_PREVIEW.name}")

    if args.dry_run:
        print("   dry-run：没有写库")
        return 0

    n_recall = upsert(RECALL_COLLECTION, recalls)
    n_fact = upsert(FACT_COLLECTION, facts)
    print(f"   入库：回忆卡 {n_recall} 条 → {RECALL_COLLECTION}；事实卡 {n_fact} 条 → {FACT_COLLECTION}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
