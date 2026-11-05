"""把她所有的卡片导出成一份可读的 Markdown（给人看，不是给模型看）。

用法：
    python export_cards.py

输出：
    docs/她的卡片总览.md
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

from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "docs" / "她的卡片总览.md"


def read_text(name: str) -> str:
    path = BASE / name
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def split_cards(text: str, prefix: str) -> list[tuple[str, str]]:
    """按 '## ' 切分卡片，返回 [(标题, 正文)]。"""
    cards: list[tuple[str, str]] = []
    title, buf = None, []
    for line in text.splitlines():
        if line.startswith("## "):
            if title is not None:
                cards.append((title, "\n".join(buf).strip()))
            title, buf = line[3:].strip(), []
        elif title is not None:
            buf.append(line)
    if title is not None:
        cards.append((title, "\n".join(buf).strip()))
    return [(f"{title}", body) for title, body in cards if body]


def collection_items(name: str) -> list[tuple[str, str]]:
    try:
        import chromadb

        import config
        from zh_embedding import ZhEmbeddingFunction

        client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
        col = client.get_or_create_collection(name=name, embedding_function=ZhEmbeddingFunction())
        got = col.get(include=["documents"])
        ids = got.get("ids") or []
        docs = got.get("documents") or []
        return [(str(i), str(d or "")) for i, d in zip(ids, docs)]
    except Exception as exc:  # pragma: no cover
        return [("(读取失败)", str(exc))]


def main() -> int:
    parts: list[str] = []
    parts.append("# 昔涟的卡片总览\n")
    parts.append(f"> 导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}")
    parts.append(
        "> 这份文件是**给你看的**：把所有卡片摊开，方便你检查她「记」得对不对。\n"
        "> 改了卡片之后，重新跑 `python export_cards.py` 就会刷新。\n"
    )

    # 1. 主题卡（lore_canon.md）
    canon = split_cards(read_text("lore_canon.md"), "主题卡")
    parts.append(f"\n---\n\n## 一、故事主题卡（{len(canon)} 张）\n")
    for title, body in canon:
        parts.append(f"\n### {title}\n\n{body}\n")

    # 2. 立场卡
    opinions = split_cards(read_text("lore_opinions.md"), "立场卡")
    parts.append(f"\n---\n\n## 二、她的立场卡（{len(opinions)} 张）\n")
    for title, body in opinions:
        parts.append(f"\n### {title}\n\n{body}\n")

    # 3. 原台词
    lines = split_cards(read_text("lore_lines.md"), "台词")
    parts.append(f"\n---\n\n## 三、原台词（{len(lines)} 段场景）\n")
    for title, body in lines:
        parts.append(f"\n### {title}\n\n{body}\n")

    # 4. 回忆卡（向量库）
    recol = collection_items("xilian_recollection")
    parts.append(f"\n---\n\n## 四、回忆卡（{len(recol)} 条，向量库）\n")
    for cid, doc in sorted(recol):
        parts.append(f"\n#### `{cid}`\n\n{doc.strip()}\n")

    # 5. 事实卡（向量库）
    facts = collection_items("xilian_lore")
    parts.append(f"\n---\n\n## 五、事实卡 / 设定碎片（{len(facts)} 条，向量库）\n")
    for cid, doc in sorted(facts):
        parts.append(f"\n#### `{cid}`\n\n{doc.strip()}\n")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(parts), encoding="utf-8")

    size_kb = OUT.stat().st_size / 1024
    total = len(canon) + len(opinions) + len(lines) + len(recol) + len(facts)
    print(f"   已导出：{OUT}")
    print(f"   卡片总数 {total}：主题 {len(canon)} / 立场 {len(opinions)} / 台词 {len(lines)} / 回忆 {len(recol)} / 事实 {len(facts)}")
    print(f"   文件大小：{size_kb:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
