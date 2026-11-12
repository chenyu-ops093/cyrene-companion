"""哪些功能在"悄悄坏掉"。

`swallow.quiet()` 每吞掉一次异常就记一笔；这个脚本把它排出来。

用法
    python tools/silent_report.py            # 最近累计 top 20
    python tools/silent_report.py --write    # 写 docs/静默失败.md
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")


def main() -> int:
    write = "--write" in sys.argv
    state = ROOT / "silent_failures.json"
    try:
        data = json.loads(state.read_text(encoding="utf-8")) if state.is_file() else {}
    except Exception:
        data = {}

    rows = sorted(((v.get("count", 0), k, v) for k, v in data.items()), reverse=True)
    total = sum(n for n, _, _ in rows)
    print(f"   静默失败合计 {total} 次，涉及 {len(rows)} 个位置")
    for n, tag, v in rows[:20]:
        print(f"      {n:>4}  {tag}  ← {v.get('error', '')[:48]}")

    if write:
        out = ROOT / "docs" / "静默失败.md"
        lines = [
            "# 静默失败统计",
            "",
            f"> {datetime.now().strftime('%Y-%m-%d %H:%M')} 生成。来源：`swallow.quiet()` 累计。",
            "",
            "| 次数 | 位置 | 最近一次 | 最后的错误 |",
            "|---|---|---|---|",
        ]
        for n, tag, v in rows:
            lines.append(f"| {n} | `{tag}` | {v.get('last', '')} | {str(v.get('error', ''))[:60]} |")
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"   已写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
