"""检查技能包是否完整、有没有把自己写崩。

用法：python skills/xilian-persona/scripts/check_skill.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
REFS = ["persona.md", "style.md", "judgment.md", "runtime.md", "life.md"]

errors: list[str] = []
warns: list[str] = []

skill = BASE / "SKILL.md"
if not skill.is_file():
    errors.append("缺 SKILL.md")
else:
    text = skill.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        errors.append("SKILL.md 没有 frontmatter（--- 包裹的 name/description）")
    else:
        fm = m.group(1)
        if "name:" not in fm:
            errors.append("frontmatter 缺 name")
        if "description:" not in fm:
            errors.append("frontmatter 缺 description")
        if len(fm) < 80:
            warns.append("description 偏短，可能不会被正确触发")
    if "## 三条底线" not in text:
        warns.append("SKILL.md 结构里没找到『三条底线』")

for name in REFS:
    p = BASE / "references" / name
    if not p.is_file():
        errors.append(f"缺 references/{name}")
        continue
    body = p.read_text(encoding="utf-8").strip()
    if len(body) < 200:
        errors.append(f"references/{name} 太短（{len(body)} 字），可能没写完")
    # 禁用词：读着像 AI 的那些
    bad_section = False
    for line in body.splitlines():
        if line.startswith("#"):
            bad_section = any(k in line for k in ("别用", "禁用", "不要用"))
            continue
        if bad_section:
            continue
        for bad in ("接住", "接不住", "托住"):
            if bad in line and not any(k in line for k in ("别用", "不要", "禁用", "别做")):
                warns.append(f"references/{name} 里出现了『{bad}』：{line.strip()[:40]}")
                break

total = len(skill.read_text(encoding="utf-8")) if skill.is_file() else 0
for name in REFS:
    p = BASE / "references" / name
    if p.is_file():
        total += len(p.read_text(encoding="utf-8"))

print(f"   技能包：{BASE}")
print(f"   总字数：{total}")
print(f"   文件：SKILL.md + {len(REFS)} 个 references")
if warns:
    for w in warns:
        print("   ⚠️ ", w)
if errors:
    for e in errors:
        print("   ❌ ", e)
    sys.exit(1)
print("   ✅ 结构完整")
