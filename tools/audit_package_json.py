"""审计发布包里所有 json：多少条、有没有私人内容。

为什么单独做
    heavy_lines.json / her_wants.json 是"她跟你说过的话"，字段能剥，
    文字剥不掉。这类"有记录的 json"得逐个看，不能只看字段。
"""

import json
import sys
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ZIP = Path(sys.argv[1] if len(sys.argv) > 1 else "dist/xilian-offline-20261203.zip")

# 文字层面的"私人痕迹"（不是字段）
PRIVATE_WORDS = [
    "妈妈", "爸爸", "室友", "学校", "上班", "公司", "生日", "男朋友", "女朋友",
    "chenyu", "伙伴他", "他说", "她妈", "家里", "电话", "请假", "宿舍", "考试",
]

rows = []
with zipfile.ZipFile(ZIP) as zf:
    for info in zf.infolist():
        if info.is_dir() or not info.filename.endswith(".json"):
            continue
        try:
            raw = zf.read(info.filename).decode("utf-8", errors="ignore")
            data = json.loads(raw)
        except Exception:
            continue
        if isinstance(data, dict):
            n = sum(len(v) for v in data.values() if isinstance(v, list))
        elif isinstance(data, list):
            n = len(data)
        else:
            n = 0
        if n == 0:
            continue
        hits = [w for w in PRIVATE_WORDS if w in raw]
        rows.append((info.filename, n, round(len(raw) / 1024, 1), hits))

rows.sort(key=lambda r: -r[1])
print(f"   包里有 {len(rows)} 个非空 json：\n")
print(f"   {'文件':46s} {'条数':>5s} {'KB':>7s}  可疑词")
for name, n, kb, hits in rows[:40]:
    flag = ",".join(hits[:4]) if hits else ""
    print(f"   {name:46s} {n:5d} {kb:7.1f}  {flag}")
