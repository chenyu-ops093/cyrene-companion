"""更进一步的恢复：把文字和"谁说的 / 什么时候"重新对上。

做法
    在原始字节里同时找三样东西：
      · 时间戳 2026-11-04 20:58:31
      · 角色标记 user / assistant
      · 一段中文文本
    按"离得最近"配对（同一个记录的字段通常挨在一起），再按字节位置排序 —— 
    WAL 基本是按写入顺序追加的，所以位置顺序≈时间顺序。

输出
    recovered_transcript.md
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

import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "recovered_transcript.md"

TS = re.compile(rb"20\d\d-\d\d-\d\d \d\d:\d\d:\d\d")
ROLE = re.compile(rb"(user|assistant)")
CJK = re.compile(
    r"[\u4e00-\u9fff][\u4e00-\u9fff\uff00-\uffef\u3000-\u303f0-9A-Za-z，。！？、；：「」『』（）…—～·♪\s]{7,}"
)

WINDOW = 600  # 字符窗口（在解码后的文本里找）


def collect(path: Path) -> list[dict]:
    raw = path.read_bytes()
    text = raw.decode("utf-8", "ignore")

    # 在解码文本里定位三类东西（用字符位置，便于比对远近）
    stamps = [(m.start(), m.group(0)) for m in TS.finditer(raw)]
    # 字节位置 → 字符位置的近似：按字节偏移解码前缀会太慢，改用文本里直接找
    roles = [(m.start(), m.group(1)) for m in re.finditer(r"(?<![\w])(user|assistant)(?![\w])", text)]
    texts = [(m.start(), " ".join(m.group(0).split())) for m in CJK.finditer(text)]
    return {"texts": texts, "roles": roles, "stamps": stamps, "src": path.name}


def nearest(items: list[tuple[int, str]], pos: int, limit: int = WINDOW):
    best = None
    for p, v in items:
        d = abs(p - pos)
        if d <= limit and (best is None or d < best[0]):
            best = (d, v)
    return best[1] if best else ""


def main() -> int:
    dirs = sorted(d for d in BASE.glob("recover_*") if d.is_dir())
    if not dirs:
        print("   没有快照目录")
        return 1
    d = dirs[-1]
    data = collect(d / "sessions.db-wal") if (d / "sessions.db-wal").is_file() else collect(d / "sessions.db")

    rows = []
    for pos, txt in data["texts"]:
        role = nearest(data["roles"], pos)
        rows.append((pos, role, txt))

    # 去重：同一段文字在很近的位置重复出现，只留一条
    seen: dict[str, int] = {}
    uniq = []
    for pos, role, txt in rows:
        key = txt[:50]
        if key in seen and abs(pos - seen[key]) < 2000:
            continue
        seen[key] = pos
        uniq.append((pos, role, txt))

    uniq.sort(key=lambda r: r[0])
    lines = ["# 恢复出来的对话（按写入顺序）", "", f"来源：{d.name}", ""]
    for pos, role, txt in uniq:
        who = "你" if role == "user" else ("她" if role == "assistant" else "·")
        lines.append(f"{who}：{txt}")
        lines.append("")
    OUT.write_text("\n".join(lines), encoding="utf-8")

    n_user = sum(1 for r in uniq if r[1] == "user")
    n_as = sum(1 for r in uniq if r[1] == "assistant")
    print(f"   共 {len(uniq)} 条（你 {n_user} / 她 {n_as} / 未知 {len(uniq)-n_user-n_as}）")
    print(f"   合计 {sum(len(x[2]) for x in uniq):,} 字 → {OUT.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
