"""把侧栏 11 个面板整合成 4 组，并用她的表情当图标（幂等、可回滚）。

结构：
    [sticker] 会话          → 会话 / 删除这个会话
    [sticker] 她的读书角    → 让她读文件 / 她想给你看的 / 她读过的
    [sticker] 她的心事      → 心情花圃 / 她的收藏 / 她记得的事 / 记忆状态
    [sticker] 设置与工具    → 系统设置 / 最近一次执行轨迹

做法：按 `    with st.expander("` 切段，重排 + 每段缩进 +4，外面套一个外层 expander。
备份：app.py.sidebar.bak（第一次运行时创建）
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
import shutil
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
APP = BASE / "app.py"
BAK = BASE / "app.py.sidebar.bak"

GROUPS = [
    (
        "会话",
        "happy",
        ["💬 会话", "🗑 删除这个会话"],
    ),
    (
        "她的读书角",
        "curious",
        ["📄 让她读文件", "💡 她想给你看的", "📖 她读过的"],
    ),
    (
        "她的心事",
        "love",
        ["🌸 心情花圃与纪念日", "💝 她的收藏", "🗂 她记得的事", "🧠 记忆状态"],
    ),
    (
        "设置与工具",
        "wink",
        ["⚙️ 系统设置", "🔍 最近一次执行轨迹 (Trace)"],
    ),
]

STICKER_TMPL = (
    '<div style="display:flex;align-items:center;gap:8px;margin:10px 0 2px 2px;">'
    '<img src="/static/stickers/{icon}.png" style="width:26px;height:26px;'
    'border-radius:8px;object-fit:cover;box-shadow:0 1px 4px rgba(255,140,170,.35);">'
    '<span style="font-size:14px;font-weight:600;color:#c2547a;letter-spacing:.5px;">{title}</span>'
    "</div>"
)


def main() -> int:
    text = APP.read_text(encoding="utf-8")
    if "SIDEBAR_GROUPED" in text:
        print("   已经整过了，跳过")
        return 0

    lines = text.splitlines(keepends=True)

    # 1) 找 sidebar 块
    start = next(i for i, ln in enumerate(lines) if ln.startswith("with st.sidebar:"))
    # sidebar 结束：下一个缩进 0 的非空行
    end = len(lines)
    for i in range(start + 1, len(lines)):
        ln = lines[i]
        if ln.strip() and not ln.startswith((" ", "\t")):
            end = i
            break

    block = lines[start:end]
    # 2) 切段：以 '    with st.expander("' 为界
    seg_starts = [i for i, ln in enumerate(block) if ln.startswith('    with st.expander("')]
    if not seg_starts:
        print("   ❌ 没找到侧栏面板")
        return 1

    header = block[: seg_starts[0]]
    segs: list[tuple[str, list[str]]] = []
    for idx, s in enumerate(seg_starts):
        e = seg_starts[idx + 1] if idx + 1 < len(seg_starts) else len(block)
        label_line = block[s]
        m = re.search(r'st\.expander\("([^"]+)"', label_line)
        label = m.group(1) if m else ""
        segs.append((label, block[s:e]))

    # 3) 分组取段
    used: set[str] = set()
    grouped: list[tuple[str, str, list[list[str]]]] = []
    for title, icon, labels in GROUPS:
        picked = []
        for want in labels:
            for label, seg in segs:
                if label.startswith(want) and label not in used:
                    picked.append(seg)
                    used.add(label)
                    break
        grouped.append((title, icon, picked))

    leftover = [seg for label, seg in segs if label not in used]
    if leftover:
        grouped[-1] = (grouped[-1][0], grouped[-1][1], grouped[-1][2] + leftover)

    # 4) 重组
    out = list(header)
    out.append("    # SIDEBAR_GROUPED: 由 patch_sidebar_groups.py 生成\n")
    for title, icon, group_segs in grouped:
        if not group_segs:
            continue
        out.append(
            "    st.markdown(\n"
            f"        '''{STICKER_TMPL.format(icon=icon, title=title)}''',\n"
            "        unsafe_allow_html=True,\n"
            "    )\n"
        )
        out.append(f'    with st.expander("{title}", expanded=False):\n')
        for seg in group_segs:
            for ln in seg:
                if not ln.strip():
                    out.append("\n")
                    continue
                out.append("    " + ln)

    lines[start:end] = out
    new_text = "".join(lines)

    if not BAK.is_file():
        shutil.copy2(APP, BAK)
        print("   已备份 app.py → app.py.sidebar.bak")

    APP.write_text(new_text, encoding="utf-8")
    print("   已重组为 4 组:", [g[0] for g in grouped if g[2]])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
