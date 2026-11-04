"""超长文档：分块摘要，别硬截断。

伙伴的问题
    「每次文档超过两万字就要截断吗」→ 要。而且 2 万字 ≈ 1.2 万 tokens，
    一次性塞进去又慢又贵，还会"看了后面忘前面"。

做法（方案 B）
    ≤ 2 万字：照旧，全文给她
    > 2 万字：切成 6000 字一段，每段让她自己写两句摘要（走 plain_completion）
             交给她的是「分段摘要 + 开头的原文」，并明确告诉她这是摘要
    结果按文件内容哈希缓存，同一个文件不重复算
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
CACHE_DIR = BASE / "logs" / "doc_digest"

CHUNK = 6000          # 每段多少字
LEAD = 4000           # 另外给她多少原文，保持语感
MAX_CHUNKS = 40       # 极端大文件的保护


def _cache_path(key: str) -> Path:
    return CACHE_DIR / f"{key}.json"


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", "ignore")).hexdigest()[:16]


def _summarize(chunk: str, idx: int, total: int) -> str:
    from simple_agent.agent import plain_completion

    prompt = (
        f"下面是一份长文档的第 {idx}/{total} 段。请用 2 句话说清这段在讲什么：\n"
        "第一句：这段的主题；第二句：这段给出的要点或例子。\n"
        "只输出这两句，不要序号、不要解释。\n\n" + chunk
    )
    try:
        out = plain_completion(prompt, temperature=0.3, max_tokens=180).strip()
        out = " ".join(out.split())
        return out[:220]
    except Exception:
        return ""


def digest(text: str) -> dict:
    """长文档 → {"mode", "chunks", "summaries", "lead", "note"}。"""
    t = str(text or "")
    if len(t) <= 20000:
        return {"mode": "full", "chunks": 0, "summaries": [], "lead": t, "note": ""}

    key = _hash(t)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cp = _cache_path(key)
    if cp.is_file():
        try:
            return json.loads(cp.read_text(encoding="utf-8"))
        except Exception:
            pass

    parts = [t[i : i + CHUNK] for i in range(0, len(t), CHUNK)][:MAX_CHUNKS]
    summaries: list[str] = []
    for i, p in enumerate(parts, 1):
        s = _summarize(p, i, len(parts))
        if s:
            summaries.append(f"〔第 {i} 段〕{s}")

    out = {
        "mode": "chunked",
        "chunks": len(parts),
        "summaries": summaries,
        "lead": t[:LEAD],
        "note": (
            f"这份文档 {len(t):,} 字，超过 2 万字，没有全文塞给你。"
            f"切成 {len(parts)} 段，每段你先写了两句摘要；下面还给开头 {min(len(t), LEAD):,} 字原文。"
            "说到具体段落时可以按「第几段」讲。"
        ),
    }
    try:
        cp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return out


def render(d: dict) -> str:
    """把 digest 结果拼成交给她的那段文字。"""
    if not d or d.get("mode") == "full":
        return (d or {}).get("lead") or ""
    lines = ["【这是一份长文档（分块摘要）】", d.get("note") or ""]
    if d.get("summaries"):
        lines.append("\n—— 各段摘要 ——")
        lines.extend(d["summaries"])
    if d.get("lead"):
        lines.append("\n—— 开头原文（前 4000 字）——")
        lines.append(d["lead"])
    return "\n".join([x for x in lines if x])


if __name__ == "__main__":
    sample = "这是一句测试内容。" * 3000  # 约 27000 字
    d = digest(sample)
    print("mode:", d["mode"], "chunks:", d["chunks"], "summaries:", len(d["summaries"]))
