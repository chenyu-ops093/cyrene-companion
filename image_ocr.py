"""读图里的文字（OCR）：把图片交给模型逐行读出来。

为什么单独做
    接口只接受**一张**图；长截图压缩后字会糊。
    所以长截图先切块 → 每块单独 OCR → 拼成文字 → 她再基于文字回答。

对外
    ocr_one(data_url) -> str
    ocr_many(list[data_url]) -> str      # 每块之间加分隔，失败的空着
"""

from __future__ import annotations

PROMPT = """把这张图里的文字**原样逐行读出来**（保留编号、标点、数字）。

要求：
- 只输出图里的文字，不要解释、不要总结、不要加开场白
- 看不清的字用 ？ 代替，不要猜
- 如果是照片没有文字，就输出：（没有文字）
"""


def ocr_one(data_url: str) -> str:
    if not data_url:
        return ""
    try:
        from simple_agent.agent import plain_completion

        text = plain_completion(PROMPT, temperature=0, max_tokens=1500, image=data_url) or ""
        return text.strip()
    except Exception:
        return ""


def ocr_many(urls: list[str]) -> str:
    parts = []
    for i, u in enumerate(urls or [], 1):
        t = ocr_one(u)
        if t and t != "（没有文字）":
            parts.append(f"【第{i}段】\n{t}" if len(urls) > 1 else t)
    return "\n\n".join(parts)
