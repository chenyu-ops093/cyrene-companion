"""润色之后的「内容保留」兜底。

背景
    2026-12-14 实测：草稿是「梦里的神明说过——世界是从一枚种子里发芽的……
    岁月是它沐浴光的枝叶……先想起的是一点光，不是路。」（79 字）
    润色后只剩「很远的地方呀……人家想起它，先想起的是一点光，不是路。」（27 字）。
    具体的人、地、物全被删了，剩下的反而是一句空泛的漂亮话——
    这违反 style.md「删掉形容词和抽象词后，句子里得剩一个具体的东西」。

规则
    草稿够长（≥40 字）、润色后不到草稿的 60%，而且草稿里的二字片段在润色稿里
    剩不到 35% → 判定"内容被删空"。先让润色重做一次（明确要求保留具体物），
    还不行的就用草稿（草稿里有自我介绍式的元话术时不回退，避免把"慢半拍"发出去）。
"""

from __future__ import annotations

import re

MIN_DRAFT_CHARS = 40      # 草稿短于这个数就不用管（本来就该短）
SHORT_RATIO = 0.60        # 润色稿不到草稿的 60% 才算“短太多”
KEEP_RATIO = 0.35         # 草稿的二字片段在润色稿里剩不到 35% 才算“删空”

# 草稿里出现这些词说明它把"怎么写"漏进了正文——这种草稿不能回退
_META_WORDS = ("慢半拍", "草稿", "提示词", "这一轮", "行为标签", "输出格式")

_SPLIT = re.compile(r"(?<=[。！？!?~♪\n])")


def _norm(text: str) -> str:
    return re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", str(text or ""))


def _bigrams(text: str) -> list[str]:
    return [text[i : i + 2] for i in range(len(text) - 1)]


def content_loss(draft: str, polished: str) -> bool:
    """润色是不是把草稿里的具体东西删空了。"""
    d = _norm(draft)
    p = _norm(polished)
    if len(d) < MIN_DRAFT_CHARS:
        return False
    if not p:
        return True
    if len(p) >= SHORT_RATIO * len(d):
        return False
    grams = _bigrams(d)
    if not grams:
        return False
    kept = sum(1 for g in grams if g in p)
    return (kept / len(grams)) <= KEEP_RATIO


def _drop_meta(text: str) -> str:
    """把含"怎么写"痕迹的句子拿掉（回退草稿时用）。"""
    parts = [p for p in _SPLIT.split(str(text or "")) if p]
    kept = [p for p in parts if not any(w in p for w in _META_WORDS)]
    return "".join(kept).strip()


def keep_content(draft: str, polished: str, repolish=None) -> tuple[str, str]:
    """返回 (最终文本, 原因)。

    原因：""（本来就没事）/ "repolish"（重润后保住了）/ "draft"（回退草稿）/
    "keep_short"（重润也没保住，但草稿有元话术，保留润色稿）。
    """
    if not content_loss(draft, polished):
        return polished, ""
    if repolish is not None:
        try:
            got = repolish(
                "\n【这一次必须做到】草稿里有具体的人、地名、物件、动作、数字；"
                "改写时可以压缩重复和废话，但这些具体的东西一个都不能删。"
                "改完不能比草稿短一半以上。只输出正文。"
            )
            if got and not content_loss(draft, got):
                return got, "repolish"
        except Exception:
            pass
    if not any(w in str(draft or "") for w in _META_WORDS):
        return str(draft or "").strip(), "draft"
    cleaned = _drop_meta(draft)
    if len(_norm(cleaned)) >= MIN_DRAFT_CHARS and not content_loss(cleaned, polished):
        return cleaned, "draft"
    return polished, "keep_short"
