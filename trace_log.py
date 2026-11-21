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

# read_events 的结果缓存：key = (路径, 大小, mtime_ns, 过滤条件…)
_READ_CACHE: dict = {}

# 允许测试时替换 trace 文件（selfcheck 用临时文件，不碰真实 trace.jsonl）
TRACE_PATH = None

# 轮次上下文：turn_id -> {session_id, owner}
# 为什么需要：全项目有十几处直接调 log_event(...) 只传 turn_id（heavy / boundary /
# proactive / api …），于是那些行在 trace 里没有 session_id，按会话回看时会漏掉。
# 这里在每轮开头 bind 一次，写日志时自动补齐 —— 调用方一个字都不用改。
_TURN_CTX: dict = {}
_TURN_CTX_MAX = 256


def bind_turn(turn_id: str | None, session_id=None, owner=None) -> None:
    """记住这一轮的会话与归属，后面的 log_event 自动带上（不传也能带上）。"""
    try:
        tid = str(turn_id or "")
        if not tid:
            return
        with _LOCK:
            if len(_TURN_CTX) >= _TURN_CTX_MAX:
                # 只留最近的一批：轮次上下文只是"补字段"，丢了不影响主流程
                for key in list(_TURN_CTX.keys())[: _TURN_CTX_MAX // 2]:
                    _TURN_CTX.pop(key, None)
            _TURN_CTX[tid] = {"session_id": session_id, "owner": owner}
    except Exception:
        pass


def turn_ctx(turn_id: str | None) -> dict:
    try:
        return dict(_TURN_CTX.get(str(turn_id or "")) or {})
    except Exception:
        return {}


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

    # 补齐会话/归属：调用方没传（或传了 None）就从本轮 bind 的记录里取
    try:
        if turn_id:
            ctx = _TURN_CTX.get(str(turn_id)) or {}
            if not payload.get("session_id") and ctx.get("session_id"):
                payload["session_id"] = ctx["session_id"]
            if not payload.get("owner") and ctx.get("owner"):
                payload["owner"] = ctx["owner"]
    except Exception:
        pass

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


def read_events(
    session_id: str | None = None,
    turn_id: str | None = None,
    limit: int = 50,
    max_bytes: int = 4 * 1024 * 1024,
) -> list[dict]:
    """读回最近的轨迹（按会话或轮次过滤）。

    只读文件末尾 max_bytes，避免 trace.jsonl 长大后把内存吃满；
    越界会丢掉半行，所以先读一行丢弃。

    结果按「文件大小 + mtime」缓存：UI 在每次重跑都会读一次，8MB 的文件
    每次解析要 ~80ms，而文件只有在写新 trace 时才会变。
    """
    path = _trace_path()
    if not path.is_file():
        return []
    try:
        stat = path.stat()
        cache_key = (
            str(path),
            stat.st_size,
            stat.st_mtime_ns,
            session_id,
            turn_id,
            int(limit or 50),
            int(max_bytes),
        )
    except OSError:
        return []

    hit = _READ_CACHE.get(cache_key)
    if hit is not None:
        return list(hit)

    try:
        size = stat.st_size
        with open(path, "rb") as handle:
            if size > max_bytes:
                handle.seek(size - max_bytes)
                handle.readline()  # 丢掉可能被截断的半行
            raw = handle.read().decode("utf-8", "replace")
    except Exception as exc:
        config.get_logger().warning("读取 trace 失败：%s", exc)
        return []

    events: list[dict] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except Exception:
            continue
        if session_id and record.get("session_id") != session_id:
            continue
        if turn_id and record.get("turn_id") != turn_id:
            continue
        events.append(record)
    events = events[-max(1, min(int(limit or 50), 500)):]

    # 只留最近几条：文件一变 key 就变了，旧 key 没用了
    if len(_READ_CACHE) >= 8:
        _READ_CACHE.clear()
    _READ_CACHE[cache_key] = list(events)
    return list(events)
