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
import json
import os
import py_compile
import re
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
SKIP_DIRS = {"__pycache__", ".git", "node_modules", "dist", "_backups",
             "recover_210813", ".venv", "venv", "site-packages",
             # 打包缓存（下载的独立 Python），里面的 tcl 脚本不是我们的代码
             "build_cache", "xilian_offline"}
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")

# ---------- 先把"自己的输出"锁成 UTF-8（上面那行只管子进程） ----------
# 真控制台下 Python 走 WriteConsoleW，任何字符都打得出去；但一旦 stdout 被
# 重定向成文件/管道（`> out.txt`、`| more`、IDE 的 Run 窗口、启动器写日志），
# 编码会退回本地代码页 cp936，而 ✅ ⚠️ ❌ 不在 cp936 里 —— 第一个勾就
# UnicodeEncodeError，整份报告连带退出码 1 一起没了，看着像"代码改坏了"。
# errors="replace" 是最后一道保险：真出意外就退化成 ?，不许整个进程陪葬。
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass  # 流被替换过 / 没有 reconfigure：算了，别为了编码把自己崩了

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


# ---------- 1.5 名字检查：用了但没定义/没导入 ----------
def step_names() -> None:
    """编译不会报"忘了 import"，异常又常被 except 吞掉 —— 这一类只能静态查。"""
    try:
        out = subprocess.run(
            [sys.executable, os.path.join(BASE, "tools", "check_names.py")],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=BASE, timeout=180,
        )
    except Exception as exc:
        record("名字检查", False, f"跑不起来：{exc}")
        return
    tail = (out.stdout or "").strip().splitlines()
    last = tail[-1] if tail else ""
    if out.returncode == 0:
        record("名字检查", True, last or "没有可疑名字")
    else:
        first = next((ln.strip() for ln in tail if "L" in ln and "未定义" in ln), "")
        record("名字检查", False, first or last)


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


# ---------- 3.5 单元测试（tests/，离线、免费） ----------
def step_tests() -> None:
    proc = run_py(["-m", "unittest", "discover", "-s", "tests", "-t", "."], timeout=900)
    out = (proc.stdout or "") + (proc.stderr or "")
    ran = re.search(r"Ran (\d+) tests?", out)
    skipped = re.search(r"skipped=(\d+)", out)
    if proc.returncode != 0:
        fails = [ln.strip() for ln in out.splitlines()
                 if ln.strip().startswith(("FAIL:", "ERROR:"))]
        record("单元测试", False, " | ".join(fails[:2]) or (out.strip()[-200:] or "退出码非 0"))
        return
    detail = f"{ran.group(1) if ran else '?'} 条通过"
    if skipped:
        detail += f"，{skipped.group(1)} 条跳过"
    record("单元测试", True, detail)


# ---------- 4.5 评测（她有没有跑偏） ----------
EVAL_DIR = os.path.join(BASE, "scripts", "eval")
REPORTS = {
    "principles": ("principles_eval.py", "principles_eval_report.json"),
    "lore": ("lore_eval.py", "lore_eval_report.json"),
    "run_eval": ("run_eval.py", "eval_report.json"),
}


def _thresholds() -> dict:
    path = os.path.join(EVAL_DIR, "thresholds.json")
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def _report(name: str) -> dict:
    _, rel = REPORTS[name]
    path = os.path.join(BASE, rel)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def _pct(value) -> float:
    """'95.0%' / 95.0 / '95' -> 95.0"""
    if value is None:
        return 0.0
    return float(str(value).replace("%", "").strip() or 0)


def step_eval_run() -> None:
    """真跑三套评测。会调模型，慢且花钱——只有 --eval 才走这里。"""
    print("   评测要真调模型，预计 20-30 分钟，钱也会花；用 --eval-now 可以只看旧报告。")
    for name, (script, _) in REPORTS.items():
        path = os.path.join(EVAL_DIR, script)
        if not os.path.exists(path):
            record(f"评测:{name}", False, f"找不到 {script}")
            continue
        print(f"   正在跑 {script} …")
        proc = run_py([path], timeout=3600)
        if proc.returncode != 0:
            record(f"评测:{name}", False, (proc.stderr or proc.stdout or "")[-200:])
    step_eval_judge()


def step_eval_judge() -> None:
    """只按 thresholds.json 判已有报告，不调模型。"""
    th = _thresholds()

    p = _report("principles")
    if not p:
        record("评测:原则", None, "还没有 principles_eval_report.json")
    else:
        rate = float(p.get("judge_rate") or 0)
        kw = (p.get("keyword_passed") or 0) / max(1, p.get("total") or 1) * 100
        lo = float((th.get("principles") or {}).get("judge_rate_min", 90))
        kw_lo = float((th.get("principles") or {}).get("keyword_rate_min", 70))
        ok = rate >= lo and kw >= kw_lo
        record("评测:原则", ok,
               f"裁判 {rate:.0f}%（线 {lo:.0f}%）、关键词 {kw:.0f}%（线 {kw_lo:.0f}%）")

    lore = _report("lore")
    if not lore:
        record("评测:设定", None, "还没有 lore_eval_report.json")
    else:
        s = lore.get("summary") or {}
        hit = _pct(s.get("命中率"))
        fake = int(s.get("编造") or 0)
        leak = int(s.get("闲聊泄漏") or 0)
        cf = th.get("lore") or {}
        ok = (hit >= float(cf.get("命中率_min", 80)) and fake <= int(cf.get("编造_max", 1))
              and leak <= int(cf.get("闲聊泄漏_max", 1)))
        record("评测:设定", ok,
               f"命中 {hit:.0f}%（线 {cf.get('命中率_min', 80)}%）、编造 {fake}、闲聊泄漏 {leak}")

    ev = _report("run_eval")
    if not ev:
        record("评测:全链路", None, "还没有 eval_report.json")
    else:
        total = int(ev.get("total") or 0)
        crashed = int(ev.get("crashed") or 0)
        ratio = (ev.get("completed") or 0) / max(1, total)
        cf = th.get("run_eval") or {}
        ok = crashed <= int(cf.get("crashed_max", 0)) and ratio >= float(cf.get("completed_ratio_min", 0.95))
        record("评测:全链路", ok,
               f"{ev.get('completed')}/{total} 完成、崩 {crashed}、均耗时 {ev.get('avg_duration')}s")


def main() -> int:
    ap = argparse.ArgumentParser(description="整仓体检")
    ap.add_argument("--full", action="store_true", help="再加接口自检")
    ap.add_argument("--eval", dest="eval_run", action="store_true",
                    help="真跑三套评测（会真调模型、花钱、约 20-30 分钟）")
    ap.add_argument("--eval-now", dest="eval_judge", action="store_true",
                    help="不重跑，只按 thresholds.json 判已有报告（免费）")
    ap.add_argument("--list", action="store_true", help="只列出会跑什么")
    ns = ap.parse_args()

    plan = ["语法", "名字检查", "核心导入", "单元测试", "离线自检"]
    if ns.full:
        plan.append("接口自检")
    if ns.eval_run:
        plan.append("评测（重跑）")
    elif ns.eval_judge:
        plan.append("评测（判旧报告）")
    plan.append("结构文档")

    if ns.list:
        print("会跑：" + " → ".join(plan))
        return 0

    print("=" * 52)
    print("昔涟 · 整仓体检")
    print("=" * 52)
    step_syntax()
    step_names()
    step_imports()
    step_tests()
    step_selfcheck()
    if ns.full:
        step_api_selftest()
    if ns.eval_run:
        step_eval_run()
    elif ns.eval_judge:
        step_eval_judge()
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
