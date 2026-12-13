"""发布前一把过：单元测试 + 自检 + 连续性指标。

    python tools/release_check.py          # 默认（约 1 分钟）
    python tools/release_check.py --fast   # 只跑单元测试
    python tools/release_check.py --full   # 再加多轮剧本回放（会调模型）

任何一项失败，退出码就是 1；可以直接当发布门用。
"""
from __future__ import annotations

import argparse
import os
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true", help="只跑单元测试")
    ap.add_argument("--full", action="store_true", help="再加多轮剧本回放（调模型）")
    args = ap.parse_args()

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
