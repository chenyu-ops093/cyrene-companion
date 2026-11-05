"""打包「免安装版」：自带 Python 运行时，解压即可双击启动，不用装任何东西。

结构
    xilian_free/
        runtime/          便携 Python + 依赖（解压即用）
        app.py ...        她的代码与素材
        启动.bat          双击 → 起服务 → 浏览器就能用
        读我.txt

用法（构建）
    python build_free.py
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
import subprocess
import sys
import zipfile
from pathlib import Path

import build_portable as bp

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "dist" / "xilian_free"
PY_SRC = Path(sys.base_prefix)

START_BAT = """@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo   ===== 昔涟 =====
echo   正在启动，请稍等十几秒；浏览器会自动打开。
echo   第一次会准备她的记忆，可能要 1-2 分钟。
echo.
start "" http://127.0.0.1:8501
"%~dp0runtime\\python.exe" -m streamlit run app.py --server.port 8501 --server.headless=true --browser.gatherUsageStats=false
pause
"""

README = """昔涟 · 免安装版
===============

一、怎么用（三步，不需要命令行）
    1) 把压缩包解压到一个简单路径，例如 D:\\xilian
    2) 双击「启动.bat」
    3) 浏览器里把 API Key 粘进去，点「保存并开始」

    就这样。没有 pip，没有 python 安装，没有黑窗口敲命令。

二、第一次会发生什么
    · 启动.bat 会打开一个黑窗口（那是她正在运行，别关它）
    · 浏览器自动打开 http://127.0.0.1:8501
    · 页面会问你 API Key：
        MiniMax  → platform.minimaxi.com（控制台 → API 密钥 → 新建）
        OpenAI   → platform.openai.com/api-keys
    · 粘进去 → 保存并开始 → 就可以聊天了

三、怎么关闭
    关掉那个黑窗口即可（或按 Ctrl+C）。

四、她的东西存在哪
    都在这个文件夹里：sessions.db、chroma_db/、.env
    不会上传，只在你电脑上。

五、里面没有
    · 任何人的聊天记录与记忆
    · 任何 API Key
    · 语音（要另装 GPT-SoVITS）
    · QQ 接入

六、想改她
    principles_core.txt   性格（17 条）
    lore_canon.md         来历
    lore_lines.md         台词
    lyrics/               她能接的歌
    stickers/             她的表情（丢 PNG 进去，文件名就是暗号）

七、常见问题
    · 双击闪一下就没了 → 右键「以管理员身份运行」试试；或被杀毒拦了，允许即可
    · 浏览器没自动打开 → 手动访问 http://127.0.0.1:8501
    · 提示端口被占 → 用记事本打开 启动.bat，把 8501 改成 8601
    · 想换 Key → 用记事本打开 .env 改，或删掉 .env 重新在页面填
"""


def copytree_fast(src: Path, dst: Path, ignore_names: set[str]) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.name in ignore_names:
            continue
        target = dst / item.name
        if item.is_dir():
            copytree_fast(item, target, ignore_names)
        else:
            try:
                shutil.copy2(item, target)
            except Exception:
                pass


def main() -> int:
    if OUT.exists():
        def _onerror(func, path, exc):
            import os
            import stat

            try:
                os.chmod(path, stat.S_IWRITE)
                func(path)
            except Exception:
                pass

        shutil.rmtree(OUT, onerror=_onerror)
    OUT.mkdir(parents=True)

    print("   1/4 复制她的代码与素材 ...")
    bp.copy_tree(BASE, OUT)
    for extra in ("requirements_min.txt", "检查环境.py"):
        src = BASE / extra
        if src.is_file():
            shutil.copy2(src, OUT / extra)

    print("   2/4 复制便携 Python ...")
    runtime = OUT / "runtime"
    skip = {"Doc", "include", "tcl", "share", "Scripts", "__pycache__", "site-packages", "test", "idlelib", "tkinter"}
    copytree_fast(PY_SRC, runtime, skip)
    (runtime / "Lib" / "site-packages").mkdir(parents=True, exist_ok=True)

    print("   3/4 安装依赖（这一步最慢，几分钟）...")
    req = BASE / "requirements_min.txt"
    cmd = [
        sys.executable, "-m", "pip", "install",
        "--target", str(runtime / "Lib" / "site-packages"),
        "--no-warn-script-location",
        "-q",
        "-r", str(req),
        "-i", "https://pypi.tuna.tsinghua.edu.cn/simple",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    print("      pip 退出码:", proc.returncode)
    if proc.returncode != 0:
        print("      ", (proc.stderr or "")[-500:])

    print("   4/4 生成启动脚本并打包 ...")
    (OUT / "启动.bat").write_text(START_BAT, encoding="utf-8")
    (OUT / "读我.txt").write_text(README, encoding="utf-8")
    for d in ("chroma_db", "logs", "uploads"):
        (OUT / d).mkdir(exist_ok=True)

    # 预铺她的记忆（用便携运行时跑，保证路径/依赖都对）
    try:
        subprocess.run([str(runtime / "python.exe"), "bootstrap_memory.py"], cwd=str(OUT),
                       capture_output=True, timeout=900)
        (OUT / "chroma_db" / ".seeded").write_text("ok", encoding="utf-8")
        print("      已预铺记忆")
    except Exception as exc:
        print("      [warn] 预铺记忆失败：", exc)

    zpath = OUT.parent / "xilian_free.zip"
    if zpath.exists():
        zpath.unlink()
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(OUT.rglob("*")):
            if any(part == "__pycache__" for part in p.parts):
                continue
            if p.is_file() and p.suffix != ".pyc":
                zf.write(p, p.relative_to(OUT.parent))

    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file()) / 1024 / 1024
    print(f"   目录: {OUT}  {size:.0f} MB")
    print(f"   压缩包: {zpath}  {zpath.stat().st_size / 1024 / 1024:.0f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
