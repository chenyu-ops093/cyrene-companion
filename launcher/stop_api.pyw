"""昔涟 · 关闭接口服务（无黑框）。

优先用 logs/api.pid 精确结束；找不到就用 netstat 在 8787~8796 里找监听进程。
只影响接口服务，不会碰到桌面版（8501）那套。
"""

from __future__ import annotations

import ctypes
import socket
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = BASE_DIR / "logs"
PID_FILE = LOG_DIR / "api.pid"
LAUNCHER_LOG = LOG_DIR / "launcher.log"
PORT_RANGE = list(range(8787, 8797))
CREATE_NO_WINDOW = 0x08000000
SILENT = False


def open_utf8_log(path: Path, fix_bom: bool = True):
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
        with open_utf8_log(LAUNCHER_LOG) as handle:
            handle.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [api] {message}\n")
    except Exception:
        pass


def notify(message: str, title: str = "昔涟 接口服务") -> None:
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


def api_ready(port: int, timeout: float = 1.2) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
            sock.sendall(b"GET /api/health HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n")
            data = sock.recv(2048).decode("utf-8", "replace")
        first_line = data.splitlines()[0] if data.splitlines() else ""
        return "200" in first_line
    except Exception:
        return False


def running_ports(ports: list[int]) -> list[int]:
    return [port for port in ports if api_ready(port)]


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
    tmp = LOG_DIR / "netstat_api.tmp"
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
            if any(parts[1].endswith(f":{port}") for port in ports):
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

    ports = PORT_RANGE
    if "--port" in sys.argv:
        try:
            ports = [int(sys.argv[sys.argv.index("--port") + 1])]
        except (IndexError, ValueError):
            ports = PORT_RANGE

    before = running_ports(ports)
    if not before:
        if ports == PORT_RANGE:
            PID_FILE.unlink(missing_ok=True)
        notify("接口服务现在没有在运行哦~")
        return 0

    target_pids = pids_listening(ports)
    killed: list[int] = []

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

    for pid in target_pids:
        if kill_pid(pid):
            killed.append(pid)

    still = running_ports(ports)
    if still:
        log(f"关闭失败，仍在运行：{still}")
        notify(f"没能完全关掉，端口 {still} 还在监听。")
        return 1

    log(f"已关闭接口服务，端口 {before}，结束进程 {killed}")
    notify("接口服务已关闭（桌面版不受影响）~")
    return 0


if __name__ == "__main__":
    sys.exit(main())
