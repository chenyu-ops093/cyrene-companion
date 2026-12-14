"""打「可发给别人」的发布包（白名单方式，只挑该给的）。

为什么不用 tools/build_portable.py
    那个是黑名单：项目这两年长出了多少目录，就得往排除表里补多少条，
    漏一条就把 backups/ 或 .venv-ragas/ 打进包里（2026-12-02 实测打到 249MB）。

这个脚本反过来：**只列白名单**，没列的一律不进包。

用法
    python tools/make_release.py            # 打包到 dist/xilian-<日期>.zip
    python tools/make_release.py --dir-only # 只铺目录，不压缩
    python tools/make_release.py --dry-run  # 只打印将做什么，不写任何文件

产物
    dist/xilian_release/         可直接运行的目录
    dist/xilian-YYYYMMDD.zip     发到 GitHub Releases 的那个包
    dist/xilian-YYYYMMDD.zip.sha256
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
while BASE != BASE.parent and not (BASE / "config.py").exists():
    BASE = BASE.parent

# 原子写 + sha256 工具（与 make_offline / clean_offline 共用同一份）
sys.path.insert(0, str(BASE / "tools"))
from _pack_common import make_zip as _make_zip, dry_run_report  # noqa: E402

DIST = BASE / "dist"
OUT = DIST / "xilian_release"

# ── 根目录要带的文件（明确列，不靠排除）─────────────────────────
ROOT_FILES = [
    # 运行需要的代码（其余 .py 走下面的"根目录 .py"通配，再被 JUNK 踢掉）
    "lore_canon.md", "lore_lines.md", "lore_opinions.md", "lore_self.txt",
    "lore_card.txt", "principles_core.txt", "xilian_lore.txt", "style.md",
    # 依赖与模板
    "requirements.txt", "requirements_min.txt", ".env.example",
    "facts.json.example", "qq_bridge.example.json",
    # 她的话/签（种子，不含你的记录）
    "fortunes.json", "heavy_lines.json", "heavy_variants.json", "her_wants.json",
    # 说明
    "README_交接版.md", "cyrene README.md",
    # 自检（发布包用 verify_install，check.py 是开发树用的）
    "first_run.py", "bootstrap_memory.py",
]

ROOT_GLOB_EXT = (".py",)
JUNK_PY_PREFIX = (
    "patch_", "fix_", "test_", "_tmp", "_who", "export_", "bili_", "principles_",
    "assets_", "ragas", "model_smoke", "switch_model", "migrate_", "make_manual",
    "ingest_", "debug_", "tools_", "check_", "api_selftest", "asr_worker", "bocha_curl",
    "make_", "switch_", "warm_", "dump_", "probe_",
)

ROOT_ASSET_EXT = (".png", ".jpg", ".ico")
ROOT_ASSET_KEEP = (
    "logo", "favicon", "xilian.png", "xilian_avatar", "background.jpg", "cyrene",
)

# ── 整目录带（内部再做一层过滤）──────────────────────────────
DIRS = ["simple_agent", "ui", "stickers", "lyrics", "static"]

# docs 只带这些（私人的不列）
DOCS = [
    "她的卡片总览.md",
    "新手跑起来.md",
    "最小版安装步骤.md",
    "运行原理.md",
    "仓库结构.md",
    "QQ接入说明.md",
    "她的故事设定.md",
    "本体论.md",
    "说话链路.md",
    "自我记忆.md",
    "时间感.md",
    "她的取舍原则_v1.md",
]

# 目录内部也要踢掉的东西
DENY_DIR_PARTS = {"__pycache__", "uploads", "avatars", ".cache", "node_modules"}
DENY_SUFFIX = (".pyc", ".pyo", ".bak", ".log", ".db", ".db-wal", ".db-shm", ".lock")
DENY_NAME_PARTS = ("backup_", ".env.bak", "bak-", "wiped", "recovered_", "trace.", ".jsonl")
DENY_NAMES = {"cards.html"}


# ── 打包时的 json 脱敏 ──────────────────────────────────────
# heavy_lines.json / her_wants.json 这类"她的话"里会带着 session id（含群号和你的 QQ 号），
# 偶尔还有直接叫你名字的句子。发出去的包里不留这些。
_MARKERS = ("chenyu", "flask-b1dn")
_DROP_KEYS = {"session", "session_id", "owner", "owner_uin", "uin", "qq"}


def _dirty(value) -> bool:
    import re as _re

    if isinstance(value, str):
        low = value.lower()
        if _re.search(r"qq_g\d{6,}_\d{6,}", low):
            return True
        return any(m in low for m in _MARKERS)
    if isinstance(value, dict):
        return any(_dirty(v) for v in value.values())
    if isinstance(value, list):
        return any(_dirty(v) for v in value)
    return False


def _clean(obj):
    """先去掉 session/owner 这类键，再按"剩下的内容"判断这条要不要丢。

    注意顺序：以前是先判断脏不脏、再删键——结果每条都带着 session id，
    整份文件被判成脏，175 条全没了（2026-12-02 踩过）。
    """
    if isinstance(obj, dict):
        kept = {}
        for k, v in obj.items():
            if str(k).lower() in _DROP_KEYS:
                continue
            cv = _clean(v)
            if _dirty(cv):
                continue
            kept[k] = cv
        return kept
    if isinstance(obj, list):
        out = []
        for v in obj:
            cv = _clean(v)
            if _dirty(cv):
                continue
            out.append(cv)
        return out
    return obj


def _sanitize_json(src: Path, dst: Path) -> bool:
    import json

    try:
        data = json.loads(src.read_text(encoding="utf-8"))
    except Exception:
        return _copy(src, dst)
    if src.name == "fortunes.json" and isinstance(data, dict):
        data["blessings"] = []   # 伙伴自己写的祝福，不带出去
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(_clean(data), ensure_ascii=False, indent=1), encoding="utf-8")
    return True


def _keep(path: Path, rel: Path) -> bool:
    if any(part in DENY_DIR_PARTS for part in rel.parts):
        return False
    name = path.name
    if name in DENY_NAMES:
        return False
    if name.endswith(DENY_SUFFIX):
        return False
    if any(x in name for x in DENY_NAME_PARTS):
        return False
    return True


def _copy(src: Path, dst: Path) -> bool:
    if not src.is_file():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return True


def build_dir() -> list[Path]:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    SANITIZE = {"heavy_lines.json", "heavy_variants.json", "her_wants.json",
                "fortunes.json", "book_ask.json"}

    # 只保留结构、清空内容的（这些是她从跟伙伴的对话里长出来的，不适合发出去）
    # 2026-12-03：用户要求"清掉"，不要改写成通用版
    EMPTY_OUT = {"heavy_lines.json", "heavy_variants.json", "her_wants.json"}

    # 1) 明确列出的根文件（她的话类 json 先脱敏；指定清空的只留结构）
    for name in ROOT_FILES:
        if name in EMPTY_OUT and (BASE / name).is_file():
            import json as _json

            try:
                src = _json.loads((BASE / name).read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(src, dict):
                src = {k: ([] if isinstance(v, list) else v) for k, v in src.items()}
            elif isinstance(src, list):
                src = []
            (OUT / name).parent.mkdir(parents=True, exist_ok=True)
            (OUT / name).write_text(_json.dumps(src, ensure_ascii=False, indent=1), encoding="utf-8")
            written.append(OUT / name)
            continue
        if name in SANITIZE and (BASE / name).is_file():
            if _sanitize_json(BASE / name, OUT / name):
                written.append(OUT / name)
            continue
        if _copy(BASE / name, OUT / name):
            written.append(OUT / name)

    # 2) 根目录的代码（踢掉补丁/一次性脚本）
    for p in sorted(BASE.glob("*.py")):
        if p.name.startswith(JUNK_PY_PREFIX):
            continue
        if p.name in {x.name for x in written}:
            continue
        if _copy(p, OUT / p.name):
            written.append(OUT / p.name)

    # 3) 根目录的图（只要这几张，别把预览图/旧图带出去）
    for ext in ROOT_ASSET_EXT:
        for p in sorted(BASE.glob("*" + ext)):
            if not any(k in p.name for k in ROOT_ASSET_KEEP):
                continue
            if _copy(p, OUT / p.name):
                written.append(OUT / p.name)

    # 4) 整目录
    for d in DIRS:
        root = BASE / d
        if not root.is_dir():
            continue
        for p in root.rglob("*"):
            rel = p.relative_to(BASE)
            if not _keep(p, rel):
                continue
            if _copy(p, OUT / rel):
                written.append(OUT / rel)

    # 5) docs 白名单
    (OUT / "docs").mkdir(exist_ok=True)
    for name in DOCS:
        if _copy(BASE / "docs" / name, OUT / "docs" / name):
            written.append(OUT / "docs" / name)

    # 6) 生成启动脚本与说明
    (OUT / "start.bat").write_text(
        "@echo off\r\nchcp 65001 >nul\r\ncd /d \"%~dp0\"\r\n"
        "if not exist .venv (python -m venv .venv)\r\n"
        "call .venv\\Scripts\\activate.bat\r\n"
        "pip install -q -r requirements_min.txt\r\n"
        "if not exist .env copy .env.example .env >nul\r\n"
        "echo.\r\necho   第一次启动会下载向量模型（约 100MB），请稍等…\r\n"
        "streamlit run app.py --server.port 8501\r\n"
        "pause\r\n",
        encoding="utf-8",
    )
    _copy(BASE / "tools" / "verify_install.py", OUT / "verify_install.py")
    (OUT / "读我.txt").write_text(
        "昔涟 · 最小版\r\n"
        "================\r\n\r\n"
        "1. 装 Python（勾 Add to PATH）\r\n"
        "2. 双击 start.bat\r\n"
        "3. 第一次会自动装依赖，等它装完\r\n"
        "4. 编辑 .env，填 OPENAI_API_KEY / OPENAI_BASE_URL / MODEL\r\n"
        "   （填之前可以先跑 python verify_install.py 看缺什么）\r\n"
        "5. 重新双击 start.bat，浏览器打开 http://127.0.0.1:8501\r\n\r\n"
        "详细步骤见 docs\\新手跑起来.md 与 docs\\最小版安装步骤.md\r\n"
        "她的设定见 docs\\她的卡片总览.md\r\n",
        encoding="utf-8",
    )
    return written


def _unreferenced_scripts(rel_dir: Path) -> list[str]:
    """扫描 dist/xilian_release 根级 *.py，找出既不在 JUNK_PY_PREFIX、
    又没被其它根 .py 静态 import（import X / from X import …）过的文件。

    只警告、不删。判断"被 import 过"纯文本扫描，不真导入。
    """
    if not rel_dir.is_dir():
        return []
    root_py = sorted(p for p in rel_dir.iterdir() if p.suffix == ".py")
    modules = {p.stem for p in root_py}
    # 把所有根 .py 的 import 文本拼起来
    blob = chr(10).join(p.read_text(encoding="utf-8", errors="replace") for p in root_py)
    imported: set[str] = set()
    for m in modules:
        # import X / from X import / import X as Y / import a, X
        if f"import {m}" in blob or f"from {m} import" in blob or f"from {m} " in blob:
            imported.add(m)
    out = []
    for p in root_py:
        name = p.stem
        if name.startswith(JUNK_PY_PREFIX):
            continue
        if name in imported:
            continue
        out.append(p.name)
    return out


def main() -> int:
    if "--dry-run" in sys.argv:
        dry_run_report(OUT, DIST, "xilian", excluded=list(JUNK_PY_PREFIX))
        return 0
    written = build_dir()
    files = [p for p in OUT.rglob("*") if p.is_file()]
    total = sum(p.stat().st_size for p in files)
    print(f"  目录: {OUT}")
    print(f"  文件: {len(files)} 个，{total / 1024 / 1024:.1f} MB")
    if "--dir-only" not in sys.argv:
        zpath, h = _make_zip(OUT, DIST, "xilian", compresslevel=9)
        print(f"  压缩包: {zpath}  {zpath.stat().st_size / 1024 / 1024:.1f} MB")
        print(f"  sha256: {h}")
    suspicious = _unreferenced_scripts(OUT)
    if suspicious:
        print("  ⚠️ 漏网脚本（既不在排除表、也没被 import 过的根级 .py）：")
        for name in suspicious:
            print(f"      - {name}")
        print(f"  可疑 {len(suspicious)} 个")
    else:
        print("  漏网脚本自检：无（所有根级 .py 都在排除表内或被引用）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
