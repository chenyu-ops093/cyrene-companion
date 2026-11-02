"""打一个「干净、可直接上传云托管」的部署包。

为什么需要它：
    云托管上传代码时会把整个包传到腾讯的服务器。如果直接把项目目录打包，
    你的 .env（API 密钥）、聊天记录（sessions.db）、长期记忆（chroma_db）都会一起传上去。
    这个脚本只挑「运行必需的代码和素材」，并在打包后逐项自检，确保没有隐私文件混进去。

用法：
    python deploy/make_zip.py            # 生成到 deploy/xilian-api-<日期>.zip
    python deploy/make_zip.py --out D:\\x.zip
"""

from __future__ import annotations

import argparse
import sys
import zipfile
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEPLOY_DIR = BASE_DIR / "deploy"

# 需要打进包的文件（相对项目根目录）
INCLUDE_FILES = [
    "Dockerfile",
    "requirements-api.txt",
    ".dockerignore",
    "config.py",
    "chat_service.py",
    "context_builder.py",
    "focus.py",
    "fortune.py",
    "fortunes.json",
    "journal.py",
    "media.py",
    "memory_rag.py",
    "proactive.py",
    "reporter.py",
    "session_store.py",
    "summary_manager.py",
    "text_utils.py",
    "trace_log.py",
    "tts.py",
    "lore_card.txt",
    "xilian_avatar.png",
    "user.png",
    "logo.png",
]

# 需要打进包的目录（递归，自动跳过缓存）
INCLUDE_DIRS = [
    "api",
    "simple_agent",
    "stickers",
    "data",
]

# 绝对不允许进包的东西（打包后会逐项自检）
FORBIDDEN_NAMES = {
    ".env",
    ".env.example",
    "api_secret.key",
    "sessions.db",
    "sessions.db-wal",
    "sessions.db-shm",
    "chat_history.json",
    "summaries.json",
    "summaries_v2.json",
    "memory_state.json",
    "trace.jsonl",
    "eval_cases.json",
    "xilian_lore.txt",   # 世界观正文（云端用 lore_card.txt 的浓缩版即可）
}

FORBIDDEN_PARTS = {"chroma_db", "logs", "static_api", "audio_cache", "test_sandbox_db", "__pycache__", ".git"}


def iter_files() -> list[Path]:
    files: list[Path] = []
    for name in INCLUDE_FILES:
        path = BASE_DIR / name
        if path.is_file():
            files.append(path)
        else:
            print(f"  ⚠️ 缺少（跳过）：{name}")
    for name in INCLUDE_DIRS:
        directory = BASE_DIR / name
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*")):
            if not path.is_file():
                continue
            if any(part in FORBIDDEN_PARTS for part in path.parts):
                continue
            if path.suffix in {".pyc", ".pyo"}:
                continue
            if path.name in FORBIDDEN_NAMES:
                continue
            files.append(path)
    return files


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    out = Path(args.out) if args.out else DEPLOY_DIR / f"xilian-api-{datetime.now():%Y%m%d-%H%M}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)

    files = iter_files()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(BASE_DIR).as_posix())

    # ---- 自检：确认没有隐私文件混进去 ----
    problems: list[str] = []
    with zipfile.ZipFile(out) as archive:
        names = archive.namelist()
    for name in names:
        leaf = name.rsplit("/", 1)[-1]
        if leaf in FORBIDDEN_NAMES or any(part in FORBIDDEN_PARTS for part in name.split("/")):
            problems.append(name)

    total_kb = out.stat().st_size / 1024
    print(f"\n已生成：{out}")
    print(f"  文件数：{len(names)}    压缩包大小：{total_kb:.0f} KB")

    print("\n包内清单：")
    for name in sorted(names):
        print("   ", name)

    print()
    if problems:
        print("❌ 自检失败！包里混进了这些不该有的东西：")
        for item in problems:
            print("   -", item)
        return 1
    print("✅ 自检通过：没有 .env / 数据库 / 日志 / 密钥 混进包里，可以安全上传")

    missing = [key for key in ("Dockerfile", "requirements-api.txt") if key not in names]
    if missing:
        print("⚠️ 注意：包里缺少", missing, "（云托管需要 Dockerfile）")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
