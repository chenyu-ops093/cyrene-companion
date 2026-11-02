"""视频转写的"边读边总结"：分块摘要 → 合并 → 缓存 → 可选写记忆卡。

为什么不是一次性喂全文
1. 长视频转写可以到几万字，一次塞进 prompt 会爆上下文；旧版更是被 `[:6000]` 硬截断，
   25 分钟以上的视频**后半段直接丢掉**，她还会以为全看过了。
2. 分块之后，每块独立总结，成本与视频时长基本解耦（长视频只是多几块）。
3. 结果缓存到 data/videos/<bvid>.summary.json：同一个视频第二次问，**一个 token 都不花**。

对外
    summarize(title, segments, url="", bvid="") -> str   总摘要（失败返回空串，绝不抛异常）
    remember(title, url, summary) -> bool                写一张"她看过的"卡片进向量库

环境变量
    XILIAN_VIDEO_MEMORY=0   关掉"写记忆卡"（默认开）
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

import config

BASE = Path(config.BASE_DIR)
CACHE_DIR = BASE / "data" / "videos"

CHUNK_CHARS = 1200          # 每块大约多少字（≈4~5 分钟口播）
MAX_CHUNKS = 12             # 最多分几块（超长视频也只总结前 12 块）
BUDGET_CHARS = 900          # 总摘要的字数上限
MIN_CHARS_TO_SUMMARIZE = 600  # 短于这个字数直接给原文，比摘要更省


# ---------------------------------------------------------------- 切块
def _chunk(segments: list[dict], size: int = CHUNK_CHARS) -> list[list[dict]]:
    chunks: list[list[dict]] = []
    cur: list[dict] = []
    cur_len = 0
    for seg in segments or []:
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        cur.append(seg)
        cur_len += len(text)
        if cur_len >= size:
            chunks.append(cur)
            cur = []
            cur_len = 0
    if cur:
        chunks.append(cur)
    return chunks


def _span(chunk: list[dict]) -> str:
    times = [s["t"] for s in chunk if isinstance(s.get("t"), int)]
    if not times:
        return ""
    return f"{times[0] // 60:02d}:{times[0] % 60:02d}–{times[-1] // 60:02d}:{times[-1] % 60:02d}"


def _body(chunk: list[dict]) -> str:
    return "\n".join((s.get("text") or "").strip() for s in chunk if (s.get("text") or "").strip())


# ---------------------------------------------------------------- 两段提示词
def _summarize_chunk(title: str, idx: int, total: int, chunk: list[dict]) -> str:
    from simple_agent.agent import plain_completion

    span = _span(chunk)
    prompt = (
        f"下面是一个视频《{title}》第 {idx}/{total} 段的转写"
        + (f"（{span}）" if span else "")
        + "。\n\n"
        "请用 2~3 句话说清这一段讲了什么，再列最多 3 个要点（每点 ≤15 字，用「·」开头）。\n"
        "不要客套、不要评价、不要照抄原句。\n\n"
        "转写：\n"
        + _body(chunk)
    )
    try:
        import zh_glossary

        prompt += f"\n\n（专名请用这些写法：{zh_glossary.hint_line()}）"
    except Exception:
        pass
    return (plain_completion(prompt, temperature=0.3, max_tokens=400) or "").strip()


def _merge(title: str, parts: list[str]) -> str:
    from simple_agent.agent import plain_completion

    joined = "\n\n".join(f"【第{i + 1}段】{p}" for i, p in enumerate(parts))
    prompt = (
        f"把下面《{title}》各段的摘要合并成一段整体摘要，不超过 {BUDGET_CHARS} 字：\n"
        "- 第一句说清这个视频的主题\n"
        "- 然后按时间顺序给 3~6 个要点（用「·」开头，每点 ≤20 字）\n"
        "- 不要写「本期视频」「up主」这类词，也不要评价好坏\n\n" + joined
    )
    return (plain_completion(prompt, temperature=0.3, max_tokens=900) or "").strip()


# ---------------------------------------------------------------- 缓存
def _cache_path(bvid: str) -> Path:
    return CACHE_DIR / f"{bvid}.summary.json"


def _load_cache(bvid: str) -> dict:
    try:
        data = json.loads(_cache_path(bvid).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_cache(bvid: str, payload: dict) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        _cache_path(bvid).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


# ---------------------------------------------------------------- 对外：摘要
def summarize(title: str, segments: list[dict], url: str = "", bvid: str = "") -> str:
    """把转写切成若干块，逐块总结，再合并成一段总摘要。任何失败都返回空串。"""
    try:
        title = (title or "这个视频").strip()
        total_chars = sum(len((s.get("text") or "")) for s in (segments or []))
        if not segments or total_chars <= 0:
            return ""

        if bvid:
            cached = _load_cache(bvid)
            # 转写长度没变就复用（同一个视频重复问不花钱）
            if cached.get("summary") and int(cached.get("chars") or 0) == total_chars:
                return str(cached["summary"])

        chunks = _chunk(segments)[:MAX_CHUNKS]
        if not chunks:
            return ""

        parts: list[str] = []
        for i, chunk in enumerate(chunks):
            try:
                part = _summarize_chunk(title, i + 1, len(chunks), chunk)
            except Exception as exc:
                config.get_logger().warning("分段总结失败（第 %s 段）：%s", i + 1, exc)
                part = ""
            if part:
                parts.append(part)

        if not parts:
            return ""

        if len(parts) == 1:
            out = parts[0]
        else:
            try:
                out = _merge(title, parts)
            except Exception as exc:
                config.get_logger().warning("合并摘要失败（用分段结果兜底）：%s", exc)
                out = ""
            if not out:
                out = "\n".join(parts)

        out = (out or "").strip()[:1200]
        if bvid and out:
            _save_cache(
                bvid,
                {
                    "summary": out,
                    "chars": total_chars,
                    "url": url,
                    "title": title,
                    "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                },
            )
        return out
    except Exception as exc:  # pragma: no cover
        config.get_logger().warning("视频摘要整体失败：%s", exc)
        return ""


# ---------------------------------------------------------------- 对外：记忆
def memory_enabled() -> bool:
    value = (os.getenv("XILIAN_VIDEO_MEMORY", "1") or "1").strip().lower()
    return value not in ("0", "false", "no", "off")


def remember(title: str, url: str, summary: str) -> bool:
    """把"她看过的视频"写成一张卡进 xilian_reading，以后能想起来。

    - 只存摘要（≤300 字），不存全文 —— 避免把检索库撑烂
    - 同一个视频重复写不会产生多条（id 由 url + 摘要哈希决定）
    """
    if not memory_enabled():
        return False
    text = (summary or "").strip()
    if not text:
        return False
    try:
        import chromadb

        from zh_embedding import ZhEmbeddingFunction

        client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
        col = client.get_or_create_collection("xilian_reading", embedding_function=ZhEmbeddingFunction())
        card = f"【她看过的视频】《{(title or '')[:80]}》\n{text[:300]}"
        doc_id = "video_" + hashlib.sha256(f"{url}|{text[:200]}".encode("utf-8")).hexdigest()[:20]
        if col.get(ids=[doc_id]).get("ids"):
            return False
        col.add(
            ids=[doc_id],
            documents=[card],
            metadatas=[{"source": str(url)[:200], "title": str(title or "")[:120], "video": 1}],
        )
        return True
    except Exception as exc:
        config.get_logger().warning("写入视频记忆卡失败（忽略）：%s", exc)
        return False
