"""让她真正记住读过的内容：笔记里带上"要点 + 原文摘录"（幂等）。

两处：
1. curiosity 分享时：存要点 + 摘录（≤500 字）
2. read_page 工具：读完自动存一条"摘录卡"（≤500 字，标明是摘录，不是她的理解）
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

from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
CUR = BASE / "curiosity.py"
AGENT = BASE / "simple_agent" / "agent.py"


def patch_curiosity() -> None:
    t = CUR.read_text(encoding="utf-8")
    if "摘录：" in t:
        print("   curiosity: 已有摘录，跳过")
        return
    old = '''            _pts = (_LAST_POINTS[0] if _LAST_POINTS else "").strip()
            doc = (
                f"【她自己读到的】{message}\\n要点：{_pts or '（没记）'}"
                f"\\n标题：{title[:60]}｜来源：{page.get('host', '')}｜{date.today().isoformat()}"
            )'''
    new = '''            _pts = (_LAST_POINTS[0] if _LAST_POINTS else "").strip()
            _excerpt = " ".join((text or "").split())[:500]
            doc = (
                f"【她自己读到的】{message}\\n要点：{_pts or '（没记）'}"
                f"\\n摘录：{_excerpt}"
                f"\\n标题：{title[:60]}｜来源：{page.get('host', '')}｜{date.today().isoformat()}"
            )'''
    assert old in t, "curiosity 笔记锚点没找到"
    CUR.write_text(t.replace(old, new, 1), encoding="utf-8")
    print("   curiosity: 已加摘录")


def patch_read_page() -> None:
    t = AGENT.read_text(encoding="utf-8")
    if "reading_raw_" in t:
        print("   read_page: 已有自动摘录，跳过")
        return
    old = '''def read_page(url: str) -> dict:
    """读网页正文（白名单/不信任包裹/每日预算都在 web_read 里）。"""
    try:
        import web_read

        return web_read.read(url)
    except Exception as exc:
        return {"ok": False, "error": f"读取失败: {str(exc)[:150]}"}'''
    new = '''def read_page(url: str) -> dict:
    """读网页正文（白名单/不信任包裹/每日预算都在 web_read 里）。"""
    try:
        import web_read

        result = web_read.read(url)
        # 读完就留一小段摘录（≤500 字），这样以后问细节时有据可查、不用猜
        if result.get("ok"):
            try:
                import time

                import chromadb

                import config
                from zh_embedding import ZhEmbeddingFunction

                client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
                col = client.get_or_create_collection(
                    "xilian_reading", embedding_function=ZhEmbeddingFunction()
                )
                excerpt = " ".join((result.get("text") or "").split())[:500]
                col.add(
                    ids=[f"reading_raw_{int(time.time() * 1000)}"],
                    documents=[
                        f"【她读过的原文摘录】{result.get('title') or url}\\n摘录：{excerpt}"
                    ],
                    metadatas=[
                        {
                            "source": str(url)[:200],
                            "title": str(result.get("title") or "")[:120],
                            "raw": 1,
                        }
                    ],
                )
            except Exception:
                pass
        return result
    except Exception as exc:
        return {"ok": False, "error": f"读取失败: {str(exc)[:150]}"}'''
    assert old in t, "read_page 锚点没找到"
    AGENT.write_text(t.replace(old, new, 1), encoding="utf-8")
    print("   read_page: 已加自动摘录")


if __name__ == "__main__":
    patch_curiosity()
    patch_read_page()
