"""把 read_page / save_reading_note 两个工具接进 agent.py（幂等）。"""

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

import re
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
AGENT = BASE / "simple_agent" / "agent.py"

MODEL = '''

class ReadPageInput(BaseModel):
    """读一个网页（只看正文，不看图片/脚本）。"""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=8, max_length=500, description="要读的网页地址（http/https）")


class SaveReadingNoteInput(BaseModel):
    """把读到的东西用自己的话记下来。"""

    model_config = ConfigDict(extra="forbid")

    gist: str = Field(min_length=1, max_length=200, description="你自己的一句话总结：你记住了什么")
    source: str = Field(default="", max_length=200, description="来源网址（可空）")
    title: str = Field(default="", max_length=120, description="页面标题（可空）")
'''

FUNCS = '''

def read_page(url: str) -> dict:
    """读网页正文（白名单/不信任包裹/每日预算都在 web_read 里）。"""
    try:
        import web_read

        return web_read.read(url)
    except Exception as exc:
        return {"ok": False, "error": f"读取失败: {str(exc)[:150]}"}


def save_reading_note(gist: str, source: str = "", title: str = "") -> dict:
    """把"她读到的"写成她自己的笔记卡（这是网络内容唯一的落地方式）。"""
    try:
        import time

        import chromadb

        import config
        from zh_embedding import ZhEmbeddingFunction

        text = (gist or "").strip()
        if not text:
            return {"ok": False, "error": "笔记是空的"}

        client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
        col = client.get_or_create_collection(
            "xilian_reading", embedding_function=ZhEmbeddingFunction()
        )
        note_id = f"reading_{int(time.time() * 1000)}"
        day = time.strftime("%Y-%m-%d")
        doc = f"【她读到的】{text}\\n来源：{(title or source or '网上')[:80]}｜{day}"
        col.add(
            ids=[note_id],
            documents=[doc],
            metadatas=[{"source": (source or "")[:200], "title": (title or "")[:120], "day": day}],
        )
        return {"ok": True, "id": note_id, "total": col.count(), "gist": text}
    except Exception as exc:
        return {"ok": False, "error": f"记录失败: {str(exc)[:150]}"}
'''

REG = '''    "read_page": {
        "fn": read_page,
        "desc": "读一个网页的正文（只能读 http/https；内网/本地/成人站会被拒绝；每天最多 10 页）。读到的是**别人的说法**，看完请用 save_reading_note 用你自己的话记一句。伙伴给你链接、或你说「人家去看看这条」时用它。",
        "args": {"url": "string"},
        "input_model": ReadPageInput,
    },
    "save_reading_note": {
        "fn": save_reading_note,
        "desc": "把读到的内容用你自己的一句话记下来（会存进「她读过的」，以后能想起来）。参数 gist（你记住了什么）、source（网址，可空）、title（标题，可空）。",
        "args": {"gist": "string", "source": "string", "title": "string"},
        "input_model": SaveReadingNoteInput,
    },
'''


def main() -> int:
    text = AGENT.read_text(encoding="utf-8")
    changed = []

    if "class ReadPageInput" not in text:
        anchor = "class SaveFavoriteInput(BaseModel):"
        idx = text.index(anchor)
        end = text.index("\n\nclass ", idx + 10)
        text = text[:end] + MODEL + text[end:]
        changed.append("模型")

    if "def read_page(" not in text:
        anchor = "def save_favorite(content"
        text = text.replace(anchor, FUNCS.strip("\n") + "\n\n\n" + anchor, 1)
        changed.append("函数")

    if '"read_page": {' not in text:
        anchor = '    "save_favorite": {'
        text = text.replace(anchor, REG + anchor, 1)
        changed.append("注册")

    if not changed:
        print("   已经接好，无需改动")
        return 0

    AGENT.write_text(text, encoding="utf-8")
    print("   已接入:", "、".join(changed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
