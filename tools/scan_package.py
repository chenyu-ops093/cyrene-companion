"""扫发布包：有没有"关于你的"字符串。

用法
    python tools/scan_package.py dist/xilian-20261203.zip
    python tools/scan_package.py dist/xilian_offline          # 目录也行

判定
    chenyu / 用户名      公开信息，出现是正常的（clone 示例里的仓库地址）
    Administrator        Windows 默认用户名，嵌在官方 Python 二进制里，不是你的信息
    myagent / QQ号/群号  应该是 0 —— 有就是没清干净
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

# 这些出现算"必须清掉"
import re

HARD = [b"myagent", b"flask-b1dn"]
# 真 key 的形状（python 源码里那些 "task-" 不该算）
HARD_RE = [
    # 会话 id 形如 qq_g<群号>_<QQ号> —— 号码本身不该写进代码
    re.compile(rb"qq_g\d{6,}_\d{6,}"),
    re.compile(rb"sk-[A-Za-z0-9]{20,}"),
    re.compile(rb"sk-api-[A-Za-z0-9_-]{16,}"),
    # 只认"等号后面紧跟一长串 ASCII"的情况；空值、中文占位符都不算
    re.compile(rb"(?:OPENAI|MINIMAX|BOCHA|QWEATHER)_API_KEY=[ \t]*[A-Za-z0-9_\-]{16,}"),
]
HARD_NAME = {".env"}  # 文件名本身就该报
# 这些出现属正常，只提示
SOFT = {b"chenyu": "GitHub 用户名（公开）", b"Administrator": "Windows 默认用户名（官方 Python 里带的）"}


def scan_bytes(name: str, data: bytes, hard: dict, soft: dict) -> None:
    from pathlib import PurePosixPath

    if PurePosixPath(name).name == ".env":
        hard.setdefault(name, []).append(".env")
        return
    for m in HARD:
        if m in data:
            hard.setdefault(name, []).append(m.decode())
    for rx in HARD_RE:
        mt = rx.search(data)
        if mt:
            hard.setdefault(name, []).append("疑似密钥：" + mt.group(0)[:12].decode("latin-1") + "…")
    for m, why in SOFT.items():
        if m in data:
            soft.setdefault(name, []).append(f"{m.decode()}（{why}）")


def main() -> int:
    if len(sys.argv) < 2:
        print("用法: python tools/scan_package.py <zip 或目录>")
        return 2
    target = Path(sys.argv[1])
    hard: dict[str, list[str]] = {}
    soft: dict[str, list[str]] = {}
    n = 0

    if target.is_dir():
        for p in target.rglob("*"):
            if not p.is_file():
                continue
            n += 1
            try:
                scan_bytes(p.relative_to(target).as_posix(), p.read_bytes(), hard, soft)
            except Exception:
                continue
    else:
        with zipfile.ZipFile(target) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                n += 1
                try:
                    scan_bytes(info.filename, zf.read(info.filename), hard, soft)
                except Exception:
                    continue

    print(f"   扫了 {n} 个文件：{target}")
    if hard:
        print(f"   [必须清] 命中 {len(hard)} 个文件：")
        for f, ms in list(hard.items())[:15]:
            print(f"      {f} -> {','.join(sorted(set(ms)))}")
    else:
        print("   [必须清] 0 个 ✅")

    if soft:
        print(f"   [正常] 命中 {len(soft)} 个文件（举例）：")
        for f, ms in list(soft.items())[:5]:
            print(f"      {f} -> {','.join(sorted(set(ms)))}")
    return 0 if not hard else 1


if __name__ == "__main__":
    raise SystemExit(main())
