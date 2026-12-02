"""打包「昔涟 · 最小版」：无语音、无 QQ、无你的记忆、不含任何密钥。

产出
    dist/xilian_min/        可直接运行的目录
    dist/xilian_min.zip     约 15-20 MB

规则
    · 只带"她是谁"的东西：代码、原则、设定、台词、贴纸、歌词、文档
    · 不带"你和她的东西"：sessions.db、chroma_db、facts、favorites、diary、
      her_days、intents、日志、上传、缓存、备份
    · 不带密钥：.env 只给模板，第一次运行时自己填
    · 首次启动自动铺一条"只有她自己"的初始记忆（从设定文件重建）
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

import shutil
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DIST = BASE / "dist" / "xilian_min"

# 必须排除的"个人数据 / 运行产物"
EXCLUDE_PATTERNS = (
    "*.db", "*.db-wal", "*.db-shm", "*.bak", "*.lock", "*.code-workspace", "build_portable.py", "Dockerfile", "requirements-api.txt", "icon_compare.png", "icon_preview_new.png", "xilian_avatar_prev.png", "background_old.png",
    "trace.jsonl", "*.log",
    "sessions.json", "chat_history.json", "summaries*.json", "memory_state.json",
    "her_days.json", "curiosity_items.json", "curiosity_state.json",
    "companion_state.json", "callback_state.json", "inject_state.json",
    "promise_mentions.json", "qq_seen.json", "qq_bridge.json",
    "reading_budget.json", "user_blessings.json", "books_index.json",
    "eval_report.json", "lore_eval_report.json", "principles_eval_report.json",
    "eval_cases.json", "lore_eval_cases.json", "principles_eval_cases.json",
    "lore_digest_out.md",
)

# 这些目录整个不带（个人痕迹 / 大件 / 运行环境）
EXCLUDE_DIRS = {
    "chroma_db", "logs", "_backups", "app_window_profile", "audio_cache",
    "tts_local_cache", "voice_ref", "deploy", "dist", ".git", "__pycache__",
    "uploads", "letters to cyrene", "_avatar_work2", "assets_src",
    "static_api", "data", "books", ".streamlit", "_avatar_final", "api", "miniprogram", "test_sandbox_db", "voice_tools", "lore_inbox", "_acl_reports",
    "user_assets",
    # 2026-12 新增：虚拟环境 / 备份 / 已清空的旧向量库 / 音乐缓存
    ".venv-ragas", ".venv", "venv", "backups", "chroma_db.wiped",
    "music_cache", "lyrics_cache", "video_cache", "cache",
    # 语音 / QQ 相关代码（最小版不需要）
    "launcher",
    # 2026-11 整理后新增的开发目录：一个都不该进最小版
    "tools", "scripts", "archive", "tests", "_analysis",
}

EXCLUDE_FILES = {
    "群聊模式.md", "api_secret.key", "app.py.sidebar.bak", "build_free.py", "patch_key_ui.py", "检查环境.py.bak",
    "ui_settings.json",
    "user_profile.json",
    "app_window.pid", "avatar_preview.jpg", ".dockerignore", ".gitignore",
    # 2026-12 新增：用户资料图、手册 PDF、备份
    "user.png", "昔涟项目全景手册.pdf", "昔涟使用说明书.pdf",
    "lore_self.bak",
    # 语音服务
    "tts.py", "tts_local.py", "voice_server.py", "voice_profile.py", "asr_worker.py",
    # QQ
    "qq_bridge.py", "qq_watchdog.py", "qq_status.py", "qq_group_add.py",
    # 一次性修补/导出脚本（历史包袱）
    "patch_book_ui_auto.py", "patch_curiosity.py", "patch_curiosity_explore.py",
    "patch_curiosity_limits.py", "patch_curiosity_loop.py", "patch_curiosity_mood.py",
    "patch_curiosity_ui.py", "patch_healthier_reading.py", "patch_launcher_tray.py",
    "patch_now_awareness.py", "patch_qq_group.py", "patch_qq_group2.py",
    "patch_reading_recall.py", "patch_remember_reading.py", "patch_self_think.py",
    "patch_sidebar_groups.py", "patch_tools_reading.py", "patch_web_fallback.py",
    "fix_principles_blocks.py", "fix_principles_evidence.py", "principles_draft.py",
    "principles_v2.py", "principles_eval.py", "make_manual.py", "export_cards.py",
    "export_character_cards.py", "assets_build.py", "assets_candidates.py",
    "bili_cookie_from_browser.py", "bili_login_check.py", "bili_login_gui.py",
    "test_delete_sandbox.py", "test_rag.py", "test_weather.py", "_who_test.py",
    "api_selftest.py", "model_smoke.py", "switch_model.py", "migrate_embeddings.py",
    "check_principles.py", "metrics_report.py", "style_compare.py", "style_two.py",
    "continuity_metrics.py", "continuity_replay.py", "relation_trend.py",
    "lore_eval.py", "reading_eval.py", "run_eval.py", "trace_view.py",
    "view_memory.py", "save_page.py", "bocha_curl.py",
    ".env", "README.md",
}

START_BAT = """@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo   ===== 昔涟 · 最小版 =====
echo.
if not exist ".env" (
  echo   [!] 还没配置模型密钥。
  echo       请复制 .env.example 为 .env，填上你自己的 API Key，再运行我。
  echo.
  pause
  exit /b
)
python -m streamlit run app.py --server.port 8501 --server.headless true --server.enableStaticServing true
pause
"""

ENV_EXAMPLE = """# 复制这个文件为 .env，然后填上你自己的密钥（不要发给别人）
# 默认走 MiniMax-M3；想用 OpenAI 就把下面三行换成 OpenAI 的

MINIMAX_API_KEY=在这里填你自己的_key
MODEL=MiniMax-M3
MODEL_BASE_URL=https://api.minimaxi.com/v1

# 可选：联网搜索（不填也能用，只是她查不了最新消息）
BOCHA_API_KEY=

# 最小版：语音关闭
XILIAN_TTS_PROVIDER=none
"""

README_TXT = """昔涟 · 最小版（无语音 / 无 QQ / 不含任何人的记忆）
==================================================

一、这是什么
    一个可以独立运行的「昔涟」。她只有"她是谁"：
    人格原则、说话方式、设定、台词、贴纸、歌词、她自己的一天与读书。

    里面没有：
      · 任何人的聊天记录、事实、收藏、约定
      · 任何 API 密钥
      · 语音模型（需要另装 GPT-SoVITS 才有声音）
      · QQ 接入

二、怎么跑起来
    1) 装 Python 3.11+（3.13 亦可）
    2) 在命令行里装依赖：
         pip install -r requirements.txt
    3) 复制 .env.example 为 .env，填上你自己的 API Key
    4) 双击 start.bat（或运行：python -m streamlit run app.py --server.enableStaticServing true）
    5) 浏览器打开 http://127.0.0.1:8501

三、第一次见面
    她会从设定文件里"重新长出来"：
    她的原则、她的台词、她的喜好都来自 lore_*.md / principles_core.txt，
    而不是别人和她聊过的内容。所以每个人拿到的，都是"刚刚开始"的她。

四、她能做什么
    · 聊天、记得你告诉她的偏好（存在本地 sessions.db）
    · 读你发来的图、读文章、查天气、查网页
    · 有自己的三餐、读书进度、心情
    · 接歌词（歌词库在 lyrics/）
    · 表情（在 stickers/，暗号是文件名）

五、她不会做什么
    · 不评价现实政治（社会观察、书评可以聊）
    · 不编歌词/台词（没入库就说记不得）
    · 不会一边说话一边听你说（界面框架限制）

六、想改她
    principles_core.txt    她的性格
    lore_canon.md          她的来历
    lore_lines.md          她的台词
    lyrics/                她能接的歌
    stickers/              她的表情（丢 PNG 进去，文件名就是暗号）

七、说明文档
    docs/最小版安装步骤.md   —— 从零安装（含常见问题）
    docs/说明书.md          —— 写给伙伴的那本小册子
"""

BOOTSTRAP = '''"""最小版首启：铺一条"只有她自己"的初始记忆（幂等）。"""

from __future__ import annotations

from pathlib import Path

BASE = Path(__file__).resolve().parents[1]


def main() -> int:
    try:
        import ingest_lines
        import ingest_lore
        import ingest_opinions
        import ingest_principles
    except Exception as exc:
        print("   [skip] 初始化脚本导入失败：", exc)
        return 0

    for name, mod in (
        ("lore", ingest_lore),
        ("lines", ingest_lines),
        ("opinions", ingest_opinions),
        ("principles", ingest_principles),
    ):
        try:
            if hasattr(mod, "main"):
                mod.main()
            else:
                # 有的脚本函数名就是模块名（如 ingest_lore.ingest_lore）
                fn = getattr(mod, name if name != "lore" else "ingest_lore", None)
                if fn is None:
                    fn = getattr(mod, f"ingest_{name}", None)
                if fn is None:
                    raise AttributeError(f"{name}: 找不到入口函数")
                fn()
            print(f"   已初始化：{name}")
        except Exception as exc:
            print(f"   [warn] {name} 初始化失败：{exc}")
    print("   完成。她现在是干净的。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

FIRST_RUN = '''"""最小版：第一次启动时，用设定文件重建"只有她自己"的记忆（幂等）。"""

from __future__ import annotations

from pathlib import Path


def ensure() -> None:
    marker = Path(__file__).resolve().parents[1] / "chroma_db" / ".seeded"
    if marker.exists():
        return
    try:
        import bootstrap_memory

        bootstrap_memory.main()
    except Exception:
        return
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("ok", encoding="utf-8")
    except Exception:
        pass
'''


def ignored(path: Path) -> bool:
    if path.name in EXCLUDE_FILES:
        return True
    for pat in EXCLUDE_PATTERNS:
        if path.match(pat):
            return True
    return False


def copy_tree(src: Path, dst: Path) -> tuple[int, int]:
    files = 0
    size = 0
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if any(part in EXCLUDE_DIRS for part in rel.parts):
            continue
        if p.is_dir():
            continue
        if ignored(p):
            continue
        if p.suffix in {".pyc"}:
            continue
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
        files += 1
        size += p.stat().st_size
    return files, size


def copy_seeds(dst: Path) -> int:
    """把 scripts/seed 里的种子脚本**平铺**到目标根目录，返回拷了几个。

    为什么要平铺：最小版的 bootstrap_memory.py 里是 `import ingest_lore` 这种写法，
    它必须能在 dist 根目录被 import 到，不能留 scripts/seed/ 这一层。
    """
    src = BASE / "scripts" / "seed"
    n = 0
    if src.is_dir():
        for p in sorted(src.glob("*.py")):
            shutil.copy2(p, dst / p.name)
            n += 1
    return n


def main() -> int:
    if DIST.exists():
        def _onerror(func, path, exc):
            import os, stat
            try:
                os.chmod(path, stat.S_IWRITE)
                func(path)
            except Exception:
                pass

        shutil.rmtree(DIST, onerror=_onerror)
    DIST.mkdir(parents=True)

    # 1) 代码 + 设定 + 贴纸 + 歌词 + 文档
    files, size = copy_tree(BASE, DIST)

    # 2) 最小版依赖清单 + 环境检查脚本
    req = BASE / "requirements_min.txt"
    if req.is_file():
        shutil.copy2(req, DIST / "requirements.txt")
    chk = BASE / "scripts" / "checks" / "检查环境.py"
    if chk.is_file():
        shutil.copy2(chk, DIST / "检查环境.py")

    # 2.5) 种子脚本：铺"只有她自己"的初始记忆用，必须平铺到根目录（bootstrap 里是 `import ingest_*`）
    seeded = copy_seeds(DIST)

    # 3) 启动脚本 / 模板
    (DIST / "start.bat").write_text(START_BAT, encoding="utf-8")
    (DIST / ".env.example").write_text(ENV_EXAMPLE, encoding="utf-8")
    (DIST / "读我.txt").write_text(README_TXT, encoding="utf-8")
    (DIST / "bootstrap_memory.py").write_text(BOOTSTRAP, encoding="utf-8")

    # 4) 空的运行目录
    for d in ("chroma_db", "logs", "uploads"):
        (DIST / d).mkdir(exist_ok=True)

    # 4.5) 首启自动生长：给她一条"只有她自己"的初始记忆
    (DIST / "first_run.py").write_text(FIRST_RUN, encoding="utf-8")
    app_py = DIST / "app.py"
    src = app_py.read_text(encoding="utf-8")
    if "first_run" not in src:
        hook = (
            "import streamlit as st\n\n"
            "try:\n"
            "    import first_run as _fr\n\n"
            "    _fr.ensure()\n"
            "except Exception:\n"
            "    pass\n\n"
            "try:\n"
            "    import config as _cfg0\n\n"
            "    if not _cfg0.api_key():\n"
            "        st.error(\n"
            "            \"还没配置模型密钥：把 .env.example 复制成 .env，\"\n"
            "            \"填上你自己的 API Key，然后重开一次。\"\n"
            "        )\n"
            "except Exception:\n"
            "    pass\n"
        )
        src = src.replace("import streamlit as st", hook, 1)
        app_py.write_text(src, encoding="utf-8")

    # 4.6) 直接在打包时铺好"只有她自己"的记忆（第一次打开就能说话）
    try:
        import subprocess
        import sys as _sys

        subprocess.run(
            [_sys.executable, "bootstrap_memory.py"],
            cwd=str(DIST),
            capture_output=True,
            timeout=600,
        )
        (DIST / "chroma_db" / ".seeded").write_text("ok", encoding="utf-8")
        print("   已预铺她的记忆（lore / lines / opinions / principles）")
    except Exception as exc:
        print(f"   [warn] 预铺记忆失败（首次启动会自己补）：{exc}")

    # 5) 打包
    zpath = DIST.parent / "xilian_min.zip"
    if zpath.exists():
        zpath.unlink()
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for p in sorted(DIST.rglob("*")):
            if any(part == "__pycache__" for part in p.parts):
                continue
            if p.is_file() and p.suffix not in {".pyc"}:
                zf.write(p, p.relative_to(DIST.parent))

    total = sum(p.stat().st_size for p in DIST.rglob("*") if p.is_file())
    print(f"   目录: {DIST}")
    print(f"   文件: {sum(1 for p in DIST.rglob('*') if p.is_file())} 个，{total / 1024 / 1024:.1f} MB")
    print(f"   压缩包: {zpath}  {zpath.stat().st_size / 1024 / 1024:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
