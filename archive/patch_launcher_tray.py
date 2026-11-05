"""启动器小修：发现应用已在跑时，如果托盘也没了，就把托盘拉起来（幂等）。

原来：只要 8501 有响应，启动器就"只打开浏览器"然后退出 —— 托盘挂了也不会补，
导致"她自己逛/主动关心"整个停掉（2026-10-22 踩到）。
"""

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

from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
FILE = BASE / "launcher" / "start_xilian.pyw"

OLD = '''        log(f"发现已在运行的实例：{port}，只打开浏览器")
        if not no_browser:
            open_browser(port)
        return 0'''

NEW = '''        log(f"发现已在运行的实例：{port}")
        # 应用活着，但托盘可能挂了（托盘负责"她自己逛"和"主动关心"）→ 补起来
        tray_ok = False
        try:
            import socket as _socket

            with _socket.create_connection(("127.0.0.1", 8799), timeout=1):
                tray_ok = True
        except Exception:
            tray_ok = False
        if not tray_ok:
            try:
                import subprocess
                import sys

                tray = Path(__file__).with_name("tray.pyw")
                subprocess.Popen(
                    [sys.executable.replace("python.exe", "pythonw.exe"), str(tray)],
                    cwd=str(tray.parent.parent),
                    creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
                )
                log("托盘没在跑，已顺手拉起")
            except Exception as exc:
                log(f"拉起托盘失败（不影响使用）：{exc}")
        if not no_browser:
            open_browser(port)
        return 0'''


def main() -> int:
    t = FILE.read_text(encoding="utf-8")
    if "托盘没在跑，已顺手拉起" in t:
        print("   已经修过，跳过")
        return 0
    assert OLD in t, "找不到'发现已在运行的实例'分支"
    FILE.write_text(t.replace(OLD, NEW, 1), encoding="utf-8")
    print("   启动器已修：应用在跑但托盘挂了 → 自动补托盘")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
