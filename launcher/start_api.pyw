"""昔涟 · 接口服务启动器（无黑框）。

双击桌面「昔涟 接口版」即可：
1. 先在 8787~8796 里找「已经在跑的接口服务」——找到就直接打开浏览器，绝不重复启动；
2. 否则挑一个空闲端口，用 pythonw 静默启动 uvicorn：
   日志 -> logs/api.log，进程号 -> logs/api.pid（给「关闭接口服务」用）；
3. 等 /api/health 就绪后自动打开浏览器。

参数：
    --no-browser   不打开浏览器（自检用）
    --port 8788    指定端口
    --lan          监听 0.0.0.0（手机在同一局域网里可访问，首次会弹防火墙授权）
"""

from __future__ import annotations

import ctypes
import json
import os
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_DIR = BASE_DIR / "logs"
API_LOG = LOG_DIR / "api.log"
LAUNCHER_LOG = LOG_DIR / "launcher.log"
PID_FILE = LOG_DIR / "api.pid"
PORT_RANGE = range(8787, 8797)
CREATE_NO_WINDOW = 0x08000000
WAIT_SECONDS = 90


def open_utf8_log(path: Path, fix_bom: bool = True):
    """日志统一 UTF-8（新建带 BOM），记事本/PowerShell 都能正常显示中文。"""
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
    try:
        ctypes.windll.user32.MessageBoxTimeoutW(0, message, title, 0x40, 0, 15000)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.MessageBoxW(0, message, title, 0x40)
    except Exception:
        pass


def api_ready(port: int, timeout: float = 1.5) -> bool:
    """探测 /api/health（不依赖 requests，避免额外依赖）。"""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
            sock.sendall(b"GET /api/health HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n")
            chunks = []
            while True:
                data = sock.recv(4096)
                if not data:
                    break
                chunks.append(data)
                if len(b"".join(chunks)) > 8192:
                    break
        text = b"".join(chunks).decode("utf-8", "replace")
        if "200" not in (text.splitlines()[0] if text.splitlines() else ""):
            return False
        body = text.split("\r\n\r\n", 1)[-1]
        return bool(json.loads(body).get("ok"))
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


def _netstat_lines() -> list[str]:
    """netstat 输出重定向到临时文件再读（不用管道，兼容受限环境）。"""
    tmp = LOG_DIR / "netstat_port.tmp"
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with tmp.open("w", encoding="utf-8", errors="replace") as handle:
            subprocess.run(
                ["netstat", "-ano", "-p", "TCP"],
                stdout=handle,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
            )
        return tmp.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception as exc:
        log(f"netstat 失败：{exc}")
        return []
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def listener_host(port: int) -> str | None:
    """该端口监听在哪个地址：0.0.0.0 = 局域网可达；127.0.0.1 = 仅本机。"""
    for line in _netstat_lines():
        parts = line.split()
        if len(parts) >= 4 and parts[0].upper() == "TCP" and parts[3].upper() == "LISTENING":
            if parts[1].endswith(f":{port}"):
                return parts[1].rsplit(":", 1)[0]
    return None


def kill_port(port: int) -> bool:
    """结束监听该端口的进程（用于把"仅本机"切到"局域网"模式）。"""
    for line in _netstat_lines():
        parts = line.split()
        if len(parts) >= 5 and parts[0].upper() == "TCP" and parts[3].upper() == "LISTENING":
            if parts[1].endswith(f":{port}"):
                try:
                    pid = int(parts[4])
                except ValueError:
                    continue
                log(f"结束旧实例 pid={pid}（端口 {port}）")
                subprocess.run(
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    creationflags=CREATE_NO_WINDOW,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True
    return False


def lan_ips() -> list[str]:
    """本机局域网 IPv4 列表（手机要填的地址）。"""
    ips: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and ip not in ips and not ip.startswith(("127.", "169.254.")):
                ips.append(ip)
    except Exception:
        pass
    if not ips:
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            probe.connect(("8.8.8.8", 80))  # 只为让系统选出出口网卡，不会真的发包
            ips.append(probe.getsockname()[0])
            probe.close()
        except Exception:
            pass
    return ips


def pythonw() -> str:
    exe = Path(sys.executable or "python.exe")
    candidate = exe.with_name("pythonw.exe")
    return str(candidate if candidate.is_file() else exe)


def open_browser(port: int) -> None:
    try:
        webbrowser.open(f"http://127.0.0.1:{port}/")
    except Exception as exc:
        log(f"打开浏览器失败：{exc}")


def main() -> int:
    args = sys.argv[1:]
    no_browser = "--no-browser" in args
    lan = "--lan" in args
    forced_port = None
    if "--port" in args:
        try:
            forced_port = int(args[args.index("--port") + 1])
        except (IndexError, ValueError):
            forced_port = None

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log(f"启动器运行，参数={args}")

    # 1) 已有实例？
    for port in ([forced_port] if forced_port else list(PORT_RANGE)):
        if port and api_ready(port):
            bound = listener_host(port) or "?"
            if lan and bound in ("127.0.0.1", "localhost"):
                # 已有实例只绑本机，但这次要局域网可达 -> 结束它，继续往下重新启动
                log(f"{port} 上已有实例但只绑 {bound}，切换为局域网模式重启")
                kill_port(port)
                time.sleep(1.0)
                break
            log(f"发现已运行的接口服务：{port}（监听 {bound}）")
            if lan:
                ips = lan_ips()
                if ips and not no_browser:
                    notify("接口服务已经在跑（局域网模式）\n\n手机浏览器输入：\n" +
                           "\n".join(f"http://{ip}:{port}/" for ip in ips))
            if not no_browser:
                open_browser(port)
            return 0

    # 2) 挑端口
    port = forced_port
    if not port:
        for candidate in PORT_RANGE:
            if port_is_free(candidate):
                port = candidate
                break
    if not port:
        notify("8787~8796 都被占用了，没找到空闲端口。")
        return 1

    # 3) 静默启动 uvicorn
    host = "0.0.0.0" if lan else "127.0.0.1"
    cmd = [
        pythonw(),
        "-m",
        "uvicorn",
        "api.main:app",
        "--host",
        host,
        "--port",
        str(port),
        "--log-level",
        "info",
    ]
    log("启动命令：" + " ".join(cmd))
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    try:
        with open_utf8_log(API_LOG, fix_bom=False) as stream_log:
            stream_log.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} 启动接口服务，端口 {port} =====\n")
            stream_log.flush()
            proc = subprocess.Popen(
                cmd,
                cwd=str(BASE_DIR),
                stdout=stream_log,
                stderr=subprocess.STDOUT,
                creationflags=CREATE_NO_WINDOW,
                close_fds=True,
                env=env,
            )
    except Exception as exc:
        log(f"启动失败：{exc}")
        notify(f"启动失败：{exc}\n\n日志：{API_LOG}")
        return 1

    try:
        PID_FILE.write_text(str(proc.pid), encoding="utf-8")
    except OSError:
        pass

    # 4) 等就绪
    deadline = time.time() + WAIT_SECONDS
    while time.time() < deadline:
        if proc.poll() is not None:
            log("子进程提前退出")
            notify(
                "接口服务启动后立刻退出了，多半是依赖缺失（例如没装 fastapi）。\n\n"
                f"日志：\n{API_LOG}"
            )
            return 1
        if api_ready(port):
            log(f"接口服务已就绪：http://127.0.0.1:{port}/（监听 {listener_host(port) or '?'}）")
            if not no_browser:
                open_browser(port)
            if lan:
                ips = lan_ips()
                if ips:
                    log("手机访问：" + " / ".join(f"http://{ip}:{port}/" for ip in ips))
                    if not no_browser:
                        notify(
                            "接口服务已启动（局域网模式）\n\n"
                            "手机浏览器输入：\n" + "\n".join(f"http://{ip}:{port}/" for ip in ips) +
                            "\n\n（手机需与电脑连同一个 WiFi；首次可能弹防火墙，选允许）"
                        )
                else:
                    log("没找到局域网 IP，请用 ipconfig 查看")
            return 0
        time.sleep(0.5)

    log("等待超时")
    notify(f"等了 {WAIT_SECONDS} 秒还没起来。\n\n日志：{API_LOG}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
