"""盘点项目：目录、文件、模块docstring、关键函数，输出清单供写文档用。"""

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

import ast
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "docs" / "_inventory.md"

SKIP_DIRS = {
    "app_window_profile", "_backups", ".git", "__pycache__", "dist", ".venv",
    "node_modules", "chroma_db", "voice_ref", "deploy", "assets_src",
}

# 重要的模块（要讲代码）
KEY_MODULES = [
    "app.py", "config.py", "context_builder.py", "memory_rag.py", "session_store.py",
    "simple_agent/agent.py", "companion.py", "her_life.py", "her_day.py", "diary.py",
    "curiosity.py", "intents.py", "self_memory.py", "json_store.py", "inject_dedupe.py",
    "safety.py", "boundary.py", "guest_mode.py", "lyrics.py", "lyric_guard.py",
    "promise_limit.py", "text_utils.py", "ui_styles.py", "trace_log.py", "summary_manager.py",
    "bookshelf.py", "journal.py", "callback.py", "media.py", "image_prep.py", "image_ocr.py",
    "web_read.py", "web_search.py", "file_reader.py", "qq_bridge.py", "tts_local.py",
    "voice_server.py", "zh_embedding.py", "st_compat.py", "timeline.py", "fortune.py",
    "focus.py", "proactive.py", "reporter.py", "lore_digest.py", "reading_eval.py" if False else "reporter.py",
]


def dir_size(path: Path) -> tuple[int, int]:
    files = 0
    size = 0
    for p in path.rglob("*"):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.is_file():
            files += 1
            size += p.stat().st_size
    return files, size


def py_summary(path: Path) -> tuple[int, str, list[str]]:
    """返回 (行数, 模块一句话, 顶层定义列表)。"""
    try:
        src = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return 0, "", []
    lines = src.count("\n") + 1
    summary = ""
    defs: list[str] = []
    try:
        tree = ast.parse(src)
        doc = ast.get_docstring(tree) or ""
        summary = doc.strip().splitlines()[0] if doc.strip() else ""
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defs.append(f"{node.name}()")
            elif isinstance(node, ast.ClassDef):
                defs.append(f"class {node.name}")
    except Exception:
        pass
    return lines, summary, defs[:14]


def main() -> int:
    out: list[str] = []
    out.append("# 项目盘点（自动生成，供写文档用）\n")

    out.append("## 一、顶层目录\n")
    out.append("| 目录 | 文件数 | 大小 |")
    out.append("|---|---|---|")
    for d in sorted(BASE.iterdir()):
        if not d.is_dir() or d.name in SKIP_DIRS:
            continue
        files, size = dir_size(d)
        out.append(f"| {d.name}/ | {files} | {size / 1024 / 1024:.1f} MB |")

    out.append("\n## 二、顶层文件\n")
    out.append("| 文件 | 大小 | 说明 |")
    out.append("|---|---|---|")
    for f in sorted(BASE.iterdir()):
        if not f.is_file() or f.name.startswith("."):
            continue
        size = f.stat().st_size
        note = ""
        if f.suffix == ".py":
            _, summary, _ = py_summary(f)
            note = summary
        elif f.suffix in {".md", ".txt"}:
            try:
                first = f.read_text(encoding="utf-8", errors="ignore").strip().splitlines()
                note = next((ln.strip("# ").strip() for ln in first if ln.strip()), "")[:60]
            except Exception:
                note = ""
        out.append(f"| {f.name} | {size / 1024:.0f} KB | {note} |")

    out.append("\n## 三、关键模块细节\n")
    for rel in KEY_MODULES:
        p = BASE / rel
        if not p.is_file():
            continue
        lines, summary, defs = py_summary(p)
        out.append(f"### {rel}  （{lines} 行）")
        out.append(f"- 一句话：{summary or '（无 docstring）'}")
        if defs:
            out.append(f"- 顶层定义：{', '.join(defs)}")
        out.append("")

    out.append("\n## 四、simple_agent 内部\n")
    for p in sorted((BASE / "simple_agent").glob("*.py")):
        lines, summary, defs = py_summary(p)
        out.append(f"### simple_agent/{p.name}  （{lines} 行）")
        out.append(f"- 一句话：{summary or '（无 docstring）'}")
        if defs:
            out.append(f"- 顶层定义：{', '.join(defs[:12])}")
        out.append("")

    out.append("\n## 五、launcher 内部\n")
    for p in sorted((BASE / "launcher").glob("*")):
        if p.suffix in {".py", ".pyw"}:
            lines, summary, defs = py_summary(p)
            out.append(f"### launcher/{p.name}  （{lines} 行）")
            out.append(f"- 一句话：{summary or '（无 docstring）'}")
            out.append("")

    OUT.write_text("\n".join(out), encoding="utf-8")
    print("SAVED", OUT, len(out), "lines")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
