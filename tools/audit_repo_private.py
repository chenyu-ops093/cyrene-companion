"""扫仓库（git 跟踪的文件）里还有没有私人内容——Source code 那两个包就是它。"""

import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parent
while BASE != BASE.parent and not (BASE / "config.py").exists():
    BASE = BASE.parent

# 只扫文本类
EXTS = {".md", ".txt", ".json", ".py", ".md", ".yaml", ".yml", ".csv", ".html", ".js"}
WORDS = [
    "妈妈", "爸爸", "室友", "宿舍", "学校", "上班", "公司", "生日", "男朋友", "女朋友",
    "电话", "请假", "考试", "家里", "chenyu",
]

files = subprocess.run(["git", "-c", "core.quotepath=false", "ls-files"],
                       cwd=str(BASE), capture_output=True, text=True,
                       encoding="utf-8", errors="ignore").stdout.splitlines()

hits: dict[str, list[str]] = {}
for f in files:
    p = BASE / f
    if p.suffix.lower() not in EXTS or not p.is_file():
        continue
    try:
        t = p.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    found = [w for w in WORDS if w in t]
    if found:
        hits[f] = found

print(f"   扫了 {len(files)} 个跟踪文件，命中 {len(hits)} 个：\n")
for f, ws in sorted(hits.items(), key=lambda kv: -len(kv[1])):
    print(f"   {f:52s} {','.join(ws[:6])}")
