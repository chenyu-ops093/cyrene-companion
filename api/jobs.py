"""把"一轮对话"变成后台任务：提交立刻返回任务号，再轮询取结果。

为什么需要它
- 微信「云调用」网关对单次请求有约 **16 秒**的硬超时（trace 里能看到它每 3 秒轮询一次，
  到 16 秒直接 abort）。而我们一轮对话要"草稿 + 润色"两次模型调用，
  碰上冷启动或长回答就会超过 16 秒 → 报 102002。
- 改成两段式后：POST 只负责"开始跑"（毫秒级返回），真正的结果靠 GET 轮询取，
  每次请求都很短，**网关超时再也影响不到长回答**；轮询还能拿到增量文字，打字机效果也回来了。

设计取舍
- 任务放在**内存**里（单实例部署：最小/最大实例数都是 1）。实例重启会丢任务，
  客户端拿到 404 会重试一次（或退回一次性请求），不会卡死。
- 任务有 TTL（默认 30 分钟），过期的自动清掉，不会越堆越多。
"""

from __future__ import annotations

import threading
import time
import uuid

import config
import chat_service

JOB_TTL_SECONDS = int(config.env("XILIAN_JOB_TTL", "1800") or 1800)
MAX_JOBS = int(config.env("XILIAN_MAX_JOBS", "200") or 200)

_jobs: dict[str, dict] = {}
_lock = threading.Lock()
_logger = config.get_logger()


def _sweep_locked() -> None:
    """清掉过期任务（调用方需已持有锁）。"""
    now = time.time()
    expired = []
    for job_id, job in _jobs.items():
        if job.get("status") == "running":
            continue
        # 注意：运行中的任务 finished_at 是 None，所以这里要兜住 None 的情况
        reference = job.get("finished_at") or job.get("started") or now
        if now - reference > JOB_TTL_SECONDS:
            expired.append(job_id)
    for job_id in expired:
        _jobs.pop(job_id, None)

    if len(_jobs) > MAX_JOBS:
        # 超量时先丢最老的已完成任务
        done = sorted(
            (job for job in _jobs.values() if job.get("status") != "running"),
            key=lambda job: job.get("started", 0),
        )
        for job in done[: max(0, len(_jobs) - MAX_JOBS)]:
            _jobs.pop(job["id"], None)


def start_job(
    prompt: str,
    session_id: str | None,
    owner: str,
    memory_scope: str | None = None,
    client_id: str | None = None,
    image: str | None = None,
) -> dict:
    """开一个后台任务，立刻返回任务号。"""
    job_id = uuid.uuid4().hex[:16]
    job: dict = {
        "id": job_id,
        "status": "running",
        "text": "",
        "session_id": session_id,
        "turn_id": None,
        "error": None,
        "trace": [],
        "duplicate": False,
        "memory_saved": False,
        "image_url": None,
        "elapsed_ms": 0,
        "started": time.time(),
        "finished_at": None,
        "owner": owner,
    }
    with _lock:
        _sweep_locked()
        _jobs[job_id] = job

    def worker() -> None:
        try:
            for event in chat_service.stream_turn(
                prompt,
                session_id=session_id,
                owner=owner,
                memory_scope=memory_scope,
                client_id=client_id,
                image=image,
            ):
                kind = event.get("type")
                if kind == "delta":
                    job["text"] += event.get("text") or ""
                elif kind == "start":
                    job["session_id"] = event.get("session_id")
                    job["turn_id"] = event.get("turn_id")
                elif kind == "done":
                    job["text"] = event.get("text") or job["text"]
                    job["trace"] = event.get("trace") or []
                    job["duplicate"] = bool(event.get("duplicate"))
                    job["memory_saved"] = bool(event.get("memory_saved"))
                    job["image_url"] = event.get("image_url")
                    job["elapsed_ms"] = int(event.get("elapsed_ms") or 0)
                    job["session_id"] = event.get("session_id") or job["session_id"]
                    job["status"] = "done"
                elif kind == "error":
                    job["status"] = "error"
                    job["error"] = event.get("message") or "未知错误"
        except Exception as exc:  # 后台线程里的异常必须自己兜住
            _logger.warning("后台对话任务失败：%s", exc)
            job["status"] = "error"
            job["error"] = str(exc)
        finally:
            job["finished_at"] = time.time()

    threading.Thread(target=worker, name=f"turn-{job_id}", daemon=True).start()
    return {"job_id": job_id, "session_id": session_id, "status": "running"}


def get_job(job_id: str) -> dict | None:
    """取任务快照（客户端轮询用）。"""
    with _lock:
        _sweep_locked()
        job = _jobs.get(job_id)
        if job is None:
            return None
        return {
            "job_id": job["id"],
            "status": job["status"],
            "text": job["text"],
            "session_id": job["session_id"],
            "turn_id": job["turn_id"],
            "error": job["error"],
            "trace": job["trace"],
            "duplicate": job["duplicate"],
            "memory_saved": job["memory_saved"],
            "image_url": job.get("image_url"),
            "elapsed_ms": job["elapsed_ms"] or int((time.time() - job["started"]) * 1000),
        }


def stats() -> dict:
    with _lock:
        running = sum(1 for job in _jobs.values() if job.get("status") == "running")
        return {"jobs": len(_jobs), "running": running, "ttl_seconds": JOB_TTL_SECONDS}
