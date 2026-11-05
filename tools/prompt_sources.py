"""她脑子里的东西从哪来：每个提示词块的"来源"清单。

用法
    python prompt_sources.py               # 列全部来源（文件 / 表 / 向量库）+ 条数 + 样例
    python prompt_sources.py --prompt 在吗  # 额外打印这一轮真实拼出来的块与字数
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
import sqlite3
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

import config

BASE = Path(__file__).resolve().parents[1]
DB = Path(str(config.SESSION_DB))


def _lines(p: Path) -> int:
    try:
        return len(p.read_text(encoding="utf-8", errors="ignore").splitlines())
    except Exception:
        return 0


def _q(sql: str) -> int:
    try:
        con = sqlite3.connect(str(DB))
        cur = con.cursor()
        cur.execute(sql)
        n = int(cur.fetchone()[0])
        con.close()
        return n
    except Exception:
        return -1


def _sample(sql: str) -> str:
    try:
        con = sqlite3.connect(str(DB))
        cur = con.cursor()
        cur.execute(sql)
        row = cur.fetchone()
        con.close()
        return " | ".join(str(x)[:40] for x in row) if row else ""
    except Exception:
        return ""


def static_rows() -> list[tuple]:
    rows = []
    for name, desc in (
        ("style.md", "语气卡（怎么说话，最高优先级）"),
        ("lore_canon.md", "设定正典（她是谁、来历）"),
        ("lore_opinions.md", "她的立场卡"),
        ("lore_lines.md", "她的台词/口吻例句"),
        ("她的卡片总览.md", "卡片总览（来历/关系）"),
    ):
        p = BASE / name
        if p.is_file():
            rows.append((name, desc, f"{_lines(p)} 行", str(p)))
    # 原则
    for p in sorted(BASE.glob("principles*.md")):
        rows.append((p.name, "原则（碰到这类情境怎么排序）", f"{_lines(p)} 行", str(p)))
    # 动态文件
    for name, desc in (
        ("her_days.json", "她每天的日子（吃了什么/做了什么）"),
        ("partner_life.json", "你最近做过的事"),
        ("books_index.json", "书：章笔记 / 心得 / 观点"),
        ("memory_state.json", "她的自我记忆"),
        ("memory_recall.json", "回访记录（哪些旧事已经提过）"),
        ("promise_usage.json", "承诺被提过几次"),
        ("book_ask.json", "读完想问你的问题"),
    ):
        p = BASE / name
        if p.is_file():
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                n = len(d) if isinstance(d, (list, dict)) else 1
            except Exception:
                n = -1
            rows.append((name, desc, f"{n} 条", str(p)))
    return rows


def db_rows() -> list[tuple]:
    return [
        ("facts 表", "关于你的稳定事实（只认你说过的话）", _q("SELECT COUNT(*) FROM facts WHERE owner='local'"),
         _sample("SELECT key, value FROM facts WHERE owner='local' ORDER BY updated_at DESC")),
        ("favorites 表", "她收着的东西（你说过/她记下的）", _q("SELECT COUNT(*) FROM favorites WHERE owner='local'"),
         _sample("SELECT content FROM favorites WHERE owner='local' ORDER BY id DESC")),
        ("intents 表", "还没做完的事（承诺）", _q("SELECT COUNT(*) FROM intents WHERE owner='local' AND status='open'"),
         _sample("SELECT text FROM intents WHERE owner='local' AND status='open' ORDER BY due_at")),
        ("summaries 表", "长对话压成的中期摘要", _q("SELECT COUNT(*) FROM summaries"),
         _sample("SELECT text FROM summaries ORDER BY id DESC")),
        ("diary 表", "她自己的日记", _q("SELECT COUNT(*) FROM diary"),
         _sample("SELECT text FROM diary ORDER BY rowid DESC")),
        ("sessions/messages 表", "聊天原话（只取最近几轮）",
         _q("SELECT COUNT(*) FROM messages"),
         _sample("SELECT content FROM messages WHERE role='user' ORDER BY id DESC")),
    ]


def chroma_rows() -> list[tuple]:
    out = []
    try:
        from memory_rag import rag

        pairs = [
            ("xilian_memory", rag.collection, "聊天记忆（你们说过的话）"),
            ("xilian_lore", getattr(rag, "lore_collection", None), "设定卡（检索用）"),
            ("xilian_book_notes", getattr(rag, "book_collection", None), "读书笔记（原文摘录）"),
            ("xilian_book_view", getattr(rag, "book_view_collection", None), "她读完一章的看法"),
            ("xilian_reading", getattr(rag, "reading_collection", None), "读过的网页/书评（别人的话）"),
            ("xilian_opinion", getattr(rag, "opinion_collection", None), "她的立场（少数几条）"),
            ("xilian_principle", getattr(rag, "principle_collection", None), "原则（情境排序）"),
            ("xilian_lines", getattr(rag, "lines_collection", None), "台词库（她怎么说话）"),
        ]
        for name, col, desc in pairs:
            try:
                out.append((name, desc, f"{col.count()} 条", "向量库"))
            except Exception:
                out.append((name, desc, "读取失败", "向量库"))
    except Exception as exc:
        out.append(("chroma", f"读不了：{exc}", "-", "-"))
    return out


def prompt_blocks(task: str) -> list[tuple]:
    import re

    import context_builder as cb

    p = cb.ContextBuilder().build(
        task=task, history=[], observations=[], tool_desc="-", session_id="src-probe", owner="local"
    )
    out = []
    for m in re.finditer(r"<([a-z_]+)>(.*?)</\1>", p, re.S):
        name, body = m.group(1), m.group(2)
        out.append((f"<{name}>", f"{len(body)} 字", body.strip()[:60].replace("\n", " ")))
    out.append(("（总计）", f"{len(p)} 字", f"≈ {int(len(p)/1.6)} tokens"))
    return out


def main() -> int:
    print("她的「记忆」都在哪 —— 提示词是这些拼出来的\n")

    print("== 1. 静态人设（手写的文件）==")
    for name, desc, size, path in static_rows():
        print(f"  · {name:<24} {size:>8}  {desc}")

    print("\n== 2. 数据库（随时间长的）==")
    for name, desc, n, sample in db_rows():
        print(f"  · {name:<20} {str(n):>6}  {desc}")
        if sample:
            print(f"      例：{sample}")

    print("\n== 3. 向量库（聊天时才检索）==")
    for name, desc, n, _ in chroma_rows():
        print(f"  · {name:<20} {n:>8}  {desc}")

    if "--prompt" in sys.argv:
        i = sys.argv.index("--prompt")
        task = sys.argv[i + 1] if len(sys.argv) > i + 1 else "在吗"
        print(f"\n== 4. 这一轮真实拼出来的块（{task}）==")
        for name, size, preview in prompt_blocks(task):
            print(f"  · {name:<18} {size:>8}  {preview}")
    else:
        print("\n（加 --prompt \"一句话\" 可以看那一轮真正拼出了哪些块）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
