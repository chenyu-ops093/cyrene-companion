"""昔涟 · 桌面启动器（无黑框）。

双击桌面图标即可（本质是 pythonw 运行本文件）：

1. 先在 8501~8510 里找「已经在运行的昔涟」——找到就直接打开浏览器，绝不重复启动；
2. 否则挑一个空闲端口，用 pythonw 静默启动 streamlit：
   日志 -> logs/streamlit.log，进程号 -> logs/streamlit.pid（给「关闭昔涟」用）；
3. 等服务就绪后自动打开默认浏览器（不会弹命令行窗口）；
4. 任何失败都会弹出 Windows 消息框并告诉你去看哪个日志。

测试用参数：--no-browser 不打开浏览器 / --port 8509 指定端口
"""

from __future__ import annotations

import ctypes
import os
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = BASE_DIR / "logs"
STREAMLIT_LOG = LOG_DIR / "streamlit.log"
LAUNCHER_LOG = LOG_DIR / "launcher.log"
PID_FILE = LOG_DIR / "streamlit.pid"
PORT_RANGE = range(8501, 8511)
CREATE_NO_WINDOW = 0x08000000
WAIT_SECONDS = 90


def open_utf8_log(path: Path, fix_bom: bool = True):
    """日志统一用 UTF-8（新建时带 BOM），这样记事本 / PowerShell 都能正确显示中文。

    fix_bom=False 用于 streamlit 自己的日志：那个文件句柄在子进程手里，不能重写。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        return path.open("w", encoding="utf-8-sig")
    if fix_bom:
        try:
            with path.open("rb") as raw:
                has_bom = raw.read(3) == b"\xef\xbb\xbf"
            if not has_bom:
                path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
        except Exception:
            pass
    return path.open("a", encoding="utf-8")


def log(message: str) -> None:
    try:
        with open_utf8_log(LAUNCHER_LOG) as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")
    except Exception:
        pass


def notify(message: str, title: str = "昔涟") -> None:
    """弹消息框提示。用 MessageBoxTimeoutW（带超时），避免在无人值守/无桌面环境下卡住。"""
    try:
        ctypes.windll.user32.MessageBoxTimeoutW(0, message, title, 0x40, 0, 15000)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.MessageBoxW(0, message, title, 0x40)
    except Exception:
        pass


def http_health(port: int, timeout: float = 1.5) -> bool:
    """探测端口上是不是一个活着的 Streamlit 服务（/_stcore/health 返回 ok）。"""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
            sock.sendall(b"GET /_stcore/health HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n")
            data = sock.recv(1024).decode("utf-8", "replace")
        first_line = data.splitlines()[0] if data.splitlines() else ""
        return "200" in first_line and "ok" in data.lower()
    except Exception:
        return False


def port_is_free(port: int) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False


def pythonw() -> str:
    """优先用 pythonw.exe：它天生没有控制台窗口。"""
    exe = Path(sys.executable or "python.exe")
    candidate = exe.with_name("pythonw.exe")
    return str(candidate if candidate.is_file() else exe)


def open_browser(port: int) -> None:
    try:
        webbrowser.open(f"http://127.0.0.1:{port}")
    except Exception as exc:
        log(f"打开浏览器失败：{exc}")


def main() -> int:
    args = sys.argv[1:]
    no_browser = "--no-browser" in args
    forced_port = None
    if "--port" in args:
        try:
            forced_port = int(args[args.index("--port") + 1])
        except (IndexError, ValueError):
            forced_port = None

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log(f"启动器运行，参数={args}")

    # 1) 已经有实例在跑？直接打开浏览器
    for port in ([forced_port] if forced_port else list(PORT_RANGE)):
        if port and http_health(port):
            log(f"发现已在运行的实例：{port}，只打开浏览器")
            if not no_browser:
                open_browser(port)
            return 0

    # 2) 挑一个空闲端口
    port = forced_port
    if not port:
        for candidate in PORT_RANGE:
            if port_is_free(candidate):
                port = candidate
                break
    if not port:
        notify("8501~8510 都被占用了，没找到空闲端口。\n请先关掉其它程序再试一次。")
        return 1

    # 3) 静默启动 streamlit
    #    启动前先修补 favicon（把 Streamlit 写死的 32×32 换成本地 256 图标）——
    #    幂等，将来升级 Streamlit 覆盖了文件，这里会自动修回来。
    try:
        sys.path.insert(0, str(BASE_DIR / "launcher"))
        import patch_favicon

        log("favicon 修补: " + str(patch_favicon.patch(verbose=False)))
    except Exception as exc:
        log(f"favicon 修补失败（不影响启动）：{exc}")

    cmd = [
        pythonw(),
        "-m",
        "streamlit",
        "run",
        str(BASE_DIR / "app.py"),
        "--server.port",
        str(port),
        "--server.headless",
        "true",
        "--browser.gatherUsageStats",
        "false",
        # 关掉文件监视与"保存即重跑"：像桌面程序一样稳定，不会聊到一半自己重跑
        "--server.fileWatcherType",
        "none",
        "--server.runOnSave",
        "false",
        # 允许 Streamlit 直接对外提供 ./static 里的文件（给任务栏图标用大尺寸图标）
        "--server.enableStaticServing",
        "true",
    ]
    log("启动命令：" + " ".join(cmd))
    child_env = dict(os.environ)
    child_env["PYTHONIOENCODING"] = "utf-8"  # 让 streamlit 的日志也是 UTF-8，中文不乱码
    child_env["PYTHONUTF8"] = "1"
    try:
        with open_utf8_log(STREAMLIT_LOG, fix_bom=False) as stream_log:
            stream_log.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} 启动，端口 {port} =====\n")
            stream_log.flush()
            proc = subprocess.Popen(
                cmd,
                cwd=str(BASE_DIR),
                stdout=stream_log,
                stderr=subprocess.STDOUT,
                creationflags=CREATE_NO_WINDOW,
                close_fds=True,
                env=child_env,
            )
    except Exception as exc:
        log(f"启动失败：{exc}")
        notify(f"启动失败：{exc}\n\n日志：{STREAMLIT_LOG}")
        return 1

    try:
        PID_FILE.write_text(str(proc.pid), encoding="utf-8")
    except OSError:
        pass

    # 4) 等服务就绪
    deadline = time.time() + WAIT_SECONDS
    while time.time() < deadline:
        if proc.poll() is not None:
            log("子进程提前退出")
            notify(
                "启动时进程退出了，多半是依赖或配置问题。\n\n"
                f"请把这份日志发给我：\n{STREAMLIT_LOG}"
            )
            return 1
        if http_health(port):
            log(f"服务已就绪：http://127.0.0.1:{port}")
            if not no_browser:
                open_browser(port)
            return 0
        time.sleep(0.6)

    log("等待超时")
    notify(f"等了 {WAIT_SECONDS} 秒还没启动完成。\n\n可以看看日志：\n{STREAMLIT_LOG}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
