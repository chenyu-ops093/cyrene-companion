"""一条命令回答一个问题：我刚才是不是把东西改坏了。

    python check.py           快检（约 40 秒）：语法 → 核心导入 → 60 项离线自检
    python check.py --full    再加接口自检（会话 / 多用户隔离 / 流式）
    python check.py --list    只列出会跑什么

为什么要有它：以前改完代码，要记得分别去跑 selfcheck.py 和 api_selftest.py，
跑完还得自己看有没有红。现在一条命令，绿了就是绿了，红了就告诉你红在哪。

它不联网、不调用大模型、不花额度（对话部分都是假的）。
"""
from __future__ import annotations

import argparse
import os
import py_compile
import re
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
SKIP_DIRS = {"__pycache__", ".git", "node_modules", "dist", "_backups",
             "recover_210813", ".venv", "venv", "site-packages"}
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")

RESULTS: list[tuple[str, str, str]] = []


def record(name: str, ok: bool | None, detail: str = "") -> None:
    RESULTS.append((name, "PASS" if ok else ("WARN" if ok is None else "FAIL"), detail))


def run_py(args: list[str], timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], cwd=BASE, env=ENV,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


# ---------- 1. 语法 ----------
def step_syntax() -> None:
    targets = []
    for dirpath, dirnames, filenames in os.walk(BASE):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if fn.endswith((".py", ".pyw")):
                targets.append(os.path.join(dirpath, fn))
    bad = []
    for path in targets:
        try:
            py_compile.compile(path, doraise=True)
        except py_compile.PyCompileError as exc:
            bad.append(f"{os.path.relpath(path, BASE)}: {exc.msg.splitlines()[-1]}")
    if bad:
        record("语法", False, f"{len(bad)} 个文件编译失败；例：{bad[0]}")
    else:
        record("语法", True, f"{len(targets)} 个脚本全部可编译")


# ---------- 2. 核心模块能不能 import ----------
CORE = [
    "config", "json_store", "text_utils", "trace_log", "session_store",
    "memory_rag", "summary_manager", "context_builder", "chat_service",
    "intents", "boundary", "companion", "curiosity", "bookshelf",
    "simple_agent.agent", "api.main", "api.webui",
]


def step_imports() -> None:
    code = ("import sys\n"
            "mods = %r\n"
            "bad = []\n"
            "for m in mods:\n"
            "    try:\n"
            "        __import__(m)\n"
            "    except Exception as exc:\n"
            "        bad.append(f'{m}: {type(exc).__name__}: {exc}')\n"
            "print('BAD=' + repr(bad))\n") % (CORE,)
    proc = run_py(["-c", code], timeout=300)
    m = re.search(r"BAD=(\[.*\])", proc.stdout or "", re.S)
    if not m:
        record("核心导入", False, (proc.stderr or proc.stdout or "").strip()[-300:])
        return
    bad = eval(m.group(1))  # noqa: S307 - 自己跑出来的字面量
    record("核心导入", not bad,
           f"{len(CORE)} 个核心模块都进得来" if not bad else f"{len(bad)} 个进不来；例：{bad[0][:160]}")


# ---------- 3. 离线自检（60 项） ----------
def step_selfcheck() -> None:
    proc = run_py(["selfcheck.py"])
    out = (proc.stdout or "") + (proc.stderr or "")
    summary = re.search(r"共\s*(\d+)\s*项；.*?FAIL/ERROR\s*(\d+)", out)
    if not summary:
        record("离线自检", False, "selfcheck 没有输出汇总行，可能中途崩了")
        return
    total, failed = int(summary.group(1)), int(summary.group(2))
    if failed:
        fails = [ln.strip() for ln in out.splitlines()
                 if ln.strip().startswith(("FAIL", "ERROR"))]
        record("离线自检", False, f"{failed}/{total} 项红：" + " | ".join(fails[:3]))
    else:
        record("离线自检", True, f"{total} 项全绿")


# ---------- 4. 接口自检（--full 才跑） ----------
def step_api_selftest() -> None:
    proc = run_py(["api_selftest.py"], timeout=1200)
    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode == 0:
        record("接口自检", True, "接口 / 隔离 / 流式 通过")
    else:
        fails = [ln.strip() for ln in out.splitlines()
                 if ln.strip().startswith(("FAIL", "ERROR", "✗"))]
        record("接口自检", False, (fails[0] if fails else out.strip()[-200:]))


# ---------- 5. 文档有没有过期 ----------
def step_doc() -> None:
    root_py = [f for f in os.listdir(BASE)
               if f.endswith(".py") and os.path.isfile(os.path.join(BASE, f))]
    path = os.path.join(BASE, "docs", "仓库结构.md")
    if not os.path.exists(path):
        record("结构文档", None, "docs/仓库结构.md 不存在")
        return
    doc = open(path, encoding="utf-8", errors="replace").read()
    m = re.search(r"根目录现在有\s*(\d+)\s*个", doc)
    if not m:
        record("结构文档", None, "文档里没找到根目录文件数")
    elif int(m.group(1)) != len(root_py):
        record("结构文档", None,
               f"文档写 {m.group(1)} 个、实际 {len(root_py)} 个；跑 python tools/gen_structure.py")
    else:
        record("结构文档", True, f"与仓库一致（{len(root_py)} 个根 .py）")


def main() -> int:
    ap = argparse.ArgumentParser(description="整仓体检")
    ap.add_argument("--full", action="store_true", help="再加接口自检")
    ap.add_argument("--list", action="store_true", help="只列出会跑什么")
    ns = ap.parse_args()

    plan = ["语法", "核心导入", "离线自检"]
    if ns.full:
        plan.append("接口自检")
    plan.append("结构文档")

    if ns.list:
        print("会跑：" + " → ".join(plan))
        return 0

    print("=" * 52)
    print("昔涟 · 整仓体检")
    print("=" * 52)
    step_syntax()
    step_imports()
    step_selfcheck()
    if ns.full:
        step_api_selftest()
    step_doc()

    width = max(len(n) for n, _, _ in RESULTS)
    print("-" * 52)
    for name, status, detail in RESULTS:
        mark = {"PASS": "✅", "WARN": "⚠️ ", "FAIL": "❌"}[status]
        print(f"{mark} {name.ljust(width)}  {detail}")
    failed = sum(1 for _, s, _ in RESULTS if s == "FAIL")
    print("-" * 52)
    if failed:
        print(f"❌ {failed} 项没通过——先别提交。")
        return 1
    print("✅ 全绿。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
