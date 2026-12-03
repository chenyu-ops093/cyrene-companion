"""打「解压即用」的离线包：自带 Python + 依赖 + 向量模型，不用装任何东西。

用法
    python tools/make_offline.py              # 完整构建（第一次约 10~20 分钟）
    python tools/make_offline.py --no-zip     # 只铺目录
    python tools/make_offline.py --reuse      # 复用已下好的 python / 已装好的依赖

产物
    dist/xilian_offline/            解压即用的目录
    dist/xilian-offline-YYYYMMDD.zip

跟 make_release.py 的区别
    那个包只带代码，用户要有 Python 才能跑；
    这个包把 python 目录和依赖一起塞进去，双击 start.bat 就能用。
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
while BASE != BASE.parent and not (BASE / "config.py").exists():
    BASE = BASE.parent

DIST = BASE / "dist"
CACHE = BASE / "build_cache"
OUT = DIST / "xilian_offline"

PY_VER = "3.12.16"
PY_TAG = "20261201"
PY_NAME = f"cpython-{PY_VER}+{PY_TAG}-x86_64-pc-windows-msvc-install_only.tar.gz"
PY_URL = f"https://github.com/astral-sh/python-build-standalone/releases/download/{PY_TAG}/{PY_NAME}"

PIP_INDEX = "https://pypi.tuna.tsinghua.edu.cn/simple"
HF_MIRROR = "https://hf-mirror.com"
EMBED_MODEL = "BAAI/bge-small-zh-v1.5"


def log(msg: str) -> None:
    print(f"   {msg}", flush=True)


def dl(url: str, dst: Path) -> Path:
    if dst.is_file() and dst.stat().st_size > 1_000_000:
        log(f"已缓存 {dst.name}")
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    log(f"下载 {url.rsplit('/', 1)[-1]}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=600) as r, dst.open("wb") as f:
        shutil.copyfileobj(r, f, 1024 * 1024)
    log(f"完成 {dst.stat().st_size / 1024 / 1024:.1f} MB")
    return dst


def extract_python(tar: Path, dest: Path) -> Path:
    if (dest / "python.exe").is_file():
        log("python 已就位")
        return dest
    dest.mkdir(parents=True, exist_ok=True)
    log("解压 python…")
    with tarfile.open(tar) as tf:
        members = [m for m in tf.getmembers() if m.name.startswith("python/")]
        for m in members:
            m.name = m.name[len("python/"):]
        tf.extractall(dest, members=[m for m in members if m.name])
    log(f"python: {(dest / 'python.exe').is_file()}")
    return dest


# 钉死版本：跟开发环境一致，装的时候 pip 不用解析依赖（不钉会 backtracking，烧 CPU 十分钟不动）
PINNED = [
    "streamlit==1.64.0",
    "openai==1.30.0",
    "pydantic==2.13.5",
    "python-dotenv==1.2.3",
    "requests==2.34.2",
    "httpx==0.27.2",
    "chromadb==1.5.9",
    "fastembed==0.9.0",
    "numpy==2.5.3",
    "pillow==12.3.0",
    "beautifulsoup4==4.15.0",
    "pypdf==6.21.1",
    "openpyxl==3.1.5",
    "python-docx==1.2.0",
    "psutil==7.1.1",
    "tzdata==2026.4",
]


def pip_install(py: Path) -> None:
    """用 uv 装（pip 的解析器在这个依赖树上会 backtracking，烧十分钟 CPU 也不动）。

    uv 是单独装的解析器：python -m pip install uv
    """
    log("装依赖（uv + 清华镜像，约 500 MB）…")
    cmd = [
        sys.executable,
        "-m",
        "uv",
        "pip",
        "install",
        "--python",
        str(py),
        "--index-url",
        PIP_INDEX,
        "-r",
        str(BASE / "requirements_min.txt"),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if r.returncode != 0:
        print((r.stdout or "")[-3000:])
        print((r.stderr or "")[-3000:])
        raise SystemExit(f"uv 安装失败：{r.returncode}")
    log("依赖装好了")


def predownload_model(py: Path, cache: Path) -> None:
    cache.mkdir(parents=True, exist_ok=True)
    code = (
        "import os\n"
        f"os.environ['HF_ENDPOINT'] = '{HF_MIRROR}'\n"
        f"os.environ['HF_HOME'] = r'{cache}'\n"
        f"os.environ['FASTEMBED_CACHE_PATH'] = r'{cache / 'fastembed'}'\n"
        "from fastembed import TextEmbedding\n"
        f"m = TextEmbedding(model_name='{EMBED_MODEL}', cache_dir=r'{cache / 'fastembed'}')\n"
        "list(m.embed(['测试']))\n"
        "print('MODEL_OK')\n"
    )
    log("预下载向量模型（约 100 MB）…")
    r = subprocess.run([str(py), "-c", code], capture_output=True, text=True,
                       encoding="utf-8", errors="ignore")
    if "MODEL_OK" not in (r.stdout or ""):
        print((r.stdout or "")[-1500:])
        print((r.stderr or "")[-1500:])
        raise SystemExit("模型预下载失败")
    log("模型好了")


def copy_app() -> None:
    log("铺应用文件…")
    r = subprocess.run([sys.executable, str(BASE / "tools" / "make_release.py"), "--dir-only"],
                       capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if r.returncode != 0:
        print(r.stdout[-1000:], r.stderr[-1000:])
        raise SystemExit("make_release 失败")
    src = DIST / "xilian_release"
    for p in src.rglob("*"):
        if p.is_file():
            rel = p.relative_to(src)
            if rel.name in {"start.bat", "读我.txt", ".env"}:
                continue
            dst = OUT / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
    log(f"应用文件: {len([x for x in OUT.rglob('*') if x.is_file()])} 个")



def _write_bat(path: Path, lines: list[str]) -> None:
    """批处理写 GBK + CRLF。

    两个坑：
      · cmd 按系统 ANSI(936) 解析 .bat → UTF-8 的中文会乱码
      · .bat 必须 CRLF 行尾；只有 LF 时 cmd 会把行切错，echo 的中文被当命令执行
    另外**不要**在 .bat 里 chcp 65001：GBK 文件 + UTF-8 控制台 = 锟斤拷。
    """
    text = "\r\n".join(lines) + "\r\n"
    try:
        path.write_bytes(text.encode("gbk"))
    except UnicodeEncodeError:
        path.write_bytes(text.encode("gbk", errors="replace"))


def write_launchers() -> None:
    """写 start.bat / 验证.bat / 读我.txt。

    注意：内容里只用 \n，不要手写 \r\n —— write_text 在 Windows 上会把 \n 转成 \r\n，
    手写 \r\n 就变成 \r\r\n，打开文件会每行隔一个空行。
    """
    nl = "\n"

    _write_bat(OUT / "start.bat", [
        "@echo off",
        "setlocal",
        'cd /d "%~dp0"',
        "set HF_HOME=%~dp0hf_cache",
        r"set FASTEMBED_CACHE_PATH=%~dp0hf_cache\fastembed",
        "set HF_HUB_OFFLINE=1",
        "set PYTHONUTF8=1",
        "set STREAMLIT_BROWSER_GATHER_USAGE_STATS=false",
        "if not exist .env copy .env.example .env >nul",
        "set PORT=8501",
        'netstat -ano | findstr /c:":8501 " >nul && set PORT=8502',
        "echo.",
        "echo   正在启动昔涟……第一次会慢一点，之后两三秒",
        "echo   地址：http://127.0.0.1:%PORT%",
        "echo   关掉这个窗口 = 关掉她",
        "echo.",
        r'"%~dp0python\python.exe" -m streamlit run app.py --server.port %PORT% --server.headless false --server.enableStaticServing true',
        "pause",
        "",
    ])

    _write_bat(OUT / "验证.bat", [
        "@echo off",
        "set PYTHONUTF8=1",
        'cd /d "%~dp0"',
        "set HF_HOME=%~dp0hf_cache",
        r"set FASTEMBED_CACHE_PATH=%~dp0hf_cache\fastembed",
        r'"%~dp0python\python.exe" verify_install.py',
        "pause",
        "",
    ])

    (OUT / "读我.txt").write_text(
        nl.join([
            "昔涟 · 解压即用版",
            "================================",
            "",
            "这个包里已经带了 Python 和全部依赖，不用装任何东西。",
            "向量模型也预置在 hf_cache 里，启动不联网下载。",
            "",
            "--------------------------------",
            "第一次用（四步）",
            "--------------------------------",
            "",
            "1) 解压到任意目录（中文路径、带空格也行）",
            "",
            "2) 双击 验证.bat",
            "   看到几行 [ OK ] 就对了。",
            "   如果提示「没有 .env」，先做第 3 步再回来跑一次。",
            "",
            "3) 用记事本打开 .env，填三行：",
            "",
            "      OPENAI_API_KEY=你的 key",
            "      OPENAI_BASE_URL=https://api.deepseek.com/v1",
            "      MODEL=deepseek-flash",
            "",
            "   key 从哪来：DeepSeek 开放平台（platform.deepseek.com）注册后创建。",
            "   用 MiniMax 也行：把 MINIMAX_API_KEY 填上，",
            "   OPENAI_BASE_URL 换成 https://api.minimaxi.com/v1，MODEL 写 MiniMax-M3。",
            "",
            "4) 双击 start.bat",
            "   浏览器会自动打开 http://127.0.0.1:8501",
            "",
            "--------------------------------",
            "平时怎么用",
            "--------------------------------",
            "",
            "· 开：双击 start.bat（别关那个黑窗口）",
            "· 关：关掉黑窗口，或者窗口里按 Ctrl+C",
            "· 她的记忆、日记、聊天记录都在这个文件夹里，",
            "  换电脑时整个文件夹拷走就行。",
            "",
            "--------------------------------",
            "出问题先看这几条",
            "--------------------------------",
            "",
            "双击 start.bat 一闪就没了",
            "    → 右键「在终端中打开」，敲 start.bat，看它报什么",
            "",
            "日志里出现 401 / api key is invalid",
            "    → key 不对：重新复制一次（别带空格/引号），",
            "      或者这个 key 已过期/余额用完了",
            "",
            "页面打得开，但一说就报错",
            "",
            "提示端口 8501 被占用",
            "    → 用记事本打开 start.bat，把 8501 改成 8502，再双击",
            "",
            "提示缺 DLL / 无法启动 python.exe",
            "    → 解压不完整，重新解压一次（别在压缩包里直接双击）",
            "",
            "--------------------------------",
            "里面有什么",
            "--------------------------------",
            "",
            "· 她的人设：docs\她的卡片总览.md",
            "· 语气与长度：style.md",
            "· 她为什么在这里：lore_self.txt",
            "· 装了什么：requirements_min.txt",
            "",
            "改了卡片之后想刷新说明：",
            "    python 目录里的 python.exe tools/export_cards.py",
            "",
        ]),
        encoding="utf-8",
    )


def make_zip() -> tuple[Path, str]:
    stamp = time.strftime("%Y%m%d")
    zpath = DIST / f"xilian-offline-{stamp}.zip"
    if zpath.exists():
        zpath.unlink()
    log("压缩（大文件，几分钟）…")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(OUT.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(OUT))
    h = hashlib.sha256()
    with zpath.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    digest = h.hexdigest()
    (DIST / f"{zpath.name}.sha256").write_text(f"{digest}  {zpath.name}\n", encoding="utf-8")
    return zpath, digest


def main() -> int:
    t0 = time.time()
    DIST.mkdir(exist_ok=True)
    CACHE.mkdir(exist_ok=True)
    if OUT.exists() and "--reuse" not in sys.argv:
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)

    tar = dl(PY_URL, CACHE / PY_NAME)
    py_dir = extract_python(tar, OUT / "python")
    py_exe = py_dir / "python.exe"
    if "--reuse" not in sys.argv:
        pip_install(py_exe)
    predownload_model(py_exe, OUT / "hf_cache")

    copy_app()
    write_launchers()

    files = [p for p in OUT.rglob("*") if p.is_file()]
    total = sum(p.stat().st_size for p in files)
    log(f"目录: {OUT}")
    log(f"文件: {len(files)} 个，{total / 1024 / 1024:.0f} MB")

    if "--no-zip" not in sys.argv:
        zp, digest = make_zip()
        log(f"压缩包: {zp}  {zp.stat().st_size / 1024 / 1024:.0f} MB")
        log(f"sha256: {digest}")

    log(f"用时 {(time.time() - t0) / 60:.1f} 分钟")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
