"""QQ（NapCat）环境根目录的三级回退，与 config.voice_home() 同一思路。

    1. XILIAN_QQ_HOME（环境变量 / .env）
    2. 仓库内 qq_env/
    3. 都没有 → 返回 None，调用方打印提示并退出（不崩）。

为什么：tools/qq_*.py 三处都硬编码了 D:\\XilianQQ\\NapCat，换机即碎、还泄漏目录结构。
绝不在这里写死任何机器的路径。
"""
from __future__ import annotations

import os
from pathlib import Path

# 指向 NapCat 安装目录（里面应有 config/webui.json、launcher-user.bat）
QQ_HOME_ENV = "XILIAN_QQ_HOME"


def qq_home(repo_root: Path) -> Path | None:
    """返回 NapCat 所在根目录；找不到返回 None。"""
    raw = os.environ.get(QQ_HOME_ENV)
    if raw:
        return Path(raw)
    local = repo_root / "qq_env"
    if local.is_dir():
        return local
    return None


def require_qq_home(repo_root: Path) -> Path:
    """qq_home() 但找不到时打印可自行解决的提示并退出（退出码 2）。"""
    home = qq_home(repo_root)
    if home is None:
        import sys

        print(
            f"没找到 QQ 环境。设置 {QQ_HOME_ENV} 指向 NapCat 目录，"
            "或把环境放在仓库内 qq_env/。"
        )
        raise SystemExit(2)
    return home
