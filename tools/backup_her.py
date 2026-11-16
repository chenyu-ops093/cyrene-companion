# -*- coding: utf-8 -*-
"""她的一键备份。

只做一件事：把"她本人"（对话 / 长期记忆 / 状态 / 她的文本 / 钥匙）
复制到另一个盘，并验证复制结果。

用法
    python tools/backup_her.py            # 命令行
    double-click launcher/backup_her.pyw  # 无黑框，结束时弹窗

设计取舍
    * sessions.db 用 sqlite 的 backup API 取快照 —— 她正在聊天时也能取到一致副本
    * chroma_db / json / 文本是文件复制；她正在跑时建议先关（只是建议，不强制）
    * 备份里含 .env 与 api_secret.key（没有它们她就不能说话），所以
      备份文件夹里放了一张"别外发"的说明
    * 只保留最近 KEEP 份，更早的自动删
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

KEEP = 10

ROOT = Path(__file__).resolve().parent.parent

# 只备份"她"的东西；代码和文档在 git 里，不重复搬
FILE_PATTERNS = [
    # 对话与记忆
    "sessions.db",
    # 她自己的状态
    "*_state.json",
    "her_days.json",
    "her_wants.json",
    "her_own_name.json",
    "curiosity_items.json",
    "memory_recall.json",
    "callback_state.json",
    "inject_state.json",
    "reading_budget.json",
    "books_index.json",
    "book_ask.json",
    "promise_keys.json",
    "promise_usage.json",
    "promise_mentions.json",
    "user_blessings.json",
    "guest_gifts.json",
    "qq_seen.json",
    # 她说过的重话
    "heavy_lines.json",
    # 她的文本（git 里也有，单独放一份才好"原地复活"）
    "style.md",
    "principles_core.txt",
    "lore_canon.md",
    "lore_self.txt",
    "lore_card.txt",
    "lore_lines.md",
    # 钥匙
    ".env",
    "api_secret.key",
]

DIR_PATTERNS = [
    "chroma_db",
]

SKIP_SUFFIX = (".bak", ".wiped", ".lock", ".pyc")
SKIP_DIR_NAMES = {"__pycache__", ".git", "logs", "dist", "archive"}


def _bad(p: Path) -> bool:
    n = p.name
    if any(n.endswith(s) for s in SKIP_SUFFIX):
        return True
    if ".bak-" in n:
        return True
    return False


def _pick_dest() -> Path:
    for cand in (Path("D:/昔涟备份"), Path.home() / "昔涟备份"):
        try:
            cand.mkdir(parents=True, exist_ok=True)
            return cand
        except Exception:
            continue
    return Path.home() / "昔涟备份"


def _human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def _snapshot_db(src: Path, dst: Path) -> None:
    """用 sqlite backup API 取一致快照（她正在写也没关系）。"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(f"file:{src}?mode=ro", uri=True) as s:
        with sqlite3.connect(str(dst)) as d:
            s.backup(d)


def collect_targets() -> list[Path]:
    out: list[Path] = []
    for pat in FILE_PATTERNS:
        for p in ROOT.glob(pat):
            if p.is_file() and not _bad(p):
                out.append(p)
    for name in DIR_PATTERNS:
        p = ROOT / name
        if p.is_dir():
            out.append(p)
    # 去重、稳定排序
    seen = set()
    uniq = []
    for p in out:
        k = str(p).lower()
        if k in seen:
            continue
        seen.add(k)
        uniq.append(p)
    return sorted(uniq)


def _copy_dir(src: Path, dst: Path) -> tuple[int, int]:
    files = 0
    total = 0
    for dp, dns, fns in os.walk(src):
        dns[:] = [d for d in dns if d not in SKIP_DIR_NAMES]
        rel = Path(dp).relative_to(src)
        (dst / rel).mkdir(parents=True, exist_ok=True)
        for fn in fns:
            s = Path(dp) / fn
            if _bad(s):
                continue
            d = dst / rel / fn
            shutil.copy2(s, d)
            files += 1
            total += d.stat().st_size
    return files, total


def backup(gui: bool = False) -> tuple[bool, str]:
    if not (ROOT / "config.py").exists():
        return False, f"找不到项目目录：{ROOT}"

    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    dest_root = _pick_dest()
    dest = dest_root / stamp
    data_dir = dest / "数据"
    text_dir = dest / "她的文本"
    keys_dir = dest / "钥匙"
    for d in (data_dir, text_dir, keys_dir):
        d.mkdir(parents=True, exist_ok=True)

    manifest = {"when": datetime.now().isoformat(timespec="seconds"), "root": str(ROOT), "items": []}
    files = 0
    total = 0
    errors: list[str] = []

    for src in collect_targets():
        try:
            if src.is_dir():
                n, size = _copy_dir(src, data_dir / src.name)
                files += n
                total += size
                manifest["items"].append({"kind": "dir", "name": src.name, "files": n, "bytes": size})
            elif src.name == "sessions.db":
                _snapshot_db(src, data_dir / "sessions.db")
                size = (data_dir / "sessions.db").stat().st_size
                files += 1
                total += size
                manifest["items"].append({"kind": "db", "name": "sessions.db", "bytes": size})
            else:
                sub = keys_dir if src.name in (".env", "api_secret.key") else (
                    text_dir if src.suffix in (".md", ".txt") else data_dir
                )
                shutil.copy2(src, sub / src.name)
                size = (sub / src.name).stat().st_size
                files += 1
                total += size
                manifest["items"].append({"kind": "file", "name": src.name, "bytes": size})
        except Exception as e:  # 单个文件失败不影响其它
            errors.append(f"{src.name}: {e}")

    # 校验：新目录里的文件数必须和清单一致
    got = sum(1 for _ in dest.rglob("*") if _.is_file())
    ok = (len(errors) == 0) and got >= files

    (dest / "_备份清单.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (dest / "_里面有钥匙_别外发.txt").write_text(
        "这个文件夹里有她的数据和 API 钥匙（.env / api_secret.key）。\n"
        "放在自己的 U 盘或私有网盘；不要发给别人，也不要传公开仓库。\n\n"
        f"备份时间：{manifest['when']}\n"
        f"来源电脑：{ROOT}\n",
        encoding="utf-8",
    )

    # 保留最近 KEEP 份
    removed = []
    try:
        olds = sorted([p for p in dest_root.iterdir() if p.is_dir() and p.name[:2].isdigit()])
        for p in olds[:-KEEP]:
            shutil.rmtree(p, ignore_errors=True)
            removed.append(p.name)
    except Exception:
        pass

    log = ROOT / "logs" / "backup.log"
    log.parent.mkdir(exist_ok=True)
    with log.open("a", encoding="utf-8") as f:
        f.write(
            f"{manifest['when']}\t{dest}\t{files} files\t{_human(total)}\t"
            f"{'OK' if ok else 'CHECK'}\t{'; '.join(errors) if errors else ''}\n"
        )

    lines = [
        f"备份完成：{files} 个文件，{_human(total)}",
        f"位置：{dest}",
        f"保留最近 {KEEP} 份" + (f"，已清理 {len(removed)} 份旧备份" if removed else ""),
    ]
    if errors:
        lines.append("")
        lines.append("有 " + str(len(errors)) + " 项没复制成功：")
        lines.extend(errors[:5])
    if not ok and not errors:
        lines.append("")
        lines.append(f"注意：目录里实际 {got} 个文件，清单记了 {files} 个，请看一眼。")
    return ok, "\n".join(lines)


def _msgbox(title: str, text: str) -> None:
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, title, 0x40 | 0x1000)  # 图标 i + 置顶
    except Exception:
        print(text)


def main(gui: bool = False) -> int:
    try:
        ok, msg = backup(gui=gui)
    except Exception as e:
        ok, msg = False, f"备份失败：{e}"
    if gui:
        _msgbox("昔涟 · 备份" + ("成功" if ok else "有问题"), msg)
    else:
        print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    raise SystemExit(main(gui=False))
