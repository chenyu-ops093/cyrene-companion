"""发布前一把过：单元测试 + 自检 + 连续性指标。

    python tools/release_check.py              # 默认（约 1 分钟）
    python tools/release_check.py --fast       # 只跑单元测试
    python tools/release_check.py --full       # 再加多轮剧本回放（会调模型）
    python tools/release_check.py --imports-only  # 只跑 import 一致性检查（<5s）

任何一项失败，退出码就是 1；可以直接当发布门用。
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run(name: str, cmd: list[str], timeout: int = 300) -> bool:
    started = time.time()
    # 发布门必须离线：任何一项为了下载 embedding 模型卡住，都算失败而不是挂死
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "XILIAN_NO_EMBED": "1"}
    kwargs: dict = {
        "cwd": str(ROOT),
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "env": env,
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(cmd, **kwargs)  # noqa: S603
    except Exception as exc:
        print(f"[FAIL] {name}：起不来（{exc}）")
        return False

    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        # 只 kill 直接子进程不够：unittest 可能还有孙进程攥着管道。
        # Windows 用 taskkill /T，其它平台杀进程组，避免发布门自己被挂住。
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                )
            else:
                os.killpg(os.getpgid(proc.pid), 9)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            proc.communicate(timeout=10)
        except Exception:
            pass
        print(f"[FAIL] {name}：超过 {timeout}s 未结束（可能卡在模型下载/网络）")
        return False
    except Exception as exc:
        print(f"[FAIL] {name}：运行失败（{exc}）")
        return False

    cost = time.time() - started
    ok = proc.returncode == 0
    print(f"[{'PASS' if ok else 'FAIL'}] {name}（{cost:.1f}s）")
    if not ok:
        tail = ((stdout or "") + "\n" + (stderr or "")).strip().splitlines()[-25:]
        for line in tail:
            print("    " + line)
    return ok


# distribution 名 → 实际 import 名（同名的大多不用列，只列改过名的）
DIST_IMPORT_ALIASES = {
    "pillow": {"PIL"},
    "beautifulsoup4": {"bs4"},
    "python-dotenv": {"dotenv"},
    "python-docx": {"docx"},
}
# requirements_min.txt 里每个包对应哪些"可 import 的顶层名"
def _declared_imports(requirements_text: str) -> set[str]:
    declared: set[str] = set()
    for line in requirements_text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        dist = line.split("==")[0].split(">=")[0].split(">")[0].split("<")[0].split("~=")[0].strip()
        if not dist:
            continue
        if dist in DIST_IMPORT_ALIASES:
            declared |= DIST_IMPORT_ALIASES[dist]
        else:
            declared.add(dist)
    return declared


def check_imports() -> None:
    """扫根目录 *.py 和 simple_agent/*.py 的顶层 import，分三组打印：

        标准库 / 项目内模块 / 第三方

    第三方逐个标 [在清单] / [缺失]（不可 requirements_min.txt 比对）。只报告，不改清单。
    """
    import keyword

    stdlib = set(sys.stdlib_module_names)
    root_mods = {p.stem for p in ROOT.glob("*.py")}
    pkgs = {d.name for d in ROOT.iterdir() if d.is_dir() and (d / "__init__.py").is_file()}
    in_project = root_mods | pkgs

    req_path = ROOT / "requirements_min.txt"
    if not req_path.is_file():
        print("[FAIL] import 一致性：找不到 requirements_min.txt")
        return
    declared = _declared_imports(req_path.read_text(encoding="utf-8", errors="replace"))

    all_names: set[str] = set()
    for d in (ROOT, ROOT / "simple_agent"):
        for f in sorted(d.glob("*.py")):
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                m = re.match(r"^(?:import|from)\s+([A-Za-z_][A-Za-z0-9_]*)\b", line.strip())
                if m and m.group(1) not in keyword.kwlist:
                    all_names.add(m.group(1))

    std_used = sorted(n for n in all_names if n in stdlib)
    proj_used = sorted(n for n in all_names if n in in_project and n not in stdlib)
    third = sorted(n for n in all_names if n not in stdlib and n not in in_project)

    # 第三方按是否在清单里分两组
    in_list = [n for n in third if n in declared]
    missing = [n for n in third if n not in declared]

    print("=== import 一致性 ===")
    print(f"标准库（{len(std_used)}）：", ", ".join(std_used) or "（无）")
    print(f"项目内模块（{len(proj_used)}）：", ", ".join(proj_used) or "（无）")
    print(f"第三方（{len(third)}）：")
    for n in in_list:
        print(f"    - {n}  [在清单]")
    for n in missing:
        label = (
            "项目内模块"
            if (ROOT / f"{n}.py").is_file() or (ROOT / n / "__init__.py").is_file()
            else "疑似第三方"
        )
        print(f"    - {n}  [缺失] ({label})")
    if missing:
        print(f"[WARN] 有 {len(missing)} 个顶层 import 不在 requirements_min.txt 里（只报告，不自动改）")

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true", help="只跑单元测试")
    ap.add_argument("--full", action="store_true", help="再加多轮剧本回放（调模型）")
    ap.add_argument("--imports-only", action="store_true", help="只跑 import 一致性检查")
    args = ap.parse_args()

    if args.imports_only:
        check_imports()
        return 0

    checks: list[tuple[str, list[str], int]] = [
        (
            "单元测试",
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."],
            180,
        ),
    ]
    if not args.fast:
        checks.append(("离线自检", [sys.executable, "selfcheck.py"], 240))
        metrics = ROOT / "scripts" / "eval" / "continuity_metrics.py"
        if metrics.is_file():
            checks.append(("连续性指标", [sys.executable, str(metrics)], 120))
    if args.full:
        replay = ROOT / "scripts" / "eval" / "continuity_replay.py"
        if replay.is_file():
            checks.append(("多轮剧本回放", [sys.executable, str(replay)], 600))

    results = [_run(name, cmd, timeout) for name, cmd, timeout in checks]
    print()
    if all(results):
        print(f"发布检查通过：{len(results)} 项")
        return 0
    print(f"发布检查未通过：{sum(1 for x in results if not x)} / {len(results)} 项失败")
    return 1


if __name__ == "__main__":
    sys.exit(main())
