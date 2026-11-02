"""客户端错误上报：小程序里任何请求失败，自动落到服务端，方便我这边定位"别人的 bug"。

原则
- **只记错误本身**：接口、错误文字、时间、设备；**不记聊天内容**（隐私边界）。
- 永不抛异常、永不阻塞：上报失败就静静放弃，绝不影响用户。
- 写 JSONL 到 `config.REPORTS_FILE`（云端在 /data 上，重部署不丢），超过 1MB 自动轮转。
- 查看需要管理密钥（`XILIAN_ADMIN_KEY`），没配密钥时接口直接 404，什么都不暴露。
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

import config

REPORTS_FILE = config.REPORTS_FILE
MAX_BYTES = 1024 * 1024        # 超过 1MB 就轮转
KEEP_BACKUPS = 2
_logger = config.get_logger()


def _rotate_if_needed() -> None:
    try:
        if not REPORTS_FILE.is_file() or REPORTS_FILE.stat().st_size < MAX_BYTES:
            return
        for index in range(KEEP_BACKUPS, 0, -1):
            src = REPORTS_FILE.with_suffix(f".{index}.jsonl")
            dst = REPORTS_FILE.with_suffix(f".{index + 1}.jsonl")
            if src.is_file():
                if index == KEEP_BACKUPS:
                    src.unlink(missing_ok=True)
                else:
                    os.replace(src, dst)
        os.replace(REPORTS_FILE, REPORTS_FILE.with_suffix(".1.jsonl"))
    except Exception as exc:
        _logger.warning("错误上报文件轮转失败：%s", exc)


def report(
    kind: str,
    path: str,
    message: str,
    detail: str | None = None,
    owner: str | None = None,
    device: str | None = None,
) -> bool:
    """记一条客户端错误。成功返回 True。"""
    try:
        record = {
            "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "kind": (kind or "error")[:32],
            "path": (path or "")[:200],
            "message": (message or "")[:500],
            "detail": (detail or "")[:2000],
            "owner": (owner or "")[:128],
            "device": (device or "")[:64],
        }
        REPORTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        _rotate_if_needed()
        with REPORTS_FILE.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        # 同时也进日志：云托管「运行日志」里能直接看到
        _logger.warning("客户端错误上报 | %s | %s | %s", record["kind"], record["path"], record["message"][:120])
        return True
    except Exception as exc:
        _logger.warning("写错误上报失败（忽略）：%s", exc)
        return False


def tail(lines: int = 50) -> list[dict]:
    """读最近 N 条（新的在后）。"""
    try:
        if not REPORTS_FILE.is_file():
            return []
        raw = REPORTS_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception as exc:
        _logger.warning("读取错误上报失败：%s", exc)
        return []

    out: list[dict] = []
    for line in raw[-max(1, min(int(lines), 500)):]:
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
            if isinstance(item, dict):
                out.append(item)
        except Exception:
            continue
    return out


def stats() -> dict:
    try:
        size = REPORTS_FILE.stat().st_size if REPORTS_FILE.is_file() else 0
    except Exception:
        size = 0
    return {"file": str(REPORTS_FILE), "bytes": size, "exists": Path(REPORTS_FILE).is_file()}
