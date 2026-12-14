"""清掉离线包里的构建机痕迹，然后重新压缩。

清什么
    python/**/__pycache__、*.pyc   装依赖时用构建机路径编译的，里面嵌着 C:\\Users\\...\\myagent
    python/**/*.pdb                调试符号（官方构建带的），没用还带路径
    hf_cache/*/logs                xet 下载日志，里面有本机路径
    static/cards.html              早期导出的卡片页，正文里有 cd C:\\Users\\...\\myagent
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parent
while BASE != BASE.parent and not (BASE / "config.py").exists():
    BASE = BASE.parent

# 原子写 + sha256 工具（与 make_release / make_offline 共用同一份）
sys.path.insert(0, str(BASE / "tools"))
from _pack_common import make_zip as _make_zip, dry_run_report  # noqa: E402

OUT = BASE / "dist" / "xilian_offline"
DIST = BASE / "dist"


def _guard_no_env() -> None:
    """包里绝对不能有 .env（里面有真 key）。

    2026-12-03 踩过：测试时把 .env 拷进包里忘了删，直接打进了 zip。
    """
    bad = [p for p in OUT.rglob(".env") if p.is_file()]
    for p in bad:
        p.unlink()
        print(f"   删掉不该在包里的 .env: {p.relative_to(OUT)}")


def clean() -> None:
    n_pyc = n_pdb = n_log = 0
    for p in list(OUT.rglob("*.pyc")):
        p.unlink(missing_ok=True)
        n_pyc += 1
    for p in list(OUT.rglob("__pycache__")):
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
    for p in list(OUT.rglob("*.pdb")):
        p.unlink(missing_ok=True)
        n_pdb += 1
    for p in list(OUT.rglob("*/logs/*")):
        if p.is_file():
            p.unlink(missing_ok=True)
            n_log += 1
    n_exe = 0
    for p in list((OUT / "python" / "Scripts").glob("*.exe")):
        p.unlink(missing_ok=True)
        n_exe += 1
    for p in list(OUT.rglob(".agent_harnesses.json")):
        p.unlink(missing_ok=True)
    cards = OUT / "static" / "cards.html"
    if cards.is_file():
        cards.unlink()
        print("   删 static/cards.html")
    print(f"   清掉 .pyc {n_pyc} 个、.pdb {n_pdb} 个、日志 {n_log} 个、Scripts/*.exe {n_exe} 个")


def make_zip() -> tuple[Path, str]:
    # 压缩离线包（compresslevel=6，大文件）。原子写 + sha256 自检都在 _make_zip 里。
    # 为什么迁到 _pack_common：以前这里自写一份，漏了 .part 原子写与读回自检，
    # 半成品/对不上号的 zip 会残留（2026-12-14 与 make_offline 合并统一）。
    return _make_zip(OUT, DIST, "xilian-offline", compresslevel=6)


if __name__ == "__main__":
    if "--dry-run" in sys.argv:
        # 为什么 dry-run 不跑 clean()/guard：那些会真删目录里的 pyc/pdb/.env，
        # dry-run 只允许打印、绝不落盘。
        print("[dry-run] 将清理：__pycache__/、*.pyc、*.pdb、hf 日志、Scripts/*.exe、static/cards.html")
        dry_run_report(OUT, DIST, "xilian-offline")
        sys.exit(0)
    clean()
    _guard_no_env()
    zp, digest = make_zip()
    print(f"   {zp.name}  {zp.stat().st_size / 1024 / 1024:.0f} MB")
    print(f"   sha256 {digest}")
