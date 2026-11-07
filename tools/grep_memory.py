"""查一句短语是不是存在她的记忆/lore 里（用来排查"她为什么老说同一句"）。"""

from __future__ import annotations

import sys

sys.stdout.reconfigure(encoding="utf-8")


def main() -> int:
    phrase = sys.argv[1] if len(sys.argv) > 1 else "很深的寂静"
    from memory_rag import rag

    for name, col in (("memory", rag.collection), ("lore", rag.lore_collection)):
        try:
            r = col.get(where_document={"$contains": phrase}, limit=5, include=["documents"])
            docs = r.get("documents") or []
            print(f"   {name}: {len(docs)} 条")
            for d in docs[:3]:
                print("      ", str(d)[:80])
        except Exception as exc:
            print(f"   {name}: 查询失败 {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
