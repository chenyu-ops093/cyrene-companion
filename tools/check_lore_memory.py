"""查一查：她编出来的设定细节，是不是被当成"记忆"存起来了。"""

from __future__ import annotations

import sys

sys.stdout.reconfigure(encoding="utf-8")

WORDS = ("红叶", "秋千", "哀丽秘榭", "树洞", "水晶花", "小妖精")


def main() -> int:
    from memory_rag import rag

    for word in WORDS:
        try:
            r = rag.collection.get(
                where_document={"$contains": word}, limit=8, include=["documents", "metadatas"]
            )
            docs = r.get("documents") or []
            metas = r.get("metadatas") or []
            print(f"   memory 含「{word}」: {len(docs)} 条")
            for d, m in list(zip(docs, metas))[:3]:
                when = (m or {}).get("ts") or (m or {}).get("day") or ""
                print(f"      [{when}] {str(d)[:80]}")
        except Exception as exc:
            print(f"   {word}: 查询失败 {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
