"""看图：把"他发的这张图"变成她能读的几句话。

为什么
    她用的模型（deepseek-flash）不吃图。原生塞 image_url 进去，等于什么都没给，
    她只能回"刚才卡了一下 / 人家没听清"——那不是她笨，是我们没让她看见。

现在怎么"看"
    1. 先读字（image_ocr）：表情包、截图、聊天记录，绝大部分信息都在字上
    2. 再看形：尺寸、长宽比、主色、有没有大片纯色
       （用来判断这是表情包 / 截图 / 照片，够她接住语气）
    3. 如果将来配了视觉模型（VISION_MODEL / VISION_BASE_URL / VISION_API_KEY），
       就直接让它一句话描述，优先用它的结果

对外
    describe(raw: bytes) -> dict   {ok, text, shape, desc, by}
    note(raw: bytes) -> str        拼成一句能塞进 prompt 的"（他发来一张图…）"
"""

from __future__ import annotations

import base64
import io
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)


def _env(name: str, default: str = "") -> str:
    v = os.environ.get(name)
    if v:
        return v.strip()
    try:
        for line in open(os.path.join(BASE_DIR, ".env"), encoding="utf-8"):
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip()
    except Exception:
        pass
    return default


def _shape(raw: bytes) -> tuple[str, str]:
    """尺寸 / 长宽比 / 主色 / 类型判断。"""
    try:
        from PIL import Image

        img = Image.open(io.BytesIO(raw)).convert("RGB")
        w, h = img.size
        ratio = max(w, h) / max(1, min(w, h))
        small = img.resize((32, 32))
        pixels = list(small.tobytes())
        pixels = [tuple(pixels[i : i + 3]) for i in range(0, len(pixels), 3)]
        avg = tuple(sum(c[i] for c in pixels) // len(pixels) for i in range(3))
        # 主色：取一个粗名字
        r, g, b = avg
        if r > 200 and g > 180 and b > 180:
            color = "很浅（白/粉）"
        elif r > g and r > b:
            color = "偏红/粉"
        elif b > r and b > g:
            color = "偏蓝"
        elif g > r and g > b:
            color = "偏绿"
        elif abs(r - g) < 12 and abs(g - b) < 12:
            color = "灰/黑"
        else:
            color = "杂色"
        # 纯色占比：粗判"是不是表情包那种白底图"
        uniq = len({(p[0] // 32, p[1] // 32, p[2] // 32) for p in pixels})
        kind = "表情包/白底图" if uniq <= 40 else ("长截图" if ratio > 2.2 else "照片/插画")
        return f"{w}×{h}，{kind}，主色{color}", kind
    except Exception:
        return "", ""


def _vision_desc(data_url: str) -> str:
    """如果配了视觉模型，就让它描述；没配返回空。"""
    model = _env("VISION_MODEL")
    if not model:
        return ""
    base = _env("VISION_BASE_URL", "https://api.minimaxi.com/v1")
    key = _env("VISION_API_KEY") or _env("MINIMAX_API_KEY")
    if not key:
        return ""
    try:
        import httpx
        import openai

        cli = openai.OpenAI(api_key=key, base_url=base, http_client=httpx.Client(trust_env=False, timeout=60))
        r = cli.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "用一两句话客观描述这张图：画的是谁/什么，在做什么，有没有文字。不要评价。"},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
            max_tokens=200,
        )
        return (r.choices[0].message.content or "").strip()
    except Exception:
        return ""


def describe(raw: bytes) -> dict:
    out = {"ok": False, "text": "", "shape": "", "kind": "", "desc": "", "by": ""}
    if not raw:
        return out
    try:
        import image_ocr
        import image_prep

        urls = image_prep.prepare(raw)
        txt = (image_ocr.ocr_many(urls) or "").strip()
        if txt and "没有文字" in txt:
            txt = ""
        out["text"] = txt.replace("\n", " ").strip()
        out["shape"], out["kind"] = _shape(raw)
        out["ok"] = True
        v = _vision_desc(urls[0]) if urls else ""
        if v:
            out["desc"] = v
            out["by"] = "vision"
        else:
            out["by"] = "ocr+shape"
    except Exception:
        return out
    return out


def note(raw: bytes) -> str:
    """拼成一句话塞进 prompt。"""
    d = describe(raw)
    if not d.get("ok"):
        return "（他发来一张图，人家没看清——可以问他这图是什么，别装看懂。）"
    parts = []
    if d.get("desc"):
        parts.append("图是：" + d["desc"])
    if d.get("text"):
        parts.append("图上的字：「" + d["text"][:120] + "」")
    if d.get("shape"):
        parts.append("（" + d["shape"] + "）")
    if not parts:
        return "（他发来一张图，上面没有字，也没看清画的是什么——可以问他一句。）"
    return "（他发来一张图。" + "；".join(parts) + "）"


if __name__ == "__main__":
    import sys as _s

    _p = _s.argv[1] if len(_s.argv) > 1 else ""
    if _p:
        print(note(open(_p, "rb").read()))
