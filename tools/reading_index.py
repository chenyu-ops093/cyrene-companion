"""看她读过什么：把散在各处的总结按时间列成一张清单。

用法
    python reading_index.py            # 列清单
    python reading_index.py --show 3   # 看第 3 条的完整内容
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

import json
import sys
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parents[1]
DOC_DIR = BASE / "logs" / "doc_digest"
VID_DIR = BASE / "data" / "videos"
BOOKS = BASE / "books_index.json"


def _fmt(ts: str) -> str:
    try:
        return datetime.fromtimestamp(float(ts)).strftime("%m-%d %H:%M")
    except Exception:
        return str(ts)[:16]


def rows() -> list[dict]:
    out: list[dict] = []

    # 文档摘要
    for f in sorted(DOC_DIR.glob("*.json"), key=lambda p: -p.stat().st_mtime):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        out.append(
            {
                "kind": "文档",
                "when": _fmt(f.stat().st_mtime),
                "title": (d.get("note") or "")[:40],
                "chunks": d.get("chunks"),
                "body": d,
                "file": str(f),
            }
        )

    # 视频摘要
    for f in sorted(VID_DIR.glob("*.summary.json"), key=lambda p: -p.stat().st_mtime):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        out.append(
            {
                "kind": "视频",
                "when": _fmt(f.stat().st_mtime),
                "title": d.get("title") or f.stem,
                "chunks": None,
                "body": d,
                "file": str(f),
            }
        )

    # 书
    try:
        data = json.loads(BOOKS.read_text(encoding="utf-8"))
        for bid, meta in (data.get("books") or {}).items():
            chs = [c for c in meta.get("chapters") or [] if c.get("read")]
            last = max((str(c.get("read_at") or "") for c in chs), default="")
            out.append(
                {
                    "kind": "书",
                    "when": last[:16] or "-",
                    "title": meta.get("title") or bid,
                    "chunks": f"{len(chs)}/{len(meta.get('chapters') or [])} 章",
                    "body": meta,
                    "file": str(BOOKS),
                }
            )
    except Exception:
        pass

    out.sort(key=lambda r: r["when"], reverse=True)
    return out


def main() -> int:
    rs = rows()
    if not rs:
        print("   还没有任何总结")
        return 0

    show = None
    if "--show" in sys.argv:
        try:
            show = int(sys.argv[sys.argv.index("--show") + 1]) - 1
        except Exception:
            show = 0

    print(f"   共 {len(rs)} 条\n")
    for i, r in enumerate(rs, 1):
        tag = {"文档": "📄", "视频": "🎬", "书": "📚"}.get(r["kind"], "·")
        extra = f" · {r['chunks']}" if r["chunks"] else ""
        print(f"   {i:>2}. {tag} {r['when']} {r['kind']}{extra}")
        print(f"       {r['title']}")

    if show is not None and 0 <= show < len(rs):
        r = rs[show]
        print("\n   —— 完整内容 ——")
        b = r["body"]
        if r["kind"] == "文档":
            for s in b.get("summaries") or []:
                print("   " + s)
        elif r["kind"] == "视频":
            print("   " + (b.get("summary") or "")[:1500])
        else:
            for c in b.get("chapters") or []:
                if c.get("note"):
                    print(f"   [{c.get('idx')}] {c.get('title')}")
                    print("   " + str(c.get("note"))[:400].replace("\n", "\n   "))
            if b.get("review"):
                print("\n   心得：" + b["review"][:600])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
