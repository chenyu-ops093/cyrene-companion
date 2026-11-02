"""启动本地 TTS 服务（GPT-SoVITS），先查是否已在跑。

用 GPT-SoVITS 那个虚拟环境的 python 来跑（torch 在那边）。
"""

from __future__ import annotations

import socket
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = Path(r"C:\Users\Administrator\myagent")
PORT = 9880
TTS_PYTHON = Path(r"D:\XilianVoice\venv\Scripts\pythonw.exe")
SERVER = BASE_DIR / "voice_server.py"
LOG = BASE_DIR / "logs" / "tts_server.log"


def log(message: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as handle:
        handle.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")


def port_open(port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except Exception:
        return False


def main() -> int:
    if port_open(PORT):
        log(f"服务已在运行（{PORT}）")
        return 0
    if not TTS_PYTHON.is_file():
        log(f"找不到 GPT-SoVITS 的 python：{TTS_PYTHON}")
        return 1

    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as log_file:
        subprocess.Popen(
            [str(TTS_PYTHON), str(SERVER)],
            cwd=str(BASE_DIR),
            stdout=log_file,
            stderr=log_file,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "DETACHED_PROCESS", 0),
        )
    log("已启动 voice_server.py")

    deadline = time.time() + 90
    while time.time() < deadline:
        if port_open(PORT):
            log("端口已就绪")
            return 0
        time.sleep(1.5)
    log("启动超时")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
