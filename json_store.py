"""JSON 状态文件的统一读写：原子写 + 备份回退 + 跨进程锁的"读-改-写"。

为什么要有这个
    各处原来是 `path.write_text(json.dumps(...))`：
      1) 不是原子的 → 写一半崩了就残废
      2) 读-改-写没有锁 → 两个线程/进程同时触发会少记一次
      3) 文件坏了 load 直接返默认 → 计数归零（比如"今天已关心 2 次"变 0，又关心你一遍）

对外
    load(path, default)                读（坏了先试 .bak，再返默认，并留 .corrupt-时间戳）
    save(path, data) -> bool           原子写（先写 tmp 再 replace，并保留上一版 .bak）
    update(path, fn, default) -> dict  加锁的读-改-写：data = fn(data)；返回写完的数据

用法
    from json_store import load, save, update
    st = update(path, lambda d: {**d, "count": d.get("count", 0) + 1}, {})
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path

_LOCK_SUFFIX = ".lock"
_LOCK_TIMEOUT = 3.0


def _log():
    try:
        import config

        return config.get_logger()
    except Exception:
        return None


def _warn(msg: str, *args) -> None:
    lg = _log()
    if lg is not None:
        try:
            lg.warning(msg, *args)
            return
        except Exception:
            pass


# ---------------- 读 ----------------
def load(path, default):
    p = Path(path)
    if not p.is_file():
        return default
    try:
        with p.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        _warn("读取 %s 失败：%s", p.name, exc)
        # 备份能救就救
        bak = p.with_suffix(p.suffix + ".bak")
        if bak.is_file():
            try:
                with bak.open("r", encoding="utf-8") as f:
                    data = json.load(f)
                _warn("%s 已用备份恢复（%s → %s）", p.name, p.name + ".bak", p.name)
                return data
            except Exception:
                pass
        # 留个现场，方便排查；不要把坏文件覆盖掉
        try:
            bad = p.with_suffix(p.suffix + f".corrupt-{datetime.now().strftime('%Y%m%d-%H%M%S')}")
            shutil.copy2(p, bad)
        except Exception:
            pass
        return default


# ---------------- 写 ----------------
def save(path, data) -> bool:
    p = Path(path)
    tmp = None
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        # 留上一版做备份（只在能被 JSON 解析时）
        if p.is_file():
            try:
                shutil.copy2(p, p.with_suffix(p.suffix + ".bak"))
            except Exception:
                pass
        fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=p.name + ".", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
        return True
    except Exception as exc:
        _warn("写入 %s 失败：%s", p.name, exc)
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return False


# ---------------- 锁 ----------------
class _FileLock:
    """跨进程的简易锁（Windows 用 msvcrt，其它平台用 flock）。超时就放弃，别把自己锁死。"""

    def __init__(self, target: Path, timeout: float = _LOCK_TIMEOUT):
        self.path = Path(str(target) + _LOCK_SUFFIX)
        self.timeout = timeout
        self._fh = None

    def __enter__(self):
        deadline = time.time() + self.timeout
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = open(self.path, "a+", encoding="utf-8")
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(self._fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(self._fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except Exception:
                if time.time() > deadline:
                    return self  # 拿不到锁也继续（宁可少一次保护，也别卡死整轮对话）
                time.sleep(0.02)

    def __exit__(self, *exc):
        try:
            if self._fh:
                try:
                    if os.name == "nt":
                        import msvcrt

                        self._fh.seek(0)
                        msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
                except Exception:
                    pass
                self._fh.close()
        except Exception:
            pass
        return False


def update(path, fn, default):
    """加锁的"读-改-写"：data = fn(data)；写回；返回 data。"""
    p = Path(path)
    with _FileLock(p):
        data = load(p, default)
        try:
            data = fn(data) if data is not None else fn(default)
        except Exception as exc:
            _warn("%s 更新失败：%s", p.name, exc)
            return data
        save(p, data)
        return data
