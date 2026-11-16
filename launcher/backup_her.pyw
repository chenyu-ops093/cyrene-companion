# -*- coding: utf-8 -*-
"""双击这个文件 = 给她做一次备份（不弹黑框，结束弹一个结果窗）。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

try:
    import backup_her
except Exception as e:  # 极少见：tools 被改名/移动
    import ctypes

    ctypes.windll.user32.MessageBoxW(None, f"找不到备份脚本：{e}", "昔涟 · 备份失败", 0x10)
    raise SystemExit(1)

raise SystemExit(backup_her.main(gui=True))
