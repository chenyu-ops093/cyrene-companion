"""把 xilian_reading（她读过的）接进检索与提示词（幂等）。"""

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
RAG = BASE / "memory_rag.py"
CTX = BASE / "context_builder.py"


def patch_rag() -> None:
    t = RAG.read_text(encoding="utf-8")
    if "reading_collection" in t:
        print("   memory_rag: 已接好")
        return

    old = '''                self.principle_collection = self.client.get_or_create_collection(
                    name="xilian_principle", embedding_function=_ef
                )'''
    new = old + '''
                self.reading_collection = self.client.get_or_create_collection(
                    name="xilian_reading", embedding_function=_ef
                )'''
    assert old in t
    t = t.replace(old, new, 1)

    old_sig = "        n_principle: int = 2,"
    new_sig = "        n_principle: int = 2,\n        n_reading: int = 2,"
    assert old_sig in t
    t = t.replace(old_sig, new_sig, 1)

    old_var = "        principle_docs: list[str] = []"
    new_var = "        principle_docs: list[str] = []\n        reading_docs: list[str] = []"
    assert old_var in t
    t = t.replace(old_var, new_var, 1)

    old_block = '''        # 取舍原则：只在她需要判断时出现'''
    new_block = '''        # 她读过的（网络内容只以"她的笔记"形式存在）
        if n_reading and n_reading > 0:
            try:
                if self._count(self.reading_collection) > 0:
                    reading_docs = self._query(
                        self.reading_collection,
                        lore_query,
                        n_reading,
                        gate=None,
                        max_distance=1.05,
                        strict=False,
                    )
            except Exception:
                reading_docs = []

''' + old_block
    assert old_block in t
    t = t.replace(old_block, new_block, 1)

    old_ret = '''            "principle_hits": len(principle_docs),'''
    new_ret = '''            "principle_hits": len(principle_docs),
            "reading": self._format(READING_HEADER, reading_docs),
            "reading_hits": len(reading_docs),'''
    assert old_ret in t
    t = t.replace(old_ret, new_ret, 1)

    old_h = "PRINCIPLE_HEADER = "
    idx = t.index(old_h)
    line_end = t.index("\n", idx)
    t = (
        t[: line_end + 1]
        + 'READING_HEADER = "【她读过的（道听途说，可以不同意，也别说成事实）】"\n'
        + t[line_end + 1 :]
    )

    RAG.write_text(t, encoding="utf-8")
    print("   memory_rag: 已接入 xilian_reading")


def patch_ctx() -> None:
    t = CTX.read_text(encoding="utf-8")
    if 'retrieval.get("reading")' in t:
        print("   context_builder: 已接好")
        return

    old = '''        if (retrieval.get("principle") or "").strip():'''
    new = '''        if (retrieval.get("reading") or "").strip():
            rag_block += (
                f"\\n<her_reading>\\n{retrieval['reading']}\\n"
                "（这些只是「别人写的」，不是事实判决；你可以不同意，也可以说记不清，"
                "别把它们说成自己确认过的真相）\\n"
                "</her_reading>\\n"
            )
        if (retrieval.get("principle") or "").strip():'''
    assert old in t
    t = t.replace(old, new, 1)

    # retrieve() 里把 reading 透传出来
    old_recall = "n_lines=1, n_principle=2, session_id=scoped_session"
    new_recall = "n_lines=1, n_principle=2, n_reading=2, session_id=scoped_session"
    assert old_recall in t
    t = t.replace(old_recall, new_recall, 1)

    old_info = '''                principle=result.get("principle") or "",'''
    new_info = '''                principle=result.get("principle") or "",
                reading=result.get("reading") or "",'''
    assert old_info in t
    t = t.replace(old_info, new_info, 1)

    old_hits = '''                principle_hits=int(result.get("principle_hits") or 0),'''
    new_hits = '''                principle_hits=int(result.get("principle_hits") or 0),
                reading_hits=int(result.get("reading_hits") or 0),'''
    assert old_hits in t
    t = t.replace(old_hits, new_hits, 1)

    CTX.write_text(t, encoding="utf-8")
    print("   context_builder: 已接入 <her_reading>")


if __name__ == "__main__":
    patch_rag()
    patch_ctx()
