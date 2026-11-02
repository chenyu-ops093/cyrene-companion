"""昔涟 · 关闭器（无黑框）。

双击桌面上的「关闭昔涟」即可：
1. 优先用 logs/streamlit.pid 里的进程号精确结束（连子进程一起）；
2. 找不到 pid 文件时，用 netstat 在 8501~8510 里找处于 LISTENING 的 PID 再结束；
3. 结束后再探测一次端口，确认真的关掉了，并弹消息框告诉你结果。
"""

from __future__ import annotations

import ctypes
import socket
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = BASE_DIR / "logs"
PID_FILE = LOG_DIR / "streamlit.pid"
LAUNCHER_LOG = LOG_DIR / "launcher.log"
PORT_RANGE = list(range(8501, 8511))
CREATE_NO_WINDOW = 0x08000000
SILENT = False  # 带 --silent 时不弹消息框（给「重启昔涟」用）


def open_utf8_log(path: Path, fix_bom: bool = True):
    """日志统一用 UTF-8（新建时带 BOM），这样记事本 / PowerShell 都能正确显示中文。"""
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
            f.write(f"[{__import__('time').strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")
    except Exception:
        pass


def notify(message: str, title: str = "昔涟") -> None:
    """弹消息框提示。用 MessageBoxTimeoutW（带超时），避免在无人值守/无桌面环境下卡住。"""
    if SILENT:
        log(f"（静默提示）{message}")
        return
    try:
        ctypes.windll.user32.MessageBoxTimeoutW(0, message, title, 0x40, 0, 15000)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.MessageBoxW(0, message, title, 0x40)
    except Exception:
        pass


def http_health(port: int, timeout: float = 1.2) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
            sock.sendall(b"GET /_stcore/health HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n")
            data = sock.recv(1024).decode("utf-8", "replace")
        first_line = data.splitlines()[0] if data.splitlines() else ""
        return "200" in first_line and "ok" in data.lower()
    except Exception:
        return False


def running_ports(ports: list[int]) -> list[int]:
    return [port for port in ports if http_health(port)]


def kill_pid(pid: int) -> bool:
    try:
        result = subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            creationflags=CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return result.returncode == 0
    except Exception as exc:
        log(f"taskkill {pid} 失败：{exc}")
        return False


def pids_listening(ports: list[int]) -> list[int]:
    """用 netstat 找监听指定端口的进程号（输出重定向到临时文件，不用管道）。"""
    tmp = LOG_DIR / "netstat.tmp"
    text = ""
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with tmp.open("w", encoding="utf-8", errors="replace") as handle:
            subprocess.run(
                ["netstat", "-ano", "-p", "TCP"],
                stdout=handle,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
            )
        text = tmp.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        log(f"netstat 失败：{exc}")
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass

    found: list[int] = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[0].upper() == "TCP" and parts[3].upper() == "LISTENING":
            local = parts[1]
            if any(local.endswith(f":{port}") for port in ports):
                try:
                    pid = int(parts[4])
                except ValueError:
                    continue
                if pid not in found:
                    found.append(pid)
    return found


def main() -> int:
    global SILENT
    if "--silent" in sys.argv:
        SILENT = True

    # --port 只关指定端口（测试或多实例时用）；不带参数就扫 8501~8510
    ports = PORT_RANGE
    if "--port" in sys.argv:
        try:
            ports = [int(sys.argv[sys.argv.index("--port") + 1])]
        except (IndexError, ValueError):
            ports = PORT_RANGE

    ports_before = running_ports(ports)
    if not ports_before:
        if ports == PORT_RANGE:
            PID_FILE.unlink(missing_ok=True)
        notify("昔涟现在没有在运行哦~")
        return 0

    # 先弄清到底哪些进程在监听这些端口（避免误杀无关进程）
    target_pids = pids_listening(ports)
    killed: list[int] = []

    # 1) pid 文件里记录的进程如果正好在目标里，优先用它（taskkill /T 连子进程一起）
    if PID_FILE.is_file():
        try:
            pid = int(PID_FILE.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            pid = 0
        if pid and pid in target_pids and kill_pid(pid):
            killed.append(pid)
            target_pids.remove(pid)
        if ports == PORT_RANGE:
            PID_FILE.unlink(missing_ok=True)

    # 2) 其余的按 netstat 结果关掉
    for pid in target_pids:
        if kill_pid(pid):
            killed.append(pid)

    still = running_ports(ports)
    if still:
        log(f"关闭失败，仍在运行：{still}")
        notify(f"没能完全关掉，端口 {still} 还在监听。\n可以打开任务管理器结束 pythonw.exe。")
        return 1

    log(f"已关闭端口 {ports_before}，结束的进程：{killed}")
    notify("昔涟已经休息啦，下次见♪")
    return 0


if __name__ == "__main__":
    sys.exit(main())
