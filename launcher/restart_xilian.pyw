"""昔涟 · 一键重启（无黑框）。

改完代码后最常用：先静默关掉正在跑的实例，再重新启动并打开浏览器。
避免出现「进程里还是旧模块」那种奇怪的报错。

双击桌面上的「重启昔涟」即可。
"""

from __future__ import annotations

import importlib.util
import sys
from importlib.machinery import SourceFileLoader
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_module(name: str, filename: str):
    """按路径加载同目录下的 .pyw（.pyw 不在 importlib 的默认后缀里，所以显式指定 loader）。"""
    loader = SourceFileLoader(name, str(HERE / filename))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    loader.exec_module(module)
    return module


def main() -> int:
    stop = load_module("xilian_stop", "stop_xilian.pyw")
    start = load_module("xilian_start", "start_xilian.pyw")

    # 透传参数：--port 8603 指定端口、--no-browser 不打开浏览器（测试用）
    passthrough = [arg for arg in sys.argv[1:] if arg in ("--port", "--no-browser")]
    if "--port" in sys.argv:
        index = sys.argv.index("--port")
        if index + 1 < len(sys.argv):
            passthrough = ["--port", sys.argv[index + 1]] + [a for a in passthrough if a == "--no-browser"]

    stop.log("=== 一键重启：先关闭旧实例 ===")
    sys.argv = ["stop_xilian.pyw", "--silent", *passthrough]
    stop.main()

    stop.log("=== 一键重启：启动新实例 ===")
    sys.argv = ["start_xilian.pyw", *passthrough]
    return start.main()


if __name__ == "__main__":
    sys.exit(main())
