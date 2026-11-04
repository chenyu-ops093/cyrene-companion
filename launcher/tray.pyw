"""昔涟 · 桌面托盘版（双击桌面图标跑的就是这个）

做三件事
1. 确保后台的 Streamlit 服务在跑（没有就静默启动，端口固定 8501）
2. 打开一个**独立应用窗口**（Edge 的 --app 模式：没有地址栏/标签页，任务栏独立图标）
3. 常驻系统托盘：关闭窗口只是"藏起来"，点托盘图标就能再叫出来；按 Ctrl+Shift+X 也能随时唤起

为什么关掉窗口她还在
- 窗口（Edge 进程）和服务（Streamlit 进程）是分开的：关窗口 ≠ 关服务
- 所以托盘里点"退出"才会真正停掉服务

出错也看得见：所有异常都写到 logs/tray.log
"""

from __future__ import annotations

import os
import socket
import subprocess

import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
from winhide import quiet as _quiet
import sys
import threading
import time
import traceback
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
try:
    os.chdir(BASE_DIR)
except OSError:
    pass

LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = LOG_DIR / "tray.log"
LOCK_PORT = 8799          # 单实例锁：占住这个端口就说明已经开了一个
APP_PORT = 8501
HOTKEY = "ctrl+shift+x"
LOCK_FILE = LOG_DIR / "tray.pid"


def log(message: str) -> None:
    try:
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")
    except Exception:
        pass


def pythonw() -> str:
    """优先用 pythonw.exe（不弹黑框）。"""
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    return str(candidate if candidate.is_file() else exe)


# ---------------------------------------------------------------- 服务
def http_health(port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(
                f"GET /_stcore/health HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n".encode()
            )
            data = sock.recv(200).decode("utf-8", "ignore")
            return "200" in data.split("\r\n")[0] and "ok" in data.lower()
    except Exception:
        return False


def find_running_port() -> int | None:
    """并发探测所有候选端口（串行探 10 个端口会白等十几秒，这是"启动慢"的真正原因）。"""
    candidates = [APP_PORT] + [p for p in range(8501, 8511) if p != APP_PORT]
    results: dict[int, bool] = {}

    def probe(port: int) -> None:
        results[port] = http_health(port)

    threads = [threading.Thread(target=probe, args=(port,), daemon=True) for port in candidates]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=1.0)

    for port in candidates:
        if results.get(port):
            return port
    return None


def ensure_server(wait_seconds: int = 60) -> int:
    """确保服务在跑，返回端口；失败返回 0。"""
    port = find_running_port()
    if port:
        log(f"服务已在运行：{port}")
        return port

    log("服务没在跑，开始启动…")
    try:
        subprocess.Popen(
            [pythonw(), str(BASE_DIR / "launcher" / "start_xilian.pyw"), "--no-browser", "--port", str(APP_PORT)],
            cwd=str(BASE_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            close_fds=True,
        )
    except Exception as exc:
        log(f"启动服务失败：{exc}")
        return 0

    for _ in range(max(5, int(wait_seconds))):
        time.sleep(1)
        if http_health(APP_PORT):
            log(f"服务已就绪：{APP_PORT}")
            return APP_PORT
    log("等待服务超时")
    return 0


def stop_server() -> None:
    try:
        subprocess.run(
            [pythonw(), str(BASE_DIR / "launcher" / "stop_xilian.pyw"), "--silent"],
            cwd=str(BASE_DIR),
            timeout=30,
        )
        log("服务已停止")
    except Exception as exc:
        log(f"停止服务失败：{exc}")


# ---------------------------------------------------------------- 窗口
def open_window() -> None:
    try:
        sys.path.insert(0, str(BASE_DIR / "launcher"))
        import app_window

        result = app_window.open_window(f"http://127.0.0.1:{APP_PORT}")
        log(f"打开窗口：{result}")
    except Exception as exc:
        log(f"打开窗口失败：{exc}\n{traceback.format_exc()}")


# ---------------------------------------------------------------- 单实例
def already_running() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", LOCK_PORT), timeout=0.5):
            return True
    except Exception:
        return False


def hold_lock() -> socket.socket | None:
    """占住单实例端口。

    注意：Windows 的 SO_REUSEADDR 语义和 Linux 不同 —— 它允许**另一个进程**也绑同一端口，
    所以必须用 Windows 专属的 SO_EXCLUSIVEADDRUSE，否则重复启动会各开一个托盘（踩过的坑）。
    """
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", LOCK_PORT))
        sock.listen(1)
        return sock
    except Exception as exc:
        log(f"占用单实例端口失败（说明已有一个在跑）：{exc}")
        return None


def already_running() -> bool:
    """更可靠的单实例判断：先看 Windows 命名互斥体，再看端口。"""
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, "Global\\XilianTraySingleton")
        if handle and kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            return True
        # 拿到互斥体就留着（不要关），进程退出时系统自动释放
        globals()["_MUTEX_HANDLE"] = handle
    except Exception:
        pass
    try:
        with socket.create_connection(("127.0.0.1", LOCK_PORT), timeout=0.5):
            return True
    except Exception:
        return False


# ---------------------------------------------------------------- 主流程
def main() -> int:
    log("=" * 50)
    log("托盘版启动")

    # 已经有实例：只把窗口叫出来，然后退出
    if already_running():
        log("已有一个实例在运行，打开窗口后退出")
        port = find_running_port() or APP_PORT
        try:
            sys.path.insert(0, str(BASE_DIR / "launcher"))
            import app_window

            app_window.open_window(f"http://127.0.0.1:{port}")
        except Exception as exc:
            log(f"打开窗口失败：{exc}")
        return 0

    lock = hold_lock()
    if lock is None:
        log("拿不到单实例锁，退出")
        return 1
    try:
        LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass

    port = ensure_server()
    if not port:
        log("服务没起来，仍然尝试打开窗口（可能稍后就好）")

    open_window()

    # 全局热键（可选，装不上就跳过）
    hotkey_handle = None
    try:
        import keyboard

        hotkey_handle = keyboard.add_hotkey(HOTKEY, open_window)
        log(f"热键已启用：{HOTKEY}")
    except Exception as exc:
        log(f"热键不可用（不影响使用）：{exc}")

    # 托盘
    try:
        import pystray
        from PIL import Image
    except Exception as exc:
        log(f"缺少托盘依赖（pip install pystray）：{exc}")
        # 没有托盘也要能用：窗口开着，服务在跑
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return 0

    def icon_image() -> "Image.Image":
        # 优先用专门做的托盘图标（小尺寸锐化过，16~32px 也清楚）
        for name in ("tray_icon.png", "xilian_avatar.png", "logo.png"):
            path = BASE_DIR / "launcher" / name if name == "tray_icon.png" else BASE_DIR / name
            if path.is_file():
                try:
                    return Image.open(path).convert("RGBA").resize((64, 64), Image.LANCZOS)
                except Exception:
                    continue
        return Image.new("RGBA", (64, 64), (255, 182, 193, 255))

    def _icon_watch() -> None:
        """给 Edge 应用窗口补上她的图标（Edge 会把它重置回自己的）。"""
        try:
            import window_icon

            window_icon.watch(interval=4.0, rounds=120)
        except Exception:
            pass

    def on_open(icon, item) -> None:
        threading.Thread(target=open_window, daemon=True).start()
        if not getattr(on_open, "_icon_started", False):
            on_open._icon_started = True  # type: ignore[attr-defined]
            threading.Thread(target=_icon_watch, daemon=True).start()

    def on_restart(icon, item) -> None:
        def work() -> None:
            stop_server()
            time.sleep(1)
            ensure_server()
            open_window()

        threading.Thread(target=work, daemon=True).start()

    def on_logs(icon, item) -> None:
        try:
            os.startfile(str(LOG_DIR / "streamlit.log"))
        except Exception as exc:
            log(f"打开日志失败：{exc}")

    def on_quit(icon, item) -> None:
        def work() -> None:
            log("托盘退出：停止服务")
            try:
                if hotkey_handle is not None:
                    import keyboard

                    keyboard.remove_hotkey(hotkey_handle)
            except Exception:
                pass
            stop_server()
            try:
                LOCK_FILE.unlink(missing_ok=True)
            except OSError:
                pass
            icon.stop()

        threading.Thread(target=work, daemon=True).start()

    menu = pystray.Menu(
        pystray.MenuItem("打开昔涟", on_open, default=True),
        pystray.MenuItem(f"快捷键 {HOTKEY}", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("重启服务", on_restart),
        pystray.MenuItem("打开日志", on_logs),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出（关闭服务）", on_quit),
    )

    icon = pystray.Icon("xilian", icon_image(), "昔涟 · 点我打开", menu)

    # ---- 服务守护：Streamlit 挂了（比如内存紧张被杀）就自动拉回来 ----
    # 之前出现过"窗口显示 127.0.0.1 拒绝连接"的情况，就是因为服务被杀、托盘不知道。
    def server_guard() -> None:
        fail_rounds = 0
        restarts: list[float] = []
        while True:
            time.sleep(12)
            try:
                if http_health(APP_PORT, timeout=2.0):
                    fail_rounds = 0
                    continue
                fail_rounds += 1
                if fail_rounds < 2:      # 连续两次不健康才动手，避免误判
                    continue
                now = time.time()
                restarts = [t for t in restarts if now - t < 600]
                if len(restarts) >= 3:
                    log("服务反复挂掉（10 分钟内已重启 3 次），先不自动重启了")
                    fail_rounds = 0
                    continue
                log(f"检测到服务不可用（连续 {fail_rounds} 次），自动重启")
                restarts.append(now)
                stop_server()
                time.sleep(1)
                ensure_server(wait_seconds=45)
                fail_rounds = 0
            except Exception as exc:
                log(f"守护线程异常（忽略）：{exc}")

    threading.Thread(target=server_guard, daemon=True).start()

    # ---- 她的主动关心：每 10 分钟看一次要不要主动说句话 ----
    def care_loop() -> None:
        try:
            import companion
        except Exception as exc:
            log(f"主动关心不可用（跳过）：{exc}")
            return
        while True:
            time.sleep(600)
            try:
                result = companion.tick(notify=lambda text: icon.notify(text, "昔涟"))
                if result.get("sent"):
                    log(f"主动关心已发送（{result.get('reason')}）：{result.get('text')}")
                else:
                    log(f"主动关心跳过：{result.get('info', {}).get('why')}")
            except Exception as exc:
                log(f"主动关心异常（忽略）：{exc}")

    threading.Thread(target=care_loop, daemon=True).start()

    # ---- 她自己逛：每 5 分钟看一眼，每小时最多真正逛一次（睡眠/唤醒也能补上） ----
    def curiosity_loop() -> None:
        try:
            import curiosity
        except Exception as exc:
            log(f"逛一逛不可用（跳过）：{exc}")
            return
        last_slot = None
        while True:
            time.sleep(300)          # 5 分钟一醒：笔记本睡眠不会错过整点
            try:
                now = time.localtime()
                hour = now.tm_hour
                slot = f"{now.tm_year}{now.tm_mon:02d}{now.tm_mday:02d}-{hour:02d}"
                if not (10 <= hour <= 22):
                    last_slot = None   # 出了时间窗就重置，第二天照常
                    continue
                if slot == last_slot:
                    continue
                last_slot = slot
                result = curiosity.explore(notify=lambda text: icon.notify(text, "昔涟"))
                if result.get("ok"):
                    log(f"她分享了：《{(result.get('item') or {}).get('title')}》")
                elif result.get("skipped") in (None, "disabled"):
                    log(f"逛一逛跳过：{result.get('skipped')}")
                else:
                    log(f"这次没分享：{result.get('skipped')}")
            except Exception as exc:
                log(f"逛一逛异常（忽略）：{exc}")

    threading.Thread(target=curiosity_loop, daemon=True).start()

    # ---- 她每晚读一章（21:00 之后，一天一次） ----
    def books_loop() -> None:
        try:
            import bookshelf
        except Exception as exc:
            log(f"读书循环不可用（跳过）：{exc}")
            return
        while True:
            time.sleep(600)
            try:
                result = bookshelf.auto_read_tick(notify=lambda text: icon.notify(text, "昔涟"))
                if result.get("ok"):
                    log(f"她今晚读了：《{result.get('book')}》{result.get('chapter')}（{result.get('progress')}）")
            except Exception as exc:
                log(f"读书循环异常（忽略）：{exc}")

    threading.Thread(target=books_loop, daemon=True).start()

    # ---- QQ 桥 ----
    def qq_guard() -> None:
        import json

        cfg_file = BASE_DIR / "qq_bridge.json"
        if not cfg_file.is_file():
            return
        try:
            cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
        except Exception:
            return
        if not cfg.get("enabled", True):
            return
        port = int(cfg.get("port") or 8790)
        while True:
            time.sleep(120)
            try:
                if http_health(port):
                    continue
                log("QQ 桥没在跑，拉起来…")
                subprocess.Popen(
                    [pythonw(), str(BASE_DIR / "qq_bridge.py")],
                    cwd=str(BASE_DIR),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                    **_quiet(),  # 注意：_quiet() 已经带了 stdin=DEVNULL
                )
            except Exception as exc:
                log(f"QQ 桥拉起失败：{exc}")

    threading.Thread(target=qq_guard, daemon=True).start()

    log("托盘已就绪")
    try:
        icon.run()
    except Exception as exc:
        log(f"托盘运行异常：{exc}\n{traceback.format_exc()}")
    finally:
        try:
            lock.close()
        except Exception:
            pass
    log("托盘结束")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        log("未捕获异常：\n" + traceback.format_exc())
        sys.exit(1)
