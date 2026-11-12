"""别再让异常悄悄消失。

为什么
    全仓有 396 处 `except: pass`。它们让程序"看起来没事"：
    忘了 import、字段改名、库版本变了 —— 全都变成"功能静默失效"，
    而编译器、测试、日志一个都不会响。

用法
    原来：
        try:
            x = do_something()
        except Exception:
            pass

    改成：
        from swallow import quiet
        with quiet("context_builder.her_day"):
            x = do_something()

    效果一样（不抛），但每次失败会记一笔：哪个位置、什么错、几次。
    `python tools/silent_report.py` 能看到最常静默失败的几处。
"""

from __future__ import annotations

import json
import os
import threading
import time
import traceback
from contextlib import contextmanager
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = Path(os.getenv("XILIAN_SILENT_LOG") or (BASE / "silent_failures.json"))
_LOCK = threading.Lock()


def _load() -> dict:
    try:
        if STATE.is_file():
            return json.loads(STATE.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}
    return {}   # 文件还不存在时也要有返回值（这行漏了，record() 一直 AttributeError 被吞）


def _save(d: dict) -> None:
    try:
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(STATE)
    except Exception:
        pass


def record(tag: str, exc: BaseException) -> None:
    """记一次静默失败（tag 用"模块.位置"）。"""
    try:
        with _LOCK:
            d = _load()
            item = d.get(tag) or {"count": 0, "last": "", "error": ""}
            item["count"] = int(item.get("count") or 0) + 1
            item["last"] = time.strftime("%Y-%m-%d %H:%M:%S")
            item["error"] = f"{type(exc).__name__}: {exc}"[:200]
            d[tag] = item
            _save(d)
    except Exception:
        pass


def record_file(tag: str, exc: BaseException) -> None:
    """不依赖任何本地模块的记录入口（给"连 import 都不放心"的地方用）。"""
    record(tag, exc)


@contextmanager
def quiet(tag: str):
    try:
        yield
    except Exception as exc:  # noqa: BLE001  —— 这里就是要吞，但吞得有痕迹
        record(tag, exc)
        try:
            import config

            config.get_logger().debug("静默失败 %s：%s", tag, exc)
        except Exception:
            pass
        _ = traceback.format_exc()  # 保留现场，方便以后要打出来
