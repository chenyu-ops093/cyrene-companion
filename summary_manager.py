"""中期记忆：把若乾轮对话压缩成一段总结，供后续对话注入。

关键变化
1. 原项目的写入链路是断的（app.py 只 import 了函数却从未调用），这里接回：
   每积累 SUMMARY_EVERY_USER_TURNS 轮用户对话生成一次总结并落盘。
2. 新的总结写到 summaries_v2.json；旧的 summaries.json 只读不写（隐私/历史数据不动），
   读取时会顺手剥掉里面的 <think> 噪声。
3. 用 memory_state.json 记水位线，保证同一段对话不会被重复总结。
4. 任何一步失败都返回 None，不影响对话主流程。
"""

from __future__ import annotations

import re

import config
from text_utils import strip_thinking

SUMMARY_EVERY_USER_TURNS = config.SUMMARY_EVERY_USER_TURNS
_client = None


def _llm():
    global _client
    if _client is None:
        key = config.api_key()
        if not key:
            return None
        try:
            from openai import OpenAI

            _client = OpenAI(api_key=key, base_url=config.base_url())
        except Exception as exc:
            config.get_logger().warning("总结模块客户端初始化失败：%s", exc)
            return None
    return _client


# --------------------------------------------------------------------------
# 读取
# --------------------------------------------------------------------------
def _normalize(entry) -> dict:
    """兼容两种历史格式：纯字符串（旧）与结构化字典（新）。"""
    if isinstance(entry, dict):
        text = strip_thinking(str(entry.get("text") or ""))
        return {
            "ts": entry.get("ts"),
            "turn_id": entry.get("turn_id"),
            "text": text,
        }
    return {"ts": None, "turn_id": None, "text": strip_thinking(str(entry or ""))}


def load_summaries() -> list[dict]:
    """新的结构化中期记忆（summaries_v2.json）。"""
    data = config.load_json(config.SUMMARY_LOG_FILE, [])
    if not isinstance(data, list):
        return []
    return [e for e in (_normalize(x) for x in data) if e["text"]]


def load_legacy_summaries() -> list[dict]:
    """旧文件 summaries.json：只读，剥掉 <think> 后使用（不写回）。"""
    data = config.load_json(config.SUMMARY_FILE, [])
    if not isinstance(data, list):
        return []
    return [e for e in (_normalize(x) for x in data) if e["text"]]


def _store():
    """取会话库（单独抽成函数，方便测试时替换成临时库）。"""
    from session_store import store

    return store


def summaries_count(session_id: str | None = None) -> int:
    if session_id:
        try:
            return _store().count_summaries(session_id)
        except Exception:
            return 0
    return len(load_summaries()) + len(load_legacy_summaries())


def _legacy_entries(n: int, session_id: str | None) -> list[dict]:
    """旧文件里的中期记忆兜底。

    只在「当前会话还没有自己的总结」时使用，而且仅限：
    - 非 app 调用（session_id 为空，例如 run_eval.py）；或
    - 那个由 chat_history.json 迁移过来的默认会话。
    这样新建的会话不会凭空继承一堆陈旧总结。
    """
    try:
        if session_id and _store().legacy_session_id() != session_id:
            return []
        entries = load_summaries() or load_legacy_summaries()
        return entries[-max(1, int(n)):]
    except Exception:
        return []


def get_recent_summaries(n: int = 3, session_id: str | None = None) -> str:
    """获取最近 n 条总结，用于注入到 system prompt 中（输出格式与旧版一致）。"""
    try:
        entries: list[dict] = []
        if session_id:
            entries = [{"text": row.get("text", "")} for row in _store().get_summaries(session_id, limit=n)]
        if not entries:
            entries = _legacy_entries(n, session_id)
        if not entries:
            return ""
        recent = entries[-max(1, int(n)):]
        summary_str = "\n【最近的对话总结】\n"
        for i, entry in enumerate(recent):
            summary_str += f"第{i + 1}条: {entry['text']}\n"
        return summary_str
    except Exception as exc:
        config.get_logger().warning("读取中期记忆失败：%s", exc)
        return ""


# --------------------------------------------------------------------------
# 写入
# --------------------------------------------------------------------------
def save_summaries(summaries) -> bool:
    """整体覆盖写入新的结构化中期记忆（保留旧文件不动）。"""
    try:
        normalized = [e for e in (_normalize(x) for x in (summaries or [])) if e["text"]]
        return config.save_json(config.SUMMARY_LOG_FILE, normalized)
    except Exception as exc:
        config.get_logger().warning("保存中期记忆失败：%s", exc)
        return False


def append_summary(text: str, turn_id: str | None = None, meta: dict | None = None) -> bool:
    """追加一条总结（读-改-写）。"""
    text = strip_thinking(str(text or ""))
    if not text:
        return False
    try:
        entries = config.load_json(config.SUMMARY_LOG_FILE, [])
        if not isinstance(entries, list):
            entries = []
        entry = {
            "ts": _now(),
            "turn_id": turn_id,
            "text": text,
        }
        if meta:
            entry.update({k: v for k, v in meta.items() if isinstance(v, (str, int, float, bool))})
        entries.append(entry)
        return config.save_json(config.SUMMARY_LOG_FILE, entries[-200:])
    except Exception as exc:
        config.get_logger().warning("追加中期记忆失败：%s", exc)
        return False


def _now() -> str:
    import datetime

    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_state() -> dict:
    data = config.load_json(config.MEMORY_STATE_FILE, {})
    return data if isinstance(data, dict) else {}


def save_state(state: dict) -> bool:
    return config.save_json(config.MEMORY_STATE_FILE, state)


# --------------------------------------------------------------------------
# 生成
# --------------------------------------------------------------------------
def generate_summary(recent_messages) -> str | None:
    """让模型总结最近几轮对话（失败返回 None）。"""
    client = _llm()
    if client is None:
        return None

    history_text = ""
    for msg in recent_messages or []:
        if not isinstance(msg, dict):
            continue
        role = "用户" if msg.get("role") == "user" else "昔涟"
        history_text += f"{role}: {str(msg.get('content') or '')[:500]}\n"
    history_text = history_text[: config.SUMMARY_INPUT_MAX_CHARS]
    if not history_text.strip():
        return None

    prompt = f"""请阅读以下对话记录，用一段简短的话总结：
1. 这次聊了什么核心内容？
2. 用户想要什么？
3. 下一步是什么？
格式要求：直接输出一段连贯的总结，不要列清单，不要有多余的解释。

对话记录：
{history_text}"""

    try:
        resp = client.chat.completions.create(
            model=config.model_name(),
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            timeout=15,
        )
        text = strip_thinking(resp.choices[0].message.content or "")
        return text or None
    except Exception as exc:
        config.get_logger().warning("生成总结失败：%s", exc)
        return None


def maybe_summarize(
    session_id: str | None,
    messages=None,
    every: int | None = None,
    turn_id: str | None = None,
) -> dict | None:
    """每积累若干轮用户对话，自动生成一次中期总结（按会话隔离）。

    水位线改用「消息主键」（covered_message_id）而不是列表下标，
    所以多会话、切换会话、删除消息都不会串台。
    """
    try:
        every = int(every or SUMMARY_EVERY_USER_TURNS)
        if not session_id or not isinstance(messages, list) or not messages:
            return None

        store = _store()
        covered = store.last_covered_message_id(session_id)
        pending = [
            m
            for m in messages
            if isinstance(m, dict) and int(m.get("id") or 0) > covered
        ]
        user_turns = sum(1 for m in pending if m.get("role") == "user")
        if user_turns < max(2, every):
            return None

        text = generate_summary(pending)
        if not text:
            return None

        covered_id = max(int(m.get("id") or 0) for m in pending)
        if not store.add_summary(session_id, text, covered_id, turn_id=turn_id):
            return None

        entry = {
            "ts": _now(),
            "turn_id": turn_id,
            "text": text,
            "messages": len(pending),
            "user_turns": user_turns,
            "covered_message_id": covered_id,
        }
        config.get_logger().info("已生成中期记忆（会话 %s）：%s", session_id, re.sub(r"\s+", " ", text)[:60])
        return entry
    except Exception as exc:
        config.get_logger().warning("生成中期记忆失败：%s", exc)
        return None
