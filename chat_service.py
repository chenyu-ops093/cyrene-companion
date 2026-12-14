"""一轮对话的服务层：把「写库 → react → 落记忆 → 阶段性总结」串起来，且不依赖任何 UI。

- 桌面版（Streamlit）目前仍用自己那份逻辑；后端 API 用这里的实现。
- stream_turn() 是生成器：边生成边吐 {"type": "delta", "text": ...}，最后吐 {"type": "done", ...}。
- run_turn() 是把流收完后的完整结果，方便非流式接口与自动化测试。

多用户隔离：所有读写都带 owner（桌面版是 "local"，小程序用户是 "wx:<openid>"）。
"""

from __future__ import annotations

import time
from collections.abc import Iterator

import config
import media
import trace_log
from memory_rag import rag
from session_store import store
from simple_agent.agent import react
from summary_manager import maybe_summarize

FALLBACK_TEXT = "（人家这一轮没说出话来……伙伴再试一次好不好？）"


def _focus_from_trace(trace: list[dict]) -> dict | None:
    """如果这一轮她启动了专注（start_focus），把结束时间带出去，客户端好显示倒计时。"""
    for item in trace or []:
        if not isinstance(item, dict) or item.get("tool") != "start_focus":
            continue
        observation = item.get("observation")
        if isinstance(observation, dict) and observation.get("ok") and observation.get("ends_at"):
            remaining = observation.get("remaining_sec")
            if remaining is None:
                # 工具那边没给就用结束时间折算（客户端只认秒数，避免解析字符串）
                try:
                    from datetime import datetime

                    ends = datetime.fromisoformat(str(observation["ends_at"]))
                    remaining = int((ends - datetime.now()).total_seconds())
                except Exception:
                    remaining = int(observation.get("minutes") or 25) * 60
            return {
                "active": True,
                "minutes": observation.get("minutes"),
                "task": observation.get("task"),
                "ends_at": observation.get("ends_at"),
                "started_at": observation.get("started_at"),
                "remaining_sec": max(0, int(remaining)),
            }
    return None


def ensure_session(session_id: str | None, owner: str = "local", title: str | None = None) -> str:
    """校验会话归属；不存在/不属于该用户就新建一个。"""
    if session_id and store.owns(session_id, owner):
        return session_id
    return store.create_session(title=title, owner=owner)


def _record(payload: dict, turn_id: str, trace: list[dict], session_id: str, owner: str) -> None:
    trace.append(
        trace_log.log_event({**payload, "session_id": session_id, "owner": owner}, turn_id=turn_id)
    )


def stream_turn(
    prompt: str,
    session_id: str | None = None,
    owner: str = "local",
    memory_scope: str | None = None,
    turn_id: str | None = None,
    client_id: str | None = None,
    image: str | None = None,
) -> Iterator[dict]:
    """跑一轮对话，逐个事件吐出结果（生成器）。

    client_id：客户端为"这一条消息"生成的随机编号。同一条消息被重发时（比如网络超时自动重试），
    这里会**直接复用上一次的回复**，不会重复插消息、也不会重复调用模型。

    image：伙伴发来的图片（data URL 或纯 base64）。会存到上传目录，并让模型"看见"它。

    事件类型：
        {"type": "start", "turn_id", "session_id"}
        {"type": "delta", "text"}          # 增量文本
        {"type": "done",  ...}             # 结束，带完整文本 / trace / 状态
        {"type": "error", "message"}       # 兜底（正常情况下不会出现）
    """
    owner = owner or "local"
    memory_scope = memory_scope or config.MEMORY_SCOPE_SHARED
    turn_id = turn_id or trace_log.new_turn_id()
    trace: list[dict] = []
    started = time.time()
    prompt = (prompt or "").strip()

    # 0. 图片先落盘（存不下来也不影响这一轮对话，只是模型看不到图）
    image_url: str | None = None
    if image:
        try:
            image_url = media.save_data_url(image, config.UPLOAD_DIR, "/static/uploads")
        except Exception as exc:
            config.get_logger().warning("保存伙伴发来的图片失败：%s", exc)
        if not image_url:
            config.get_logger().warning("图片没能存下来，这一轮将忽略图片")
            image = None

    if not prompt and image:
        prompt = "（伙伴发来一张图片）"
    if not prompt:
        yield {"type": "error", "message": "消息内容为空"}
        return

    try:
        session_id = ensure_session(session_id, owner=owner)
    except Exception as exc:  # 存储层异常也不能让接口 500
        config.get_logger().warning("会话准备失败：%s", exc)
        yield {"type": "error", "message": f"会话准备失败：{exc}"}
        return

    yield {"type": "start", "turn_id": turn_id, "session_id": session_id}

    # 0. 幂等检查：这条消息是不是已经处理过了？（客户端重试时会带同一个 client_id）
    duplicated = False
    skip_saving_user_message = False
    if client_id:
        try:
            previous = store.find_reply_for_client_id(session_id, client_id)
        except Exception as exc:
            config.get_logger().warning("幂等检查失败（继续正常处理）：%s", exc)
            previous = None

        if previous and previous.get("text"):
            # 上一轮其实已经成功回复过了：把那条回复原样返回，不再花模型调用
            text = previous["text"]
            duplicated = True
            skip_saving_user_message = True
            _record(
                {"event": "duplicate_request", "client_id": client_id, "reused_turn_id": previous.get("turn_id")},
                turn_id,
                trace,
                session_id,
                owner,
            )
            yield {"type": "delta", "text": text}
            yield {
                "type": "done",
                "text": text,
                "status": "completed",
                "turn_id": turn_id,
                "session_id": session_id,
                "saved": False,
                "memory_saved": False,
                "summary": None,
                "elapsed_ms": int((time.time() - started) * 1000),
                "trace": trace,
                "duplicate": True,
            }
            return

        if previous:
            # 收到过但还没生成回复（上一次请求还在跑）。
            # 关键：**不能再跑一遍模型** —— 否则用户会看到两条回复。
            # 这里只回一条"还在生成"的事件，让客户端去轮询/等那条回复落库。
            _record(
                {"event": "duplicate_request_pending", "client_id": client_id},
                turn_id,
                trace,
                session_id,
                owner,
            )
            yield {
                "type": "done",
                "text": None,
                "status": "pending",
                "pending": True,
                "turn_id": turn_id,
                "session_id": session_id,
                "saved": False,
                "memory_saved": False,
                "summary": None,
                "elapsed_ms": int((time.time() - started) * 1000),
                "trace": trace,
                "duplicate": True,
            }
            return

    # 1. 先落用户消息（即使后面失败，这一轮也留痕）
    if not skip_saving_user_message:
        try:
            store.add_message(
                session_id,
                "user",
                prompt,
                turn_id=turn_id,
                client_id=client_id,
                image_url=image_url,
            )
            store.auto_title(session_id, prompt)
            try:
                import usage as _usage

                _usage.note(owner or "local")
            except Exception:
                pass
        except Exception as exc:
            config.get_logger().warning("写入用户消息失败：%s", exc)

    full_text = ""
    saved = False
    status = "completed"
    memory_saved = False
    summary_info = None
    interrupted = False

    try:
        try:
            # 2. 调 agent（history 取最近几条，与原桌面版一致）
            history = store.get_messages(session_id)[slice(*config.PROMPT_HISTORY_SLICE)]
            result = react(
                prompt,
                history=history,
                turn_id=turn_id,
                session_id=session_id,
                memory_scope=memory_scope,
                owner=owner,
                image=image,
            )
            trace.extend(result.get("trace") or [])
            status = result.get("status", "completed")

            for chunk in result.get("answer_stream") or []:
                if not chunk:
                    continue
                full_text += chunk
                yield {"type": "delta", "text": chunk}
        except GeneratorExit:
            # 客户端断开 / 流被关闭：已有内容也要落库（2026-12-14 之前这里直接丢掉）
            interrupted = True
            status = "interrupted"
            raise
        except Exception as exc:  # react 理论上不抛异常，这里再兜一层
            config.get_logger().warning("对话生成异常：%s", exc)
            status = "error"
            _record({"event": "service_error", "error": str(exc)[:400]}, turn_id, trace,
                    session_id, owner)
    finally:
        # 3. 收尾：正常结束、异常、中途断开都会走到这里；已有内容尽量落库
        try:
            text = full_text.strip()
            if not text and not interrupted:
                text = FALLBACK_TEXT
            if text:
                store.add_message(session_id, "assistant", text, turn_id=turn_id)
                saved = True

            if (not interrupted) and text and len(prompt.strip()) > 5 and len(text) > 10:
                memory_saved = bool(
                    rag.add_memory(prompt, text, session_id=session_id, owner=owner)
                ) if _worth_remembering(prompt, text) else False
                _record(
                    {"event": "memory_write", "saved": memory_saved, "owner": owner},
                    turn_id,
                    trace,
                    session_id,
                    owner,
                )
            elif interrupted:
                _record({"event": "turn_interrupted", "partial_chars": len(full_text)},
                        turn_id, trace, session_id, owner)

            try:
                summary_info = maybe_summarize(
                    session_id, store.get_messages(session_id), turn_id=turn_id
                )
                if summary_info:
                    _record(
                        {"event": "summary_written",
                         "covered_message_id": summary_info.get("covered_message_id")},
                        turn_id,
                        trace,
                        session_id,
                        owner,
                    )
            except Exception as exc:
                config.get_logger().warning("阶段性总结失败：%s", exc)

            full_text = text
        except Exception as exc:
            config.get_logger().warning("对话收尾失败：%s", exc)
            _record({"event": "finalize_error", "error": str(exc)[:400]}, turn_id, trace,
                    session_id, owner)

    yield {
        "type": "done",
        "turn_id": turn_id,
        "session_id": session_id,
        "text": full_text.strip(),
        "status": status,
        "saved": saved,
        "memory_saved": memory_saved,
        "summary_written": bool(summary_info),
        "elapsed_ms": int((time.time() - started) * 1000),
        "trace": trace,
        "image_url": image_url,
        "focus": _focus_from_trace(trace),
    }


def run_turn(
    prompt: str,
    session_id: str | None = None,
    owner: str = "local",
    memory_scope: str | None = None,
    turn_id: str | None = None,
    client_id: str | None = None,
    image: str | None = None,
) -> dict:
    """把一轮对话收完，返回最终结果（非流式接口与测试用）。"""
    final: dict = {}
    for event in stream_turn(
        prompt,
        session_id=session_id,
        owner=owner,
        memory_scope=memory_scope,
        turn_id=turn_id,
        client_id=client_id,
        image=image,
    ):
        if event.get("type") in ("done", "error"):
            final = event
    return final


_TRIVIAL_PROMPTS = (
    "在吗", "在不在", "在么", "晚安", "早安", "早上好", "晚上好", "午安", "睡了",
    "你好", "hi", "hello", "嗯", "嗯嗯", "哦", "好", "好吧", "好的", "哈哈哈", "在",
)


def _worth_remembering(prompt: str, answer: str) -> bool:
    """这句话值不值得进长期记忆（废话不写，越用越吵）。"""
    p = (prompt or "").strip()
    a = (answer or "").strip()
    if not p or not a:
        return False
    if len(p) <= 6 and any(w in p.lower() for w in _TRIVIAL_PROMPTS):
        return False
    if len(p) < 5 and len(a) < 12:
        return False
    return True


