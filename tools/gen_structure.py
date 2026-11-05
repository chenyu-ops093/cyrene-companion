"""生成 docs/仓库结构.md：根目录每个 .py 的一行说明（取自它自己的 docstring）+ 整理规则。

搬家/新增/删除根目录文件之后，跑一次这个脚本，文档自动跟上：

    python tools/gen_structure.py

它不联网、不改代码，只读文件、只写 docs/仓库结构.md。
"""
from __future__ import annotations

import ast
import os
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {"__pycache__", "node_modules", ".venv", "venv", "dist", "site-packages",
             ".git", "_backups", "recover_210813", "test_sandbox_db", "_analysis",
             "miniprogram", "launcher", "archive", "scripts", "tools", "tests",
             "voice_tools", "deploy", "docs", "api", "simple_agent"}


def modname(rel: str) -> str:
    return rel[:-3] if "/" not in rel else rel[:-3].replace("/", ".")


def scan():
    files = {}
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if fn.endswith(".py"):
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, ROOT).replace("\\", "/")
                try:
                    files[rel] = open(full, encoding="utf-8", errors="replace").read()
                except OSError:
                    continue
    mod2rel = {modname(r): r for r in files}
    tops = {m.split(".")[0] for m in mod2rel}
    importers = defaultdict(set)
    for rel, src in files.items():
        me = modname(rel)
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            for name in names:
                hit = name if name in mod2rel else (name.split(".")[0] if name.split(".")[0] in tops else None)
                if hit and hit != me:
                    importers[hit].add(me)
    return files, importers


def first_doc(src: str) -> str:
    try:
        d = ast.get_docstring(ast.parse(src))
    except SyntaxError:
        return ""
    if not d:
        return ""
    for line in d.splitlines():
        if line.strip():
            return line.strip()[:48]
    return ""


GROUPS = [
    ("入口（会被双击 / 被启动器调用）", {"app.py", "qq_bridge.py", "voice_server.py",
                                        "selfcheck.py", "api_selftest.py", "check.py"}),
    ("配置与存储骨架", {"config.py", "session_store.py", "json_store.py",
                      "text_utils.py", "trace_log.py"}),
    ("记忆与上下文", {"memory_rag.py", "memory_recall.py", "summary_manager.py",
                    "context_builder.py", "zh_embedding.py", "zh_glossary.py"}),
    ("她的人格 / 边界 / 意图", {"boundary.py", "intents.py", "safety.py", "stream_guard.py",
                          "lyric_guard.py", "lyrics.py", "care_tier.py", "topic_mute.py",
                          "guest_mode.py"}),
    ("她的生活与情绪", {"companion.py", "her_day.py", "her_life.py", "her_wants.py",
                   "partner_life.py", "curiosity.py", "diary.py", "journal.py", "spine.py",
                   "focus.py", "fortune.py", "proactive.py", "promise_cleanup.py",
                   "promise_dedupe.py", "promise_limit.py", "inject_dedupe.py",
                   "want_sweep.py", "callback.py", "timeline.py"}),
    ("读书 / 看视频 / 听歌 / 搜索", {"bookshelf.py", "book_ask.py", "file_reader.py", "doc_digest.py",
                              "web_read.py", "web_search.py", "video_text.py", "video_summary.py",
                              "music_ear.py", "music_url.py", "media.py", "image_ocr.py",
                              "image_prep.py", "sticker_sync.py", "bili_fetch.py", "bocha_curl.py"}),
    ("语音", {"tts.py", "tts_local.py", "asr_worker.py"}),
    ("界面辅助", {"ui_styles.py", "st_compat.py", "winhide.py", "reporter.py"}),
]

HEAD = """# 仓库结构（整理后）

> 「它自己说明的作用」这一栏是脚本从每个文件开头的 docstring 读出来的，
> 所以只要文件本身没变，这张表就不会过期。搬家之后跑一次 `python tools/gen_structure.py` 就重新生成。

## 一句话规则

| 位置 | 放什么 | 判断标准 |
| --- | --- | --- |
| **根目录** | 运行时会被 import 的模块 + 入口 | 能搜到别的模块 import 它 |
| **archive/** | 跑过一次、以后不会再用的一次性脚本 | 谁都不 import，也不会再跑 |
| **tools/** | 想跑就手动跑的开发工具 | 只给人用，不给程序用 |
| **scripts/eval/** | 评测与指标 | 回答「她有没有跑偏」 |
| **scripts/checks/** | 体检小工具 | 回答「环境还正常吗」 |
| **tests/** | 测试 | 以后往这里加 pytest |

**铁律：不要往根目录加新的 `.py`。** 加之前先问一句：她是会 import 它，还是我只是想手动跑它？

## 已经搬走的

| 目录 | 内容 | 注意 |
| --- | --- | --- |
| `archive/` | 27 个一次性脚本（patch_* / fix_* / recover_* / merge_* / migrate_*） | **别重跑**，见 `archive/DO_NOT_RUN.md` |
| `scripts/seed/` | 4 个种子脚本（ingest_*）：给新安装铺「只有她自己」的初始记忆 | 打包最小版时平铺进 dist |
| `tools/` | 开发 / 构建 / 导出 / QQ / 哔哩哔哩工具 | 搬过家，文件头有一段「目录调整补丁」，别删 |
| `scripts/eval/` | 评测与指标脚本 | `run_eval.py` 是总入口 |
| `scripts/checks/` | 环境体检小工具 | 主入口 `selfcheck.py` 仍在根目录 |
| `tests/` | 早期测试脚本 | 以后在这里放 pytest |
| `ui/` | 从 app.py 搬出来的 5 组界面函数（密钥面板 / 会话小工具 / 资源 / 日记年表 / 语音） | 只搬「不依赖页面状态」的块；聊天主流程仍在 app.py |

## 搬过家的脚本为什么还能跑

每个被搬走的文件开头都加了一段补丁，**往上找到有 `config.py` 的那一层当项目根**：

```python
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
```

**故意不写 `parents[1]`**：第一版就是那样写的，结果 `scripts/eval/` 这种两层目录全错——
多一层就找不到根。现在这个写法跟层数无关，以后再挪也不会坏。

配套的第二件事：文件里的 `Path(__file__).parent` 被改成了指向项目根（`parents[N]` / 多套一层 `dirname`），
因为文件往下挪了，而它要找的东西（`config.py`、`trace.jsonl`、`app.py`）还在根目录。
**这两件事是成对出现的：删掉任何一半，搬走的脚本就会找不到东西。**

## 已知待办

- `app.py` 还剩约 1600 行，其中**主流程是过程式代码**（不是一个函数一个函数写的）。
  要再往下拆，得先把 `st.session_state` 那堆全局状态理清再动，不是"搬家"能解决的——
  所以停在"把自包含的 5 组函数搬到 `ui/`"，剩下的没硬拆。
- `docs/_inventory.md` 等旧文档里还是老路径，以本文件为准。
- `chroma_db/`、`sessions.db`、`voice_ref/` 不在版本库里：**换电脑要先拷这几个**，否则她会失忆、会没声音。
"""


def main() -> int:
    files, importers = scan()
    rows = []
    for rel in sorted(r for r in files if "/" not in r):
        m = rel[:-3]
        rows.append((rel, files[rel].count("\n") + 1, len(importers.get(m, ())),
                     first_doc(files[rel])))

    out = [HEAD, f"\n## 根目录现在有 {len(rows)} 个 .py，按职责分组\n",
           "| 文件 | 行数 | 被几处 import | 它自己说明的作用 |",
           "| --- | ---: | ---: | --- |"]
    used = set()
    for title, names in GROUPS:
        out.append(f"| **{title}** | | | |")
        for rel, ln, n, doc in rows:
            if rel in names:
                used.add(rel)
                out.append(f"| `{rel}` | {ln} | {n} | {doc} |")
    left = [r for r in rows if r[0] not in used]
    if left:
        out.append("| **其他** | | | |")
        for rel, ln, n, doc in left:
            out.append(f"| `{rel}` | {ln} | {n} | {doc} |")

    path = os.path.join(ROOT, "docs", "仓库结构.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print(f"写入 {path}（根目录 {len(rows)} 个 .py）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
