"""换模型后的冒烟测试：文本 / 工具 / 读图 / 流式，一次跑完给结论。

用法
    python model_smoke.py
"""

from __future__ import annotations

# ===== 目录调整补丁（2026-11 整理）：本文件原在项目根，现移入子目录 =====
# 作用：找到项目根（有 config.py 的那一层），保证 import 本地模块、以及所有
# "相对项目根"的路径照样能用。跟本文件在几层目录里无关——别再改成写死的 parents[N]。
import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
del _sys, _pathlib, _p
# ===== 补丁结束 =====

import base64
import io
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

import config

OK = "✅"
BAD = "❌"


def test_text() -> bool:
    from simple_agent.agent import plain_completion

    t0 = time.time()
    try:
        out = plain_completion("用一句话介绍你自己", temperature=0.6, max_tokens=120)
    except Exception as exc:
        print(f"   {BAD} 文本：{type(exc).__name__}: {str(exc)[:120]}")
        return False
    dt = time.time() - t0
    print(f"   {OK if out else BAD} 文本 {dt:.1f}s：{out[:60]}")
    return bool(out)


def test_tool() -> bool:
    from simple_agent.agent import react

    t0 = time.time()
    try:
        r = react("现在几点了？", history=[], session_id="smoke-tool", owner="local")
        ans = "".join(str(x) for x in r["answer_stream"]).strip()
    except Exception as exc:
        print(f"   {BAD} 工具：{type(exc).__name__}: {str(exc)[:120]}")
        return False
    called = [e for e in (r.get("trace") or []) if e.get("event") in ("tool_call", "tool_result")]
    dt = time.time() - t0
    print(f"   {OK if ans else BAD} 工具 {dt:.1f}s | 调用了 {len(called)} 次 | {ans[:50]}")
    return bool(ans)


def test_vision() -> bool:
    from PIL import Image, ImageDraw

    from simple_agent.agent import react

    img = Image.new("RGB", (520, 240), (250, 250, 252))
    d = ImageDraw.Draw(img)
    d.text((24, 60), "XILIAN VISION TEST 12345", fill=(20, 20, 30))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    du = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

    t0 = time.time()
    try:
        r = react("图里写了什么？", history=[], session_id="smoke-vision", owner="local", image=du)
        ans = "".join(str(x) for x in r["answer_stream"]).strip()
    except Exception as exc:
        print(f"   {BAD} 读图：{type(exc).__name__}: {str(exc)[:160]}")
        return False
    dt = time.time() - t0
    if not ans:
        print(f"   {BAD} 读图 {dt:.1f}s：空回复")
        return False
    hit = "12345" in ans or "XILIAN" in ans.upper()
    print(f"   {OK if hit else '⚠️'} 读图 {dt:.1f}s｜{'读出数字' if hit else '没读出数字（可能不支持视觉）'}：{ans[:70]}")
    return hit


def test_stream() -> bool:
    from simple_agent.agent import react

    t0 = time.time()
    try:
        r = react("你好呀", history=[], session_id="smoke-stream", owner="local")
        chunks = 0
        total = ""
        for x in r["answer_stream"]:
            chunks += 1
            total += str(x)
    except Exception as exc:
        print(f"   {BAD} 流式：{type(exc).__name__}: {str(exc)[:120]}")
        return False
    dt = time.time() - t0
    print(f"   {OK if total else BAD} 流式 {dt:.1f}s｜{chunks} 块/共 {len(total)} 字")
    return bool(total)


def main() -> int:
    print(f"   模型: {config.model_name()}")
    print(f"   接口: {config.base_url()}")
    print(f"   Key : {'有' if config.api_key() else '没有'}")
    print()
    results = {
        "文本": test_text(),
        "工具调用": test_tool(),
        "读图": test_vision(),
        "流式": test_stream(),
    }
    print()
    bad = [k for k, v in results.items() if not v]
    print("   结论:", "全部通过" if not bad else f"这些项要注意：{'、'.join(bad)}")
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
