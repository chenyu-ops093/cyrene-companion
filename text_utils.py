"""文本处理工具：贴纸暗号、思考块过滤、模型输出解析、TTS 文本清洗。

这里只做「展示层」的转换，不改动人设文案，也不改动贴纸文件本身。
"""

from __future__ import annotations

import base64
import json
import re

import config

# --------------------------------------------------------------------------
# 贴纸
# --------------------------------------------------------------------------
# 目录里的文件名是 superise.png（原项目就是这个名字），而人设文案里写的是 [surprise]。
# 为了「人设文案一个字都不改」，这里用别名把 [surprise] 映射到已有的图片。
STICKER_ALIASES = {
    "surprise": "superise",
    "superise": "superise",
    "looking_forward_to": "look_forward_to",
}

_CODE_RE = re.compile(r"\[([a-zA-Z_ ]+)\]")
_b64_cache: dict[str, str | None] = {}


def available_sticker_codes() -> list[str]:
    """扫描 stickers 目录，返回实际可用的暗号（供 UI 展示/自检）。"""
    try:
        return sorted(p.stem.lower() for p in config.STICKER_DIR.glob("*.png"))
    except Exception:
        return []


def _sticker_b64(name: str) -> str | None:
    if name in _b64_cache:
        return _b64_cache[name]
    value: str | None = None
    try:
        path = config.STICKER_DIR / f"{name}.png"
        if path.is_file():
            value = base64.b64encode(path.read_bytes()).decode()
    except Exception:
        value = None
    _b64_cache[name] = value
    return value


def replace_stickers(text: str) -> str:
    """把 [happy] 这类暗号换成内联的 base64 表情图；找不到图就原样保留。"""
    if not isinstance(text, str) or not text:
        return text or ""

    def img_tag(match: re.Match) -> str:
        raw = match.group(1).lower().strip().replace(" ", "_")
        name = STICKER_ALIASES.get(raw, raw)
        b64 = _sticker_b64(name)
        if b64 is None:
            return f"[{name}]"
        return (
            f'<img src="data:image/png;base64,{b64}" width="45" '
            f'style="vertical-align: middle; margin: 0 5px; border-radius: 8px;">'
        )

    try:
        # ~ 在 markdown（GFM）里是"删除线"语法：`A~B~C` 会把中间划掉、~ 也消失，
        # 看起来就像"后半句被吃掉"。而 ~ 本来就是"拖长音"，干脆显示成音符 ♪
        # （她本来就爱用 ♪），既不是 markdown 语法，又更好看。
        safe = text.replace("~", "♪")
        return _CODE_RE.sub(img_tag, safe)
    except Exception:
        return text


def strip_sticker_codes(text: str) -> str:
    if not isinstance(text, str):
        return ""
    try:
        return _CODE_RE.sub("", text)
    except Exception:
        return text


def strip_markdown_for_tts(text: str) -> str:
    """给 TTS 用的纯文本：去掉链接、暗号、轻量 markdown 符号。"""
    if not isinstance(text, str):
        return ""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)   # [文字](链接) -> 文字
    text = re.sub(r"https?://\S+", "", text)              # 裸链接
    text = strip_sticker_codes(text)                      # 暗号不念出来
    text = re.sub(r"[*_`#>]", "", text)                   # 轻量 markdown 符号
    text = re.sub(r"\s+", " ", text).strip()
    return text


# --------------------------------------------------------------------------
# 思考块
# --------------------------------------------------------------------------
_THINK_BLOCK_RE = re.compile(
    r"<\s*(think|minimax)\s*>.*?(?:<\s*/\s*\1\s*>|$)",
    re.DOTALL | re.IGNORECASE,
)


def strip_thinking(text: str) -> str:
    """去掉 <think>/<minimax> 区块（含未闭合的结尾块）。"""
    if not isinstance(text, str):
        return ""
    try:
        return _THINK_BLOCK_RE.sub("", text).strip()
    except Exception:
        return text.strip()


class ThinkStripper:
    """流式过滤 <think>/<minimax> 区块，支持标签被切成多个 chunk。"""

    TAGS = ("think", "minimax")

    def __init__(self) -> None:
        self._buf = ""
        self._tag: str | None = None
        self.text_out = 0

    def _partial_tag_len(self) -> int:
        """返回缓冲区末尾「可能是某个开始标签的前缀」的长度。"""
        best = 0
        for tag in self.TAGS:
            opener = f"<{tag}>"
            for size in range(1, len(opener)):
                if self._buf.endswith(opener[:size]):
                    best = max(best, size)
        return best

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ""
        self._buf += chunk
        out: list[str] = []
        while True:
            if self._tag:
                closer = f"</{self._tag}>"
                idx = self._buf.find(closer)
                if idx == -1:
                    keep = len(closer) - 1
                    self._buf = self._buf[-keep:] if len(self._buf) > keep else self._buf
                    return "".join(out)
                self._buf = self._buf[idx + len(closer):]
                self._tag = None
                continue

            best: tuple[int, str] | None = None
            for tag in self.TAGS:
                i = self._buf.find(f"<{tag}>")
                if i != -1 and (best is None or i < best[0]):
                    best = (i, tag)
            if best is None:
                hold = self._partial_tag_len()
                if hold:
                    out.append(self._buf[:-hold])
                    self._buf = self._buf[-hold:]
                else:
                    out.append(self._buf)
                    self._buf = ""
                visible = "".join(out)
                self.text_out += len(visible)
                return visible

            idx, tag = best
            out.append(self._buf[:idx])
            self._buf = self._buf[idx + len(f"<{tag}>"):]
            self._tag = tag

    def flush(self) -> str:
        """流结束时释放残留内容（未闭合的思考块直接丢弃）。"""
        if self._tag:
            self._buf = ""
            self._tag = None
            return ""
        out, self._buf = self._buf, ""
        self.text_out += len(out)
        return out


# --------------------------------------------------------------------------
# 模型 JSON 输出解析
# --------------------------------------------------------------------------
def parse_first_json_object(text: str) -> dict:
    """从模型输出里取出第一个完整 JSON 对象。

    兼容：<think> 块、```json 围栏、JSON 后面跟了多余文字。
    """
    if not text or not str(text).strip():
        raise ValueError("模型输出为空")
    cleaned = strip_thinking(str(text))
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned[:4].lower() == "json":
            cleaned = cleaned[4:]
    start = cleaned.find("{")
    if start == -1:
        raise ValueError("模型输出中没有找到 JSON 对象")
    obj, _ = json.JSONDecoder().raw_decode(cleaned[start:])
    if not isinstance(obj, dict):
        raise ValueError("模型输出的 JSON 不是对象")
    return obj
