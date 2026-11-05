"""把「故事里的昔涟」灌进向量库（按主题卡切片，可重复运行）。

设计
- 源文件：`lore_canon.md`（主题卡，每张卡以 `## ` 标题开头）
- 切片：**按 `## ` 主题**切，而不是按段落/句子 —— 一次检索命中一整张卡，她讲得出完整故事
- 每个切片前面带上主题名，便于检索命中
- 旧的单句碎片（lore_0 …）会被清掉，避免和主题卡重复
- `lore_self.txt`（她"为什么在这里"）**不入库**：它不进检索，只在 context 里固定注入一小段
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

import hashlib
import re

import config


def split_cards(text: str) -> list[tuple[str, str]]:
    """按 `## ` 标题切主题卡，返回 [(标题, 正文)]。"""
    cards: list[tuple[str, str]] = []
    current_title = ""
    current_lines: list[str] = []

    def flush() -> None:
        body = "\n".join(current_lines).strip()
        if current_title and body:
            cards.append((current_title, body))

    for line in text.splitlines():
        if line.startswith("## "):
            flush()
            current_title = line[3:].strip()
            current_lines = []
        elif line.startswith("# "):
            # 文件大标题，跳过
            continue
        else:
            current_lines.append(line)
    flush()
    return cards


def ingest_lore(verbose: bool = True) -> int:
    import chromadb

    source = config.BASE_DIR / "lore_canon.md"
    content = config.read_text(source, "")
    if not content.strip():
        if verbose:
            print(f"❌ 没有读到 {source.name}")
        return 0

    cards = split_cards(content)
    if not cards:
        if verbose:
            print("❌ lore_canon.md 里没有 `## ` 主题卡")
        return 0

    try:
        from zh_embedding import ZhEmbeddingFunction

        client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
        collection = client.get_or_create_collection(
            name="xilian_lore", embedding_function=ZhEmbeddingFunction()
        )
    except Exception as exc:
        if verbose:
            print(f"❌ 打开向量库失败：{exc}")
        return 0

    # 清掉旧的单句碎片（lore_0/lore_1/…），只保留主题卡
    try:
        existing = collection.get()
        old_ids = [i for i in existing.get("ids", []) if str(i).startswith("lore_")]
        if old_ids:
            collection.delete(ids=old_ids)
            if verbose:
                print(f"   清掉旧碎片 {len(old_ids)} 条")
    except Exception:
        pass

    documents: list[str] = []
    ids: list[str] = []
    metadatas: list[dict] = []
    for title, body in cards:
        # 主题名放在正文前面，检索时更容易命中
        doc = f"【{title}】\n{body}"
        digest = hashlib.sha1(f"{title}|{body}".encode("utf-8")).hexdigest()[:12]
        documents.append(doc)
        ids.append(f"card_{digest}")
        metadatas.append({"type": "lore", "topic": title})

    # 对账：删掉那些源文件里已经没有的旧卡（保证删卡也生效）
    try:
        existing_ids = set(collection.get().get("ids", []))
        stale = [i for i in existing_ids if str(i).startswith("card_") and i not in set(ids)]
        if stale:
            collection.delete(ids=stale)
            if verbose:
                print(f"   删掉已移除的旧卡 {len(stale)} 张")
    except Exception:
        pass

    try:
        collection.upsert(documents=documents, ids=ids, metadatas=metadatas)
    except Exception as exc:
        if verbose:
            print(f"❌ 写入失败：{exc}")
        return 0

    if verbose:
        print(f"✅ 存入 {len(documents)} 张主题卡（当前共 {collection.count()} 条）")
        for title, body in cards:
            print(f"   · {title}（{len(body)} 字）")
    return len(documents)


if __name__ == "__main__":
    ingest_lore()
