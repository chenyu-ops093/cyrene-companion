"""问到的名字，她的设定里根本没有 —— 那就直说不认识，别拿别人的设定去顶。

背景（2026-12-16 实测）
    问「你认识流萤吗」：设定库里没有"流萤"，但检索把「昔涟的回忆」卡捞了出来
    （"粉头发、尖耳朵、三千万世"），于是她把**自己/来处**的设定当成流萤答了——
    "人家眼中的她呀……粉头发、尖耳朵……走过三千万世……"。
    再追问"你眼中的流萤"，还是同一段。

规则
    · 从他的话里认出一个"人/角色/地名"式的名字（"认识 X 吗" / "X 是谁" /
      "你眼中的 X" / "X 你认识吗"）
    · 这个名字在她的设定/回忆/读书/笔记/她自己的名字里都没有 → 判定"不认识"
    · 这时：把这一轮检索到的设定段摘掉（别喂给她让她硬套），
      并在提示词里明说：直说不认识，不要拿别人（包括自己）去顶
    · 代词追问（"你眼中的她"）→ 去前面几句他说过的话里找名字
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

_CH = r"[\u4e00-\u9fa5A-Za-z]"

_PATTERNS = [
    re.compile(rf"(?:认识|知道|听说过|听过)\s*({_CH}{{2,4}}?)\s*(?:吗|么|嘛|？|\?|呀|啊|$|[，,。.])"),
    re.compile(rf"({_CH}{{2,4}}?)\s*(?:是谁|是什么人|什么来头|是个什么样)"),
    re.compile(rf"(?:眼中的|眼里的|心里的|心中的)\s*({_CH}{{2,4}}?)(?=[吗么嘛？?呀啊，,。.\s]|$)"),
    re.compile(rf"({_CH}{{2,4}}?)\s*(?:你认识吗|你知道吗|你听说过吗)"),
]

_STOP = {
    "这个", "那个", "什么", "人家", "伙伴", "事情", "东西", "故事", "名字", "地方",
    "问题", "时候", "怎么", "自己", "我们", "他们", "她们", "一下", "是不是", "是不是",
    "为啥", "为什么", "有多", "一个",
}
_BAD = set("的了吗呢吧啊呀么我你他她它这那")


def _ok(name: str) -> bool:
    n = name.strip()
    if not (2 <= len(n) <= 4):
        return False
    if n in _STOP:
        return False
    if any(ch in _BAD for ch in n):
        return False
    return True


def find_name(text: str) -> str:
    t = str(text or "")
    for pat in _PATTERNS:
        for m in pat.finditer(t):
            cand = (m.group(1) or "").strip()
            if _ok(cand):
                return cand
    return ""


def detect(task: str, history=None) -> dict:
    """返回 {"name": 名字, "from": "task"|"history"}；没认出来就 {}。"""
    name = find_name(task)
    if name:
        return {"name": name, "from": "task"}
    t = str(task or "")
    if any(w in t for w in ("她", "他", "它", "那个", "这位", "那位")):
        for m in reversed(list(history or [])):
            if isinstance(m, dict) and m.get("role") == "user":
                nm = find_name(str(m.get("content") or ""))
                if nm:
                    return {"name": nm, "from": "history"}
    return {}


def _in_collections(name: str) -> bool:
    """设定/回忆/看法/读书/笔记/聊天记忆里出现过这个名字吗。"""
    try:
        from memory_rag import rag

        for attr in (
            "lore_collection", "recollection_collection", "opinion_collection",
            "lines_collection", "principle_collection", "reading_collection",
            "book_collection", "book_view_collection", "collection",
        ):
            col = getattr(rag, attr, None)
            if col is None:
                continue
            try:
                got = col.get(where_document={"$contains": name}, include=["documents"])
                if got.get("documents"):
                    return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def _in_her_texts(name: str) -> bool:
    """她自己的设定文案里有没有这个名字（身份、来处、自己的名字）。"""
    try:
        import her_ontology

        txt = "".join(
            str(getattr(her_ontology, k, "") or "")
            for k in ("SHORT", "STORY", "SELF_REVEAL")
        )
        if name and name in txt:
            return True
    except Exception:
        pass
    try:
        from her_own_name import DEFAULT_RECORD

        if name in str(DEFAULT_RECORD):
            return True
    except Exception:
        pass
    return False


def is_known(name: str) -> bool:
    name = str(name or "").strip()
    if not name:
        return True
    if _in_her_texts(name):
        return True
    return _in_collections(name)


def hint(name: str) -> str:
    n = str(name or "").strip()
    if not n:
        return ""
    return (
        "\n\n【这一轮问到的名字】" + n + "：你的设定里没有这个名字。\n"
        "- 被问起时直说「人家不太认识" + n + " / 没听说过」就好，一句就够，不编。\n"
        "- 不要拿设定里的别人来顶——包括你自己（你的来处、你的故事不是" + n + "的）。\n"
        "- 也别先说「人家记得的是别人的故事」再讲一段；那等于把别人当成了" + n + "。\n"
    )
