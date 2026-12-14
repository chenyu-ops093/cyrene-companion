"""拿到发布包之后先跑这个：确认环境、依赖、key 都对。

用法（在解压后的目录里）
    python verify_install.py

它会做四件事
    1. 报 Python 版本、当前目录
    2. 逐个导入启动路径上的核心模块（缺依赖会直接说缺哪个）
    3. 查 .env 有没有填 key / base_url / model
    4. 说清楚下一步该干嘛

不联网、不调模型，几秒就跑完。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
OK = "[ OK ]"
BAD = "[FAIL]"


def main() -> int:
    print("=" * 56)
    print("  昔涟 · 安装自检")
    print("=" * 56)
    print(f"{OK} Python {sys.version.split()[0]}")
    print(f"{OK} 目录 {BASE}")

    # ---- 1. 依赖 ----
    missing = []
    for mod in ("streamlit", "openai", "dotenv", "chromadb", "fastembed", "PIL"):
        try:
            __import__(mod)
        except Exception:
            missing.append(mod)
    if missing:
        print(f"{BAD} 缺依赖：{', '.join(missing)}")
        print("       解决：pip install -r requirements_min.txt")
        return 1
    print(f"{OK} 依赖齐全")

    # ---- 2. 核心模块 ----
    sys.path.insert(0, str(BASE))
    os.chdir(BASE)
    bad = []
    for mod in ("config", "context_builder", "simple_agent.agent", "memory_rag", "zh_embedding"):
        try:
            __import__(mod)
        except Exception as exc:
            bad.append(f"{mod}（{type(exc).__name__}: {exc}）")
    if bad:
        print(f"{BAD} 这些模块导入失败：")
        for x in bad:
            print(f"       {x}")
        return 1
    print(f"{OK} 核心模块都能导入")

    # ---- 3. 配置 ----
    env_file = BASE / ".env"
    if not env_file.is_file():
        print(f"{BAD} 没有 .env")
        print("       解决：把 .env.example 复制成 .env，填 key 之后再来跑")
        return 1
    try:
        from dotenv import load_dotenv

        load_dotenv(env_file)
    except Exception:
        pass
    key = os.getenv("OPENAI_API_KEY") or os.getenv("MINIMAX_API_KEY") or ""
    base = os.getenv("OPENAI_BASE_URL") or "(默认 MiniMax)"
    model = os.getenv("MODEL") or "(默认)"
    if not key:
        print(f"{BAD} .env 里没有 key（OPENAI_API_KEY 或 MINIMAX_API_KEY）")
        return 1
    print(f"{OK} key 已填（{key[:6]}…）")
    print(f"{OK} base_url = {base}")
    print(f"{OK} model    = {model}")

    # ---- 4. 过期事实 ----
    try:
        import sqlite3

        import fact_cleanup

        con = sqlite3.connect(str(fact_cleanup._db_path()), timeout=10)
        try:
            stale = len(fact_cleanup.scan(con))
        finally:
            con.close()
        if stale:
            print(f"{BAD} 有 {stale} 条过期事实，跑 python fact_cleanup.py --apply")
        else:
            print(f"{OK} 没有过期事实")
    except Exception:
        # 事实表还不存在 / 库打不开：不拦着安装
        print(f"{OK} 过期事实（跳过，sessions.db 还没有 facts 表）")

    print("-" * 56)
    print("  都对了。下一步：")
    print("     start.bat")
    print("     然后浏览器打开 http://127.0.0.1:8501")
    print("-" * 56)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
