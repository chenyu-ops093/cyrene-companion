"""每轮对话的执行轨迹（trace）。

- 每一轮对话都会生成一个 turn_id，本轮的所有事件都带同一个 turn_id。
- 事件追加写入 trace.jsonl（JSONL，一行一个 JSON），超过 8MB 自动轮转。
- 写 trace 的任何异常都被吞掉：trace 是「旁路」，绝不能影响对话本身。
"""

from __future__ import annotations

import datetime
import json
import os
import threading
import uuid

import config

_LOCK = threading.Lock()
_MAX_BYTES = 8 * 1024 * 1024

# 允许测试时替换 trace 文件（selfcheck 用临时文件，不碰真实 trace.jsonl）
TRACE_PATH = None


def _trace_path():
    return TRACE_PATH or config.TRACE_FILE


def new_turn_id() -> str:
    """生成一个可读的轮次 ID，例如 20261012-215912-a1b2c3。"""
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    return f"{stamp}-{uuid.uuid4().hex[:6]}"


def now_str() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _rotate_if_needed(path) -> None:
    try:
        if path.is_file() and path.stat().st_size > _MAX_BYTES:
            os.replace(path, str(path) + ".1")
    except OSError:
        pass


def log_event(record: dict, turn_id: str | None = None) -> dict:
    """追加一条 trace，并返回真正落盘的那条记录（方便 UI 直接展示）。"""
    payload: dict = {"timestamp": now_str()}
    if turn_id:
        payload["turn_id"] = turn_id
    try:
        if isinstance(record, dict):
            payload.update(record)
        else:
            payload["record"] = repr(record)
    except Exception:
        payload["record"] = repr(record)

    try:
        path = _trace_path()
        with _LOCK:
            _rotate_if_needed(path)
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
    except Exception as exc:
        config.get_logger().warning("写入 trace 失败：%s", exc)
    return payload


def log_trace(step_data: dict) -> dict:
    """兼容旧代码：等价于 log_event。"""
    return log_event(step_data, turn_id=(step_data or {}).get("turn_id"))
