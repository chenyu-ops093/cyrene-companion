"""一键切换聊天模型：MiniMax（国内直连） / OpenAI（走 V2RayN 代理）。

用法
    python switch_model.py minimax      # 切回 MiniMax-M3
    python switch_model.py openai       # 切到 OpenAI（需代理 + 有额度）
    python switch_model.py openai gpt-4o-mini
    python switch_model.py --show
"""

from __future__ import annotations

# ===== 目录调整补丁（2026-11 整理）：本文件原在项目根，现移入子目录 =====
# 作用：保证 import 本地模块、以及所有"相对项目根"的路径照样能用。
import sys as _sys, pathlib as _pathlib
_ROOT = _pathlib.Path(__file__).resolve().parents[1]
for _p in (_ROOT / "scripts", _ROOT):
    if str(_p) not in _sys.path:
        _sys.path.insert(0, str(_p))
del _sys, _pathlib, _p
# ===== 补丁结束 =====

import sys
from pathlib import Path

ENV = Path(__file__).resolve().parents[1] / ".env"

PRESETS = {
    "minimax": {
        "OPENAI_BASE_URL": "https://api.minimaxi.com/v1",
        "MODEL": "MiniMax-M3",
        "OPENAI_PROXY": "",
    },
    "openai": {
        "OPENAI_BASE_URL": "https://api.openai.com/v1",
        "MODEL": "gpt-4o",
        "OPENAI_PROXY": "socks5://127.0.0.1:10808",
    },
}


def read_lines() -> list[str]:
    return ENV.read_text(encoding="utf-8").splitlines() if ENV.is_file() else []


def setkv(lines: list[str], key: str, value: str) -> list[str]:
    out, done = [], False
    for ln in lines:
        if ln.strip().startswith(key + "="):
            out.append(f"{key}={value}")
            done = True
        else:
            out.append(ln)
    if not done:
        out.append(f"{key}={value}")
    return out


def show(lines: list[str]) -> None:
    for ln in lines:
        s = ln.strip()
        if s.startswith(("OPENAI_BASE_URL=", "MODEL=", "OPENAI_PROXY=")):
            print("   " + s)
        elif s.startswith(("OPENAI_API_KEY=", "MINIMAX_API_KEY=")):
            k, _, v = s.partition("=")
            print(f"   {k}={v[:8]}…（{len(v)} 位）")


def main() -> int:
    args = [a for a in sys.argv[1:]]
    lines = read_lines()
    if not args or args[0] in ("--show", "-s"):
        show(lines)
        print("\n   可用: python switch_model.py minimax|openai [模型名]")
        return 0

    name = args[0].lower()
    if name not in PRESETS:
        print(f"   不认识：{name}（可选 minimax / openai）")
        return 2

    cfg = dict(PRESETS[name])
    if len(args) > 1:
        cfg["MODEL"] = args[1]
    for k, v in cfg.items():
        lines = setkv(lines, k, v)
    ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"   已切到 {name}：{cfg['MODEL']}")
    show(lines)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
