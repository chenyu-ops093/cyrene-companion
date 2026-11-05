"""检查运行环境：缺什么直接告诉你。用法：python 检查环境.py"""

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

import sys
from importlib import import_module

PY_OK = (3, 10)

NEEDED = [
    ("streamlit", "streamlit", "界面"),
    ("openai", "openai", "模型接口"),
    ("pydantic", "pydantic", "数据校验"),
    ("dotenv", "python-dotenv", "读 .env"),
    ("requests", "requests", "联网"),
    ("httpx", "httpx", "模型接口依赖"),
    ("chromadb", "chromadb", "她的记忆库"),
    ("fastembed", "fastembed", "中文向量模型"),
    ("numpy", "numpy", "数值"),
    ("PIL", "pillow", "处理图片"),
    ("bs4", "beautifulsoup4", "读网页"),
    ("pypdf", "pypdf", "读 PDF"),
    ("openpyxl", "openpyxl", "读 Excel"),
    ("docx", "python-docx", "读 Word"),
    ("psutil", "psutil", "看进程"),
]


def main() -> int:
    print("=" * 52)
    print("  昔涟 · 环境检查")
    print("=" * 52)
    print(f"  Python: {sys.version.split()[0]}  ({sys.executable})")
    if sys.version_info < PY_OK:
        print(f"  [X] Python 版本太低，需要 {PY_OK[0]}.{PY_OK[1]} 以上")
        return 1
    print("  [OK] Python 版本可用")

    missing = []
    for mod, pkg, why in NEEDED:
        try:
            import_module(mod)
            print(f"  [OK] {pkg:<16} {why}")
        except Exception:
            print(f"  [X ] {pkg:<16} {why}  <- 缺")
            missing.append(pkg)

    print("-" * 52)
    if missing:
        print("  还缺这些，一条命令装好：")
        print("    pip install " + " ".join(missing))
        print("  （国内网络可以加镜像：-i https://pypi.tuna.tsinghua.edu.cn/simple）")
        return 1

    try:
        from pathlib import Path

        env = Path(__file__).resolve().parents[2] / ".env"
        if not env.is_file():
            print("  [!] 还没有 .env：把 .env.example 复制成 .env，填上你的 API Key")
        else:
            text = env.read_text(encoding="utf-8", errors="ignore")
            if "在这里填你自己的_key" in text:
                print("  [!] .env 里的 Key 还是占位符，记得换成你自己的")
            else:
                print("  [OK] .env 已就绪")
    except Exception:
        pass

    print("  全部就绪，双击 start.bat 就能见到她了。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
