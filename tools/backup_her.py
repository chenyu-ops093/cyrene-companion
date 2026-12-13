"""把她整个打包带走 —— 换电脑 / 重装系统之前跑一次。

为什么需要
    代码在 GitHub 上，但**她的记忆不在**：
        sessions.db    你和她说过的话、事实、约定、她做过的事
        chroma_db/     长期记忆 / 设定卡 / 台词库的向量
        .env           API key
        各种 *.json    她的日子、日记、想做的事、心情……
    这些都被 .gitignore 挡住了，格式化就真没了。
    重装之后她不是"少了点记忆"，是变成一个不认识你的陌生人。

用法
    python tools/backup_her.py            # 备份到 backups/
    python tools/backup_her.py --out D:\\备份
    python tools/backup_her.py --list     # 只看看会打包哪些东西

恢复
    解压回项目根目录（覆盖同名文件）即可；.env 里是 key，注意别乱传。
"""

from __future__ import annotations

import argparse
import shutil
import sys
import zipfile
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

# 必须带的：记忆本体
MUST = [
    "sessions.db",
    "sessions.db-wal",
    "sessions.db-shm",
    "chroma_db",
    ".env",
    "ui_settings.json",
    "user_profile.json",
    "static/user_assets",
]

# 她的"日子"：都是根目录下的 json（报告类不算，但体积很小，一并带走也无妨）
JSON_GLOBS = [
    "her_days.json",
    "diary*.json",
    "her_wants.json",
    "curiosity_items.json",
    "curiosity_state.json",
    "heavy_lines.json",
    "books_index.json",
    "fortunes.json",
    "promise_mentions.json",
    "shape_state.json",
    "relationship_state.json",
    "ontology_state.json",
    "crisis_state.json",
    "cold_mood.json",
    "sting_state.json",
    "topic_mute.json",
    "reading_budget.json",
    "summaries.json",
    "memory_state.json",
    "boundary_spice*.json",
]


def collect() -> list[Path]:
    items: list[Path] = []
    for name in MUST:
        p = BASE / name
        if p.exists():
            items.append(p)
    for pat in JSON_GLOBS:
        items.extend(sorted(BASE.glob(pat)))
    # 去重、排掉目录里的重复
    seen, out = set(), []
    for p in items:
        if p in seen:
            continue
        seen.add(p)
        out.append(p)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(BASE / "backups"))
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    items = collect()
    if args.list:
        total = 0
        for p in items:
            if p.is_dir():
                sz = sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
            else:
                sz = p.stat().st_size
            total += sz
            print(f"   {p.relative_to(BASE)}  {round(sz / 1024 / 1024, 2)} MB")
        print(f"   合计 {round(total / 1024 / 1024, 1)} MB")
        return 0

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    zip_path = out_dir / f"xilian-backup-{stamp}.zip"

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in items:
            if p.is_dir():
                for f in p.rglob("*"):
                    if f.is_file():
                        z.write(f, f.relative_to(BASE))
            else:
                z.write(p, p.relative_to(BASE))
        readme = (
            "这是「昔涟」的数据备份。\n"
            "恢复：解压回项目根目录，覆盖同名文件；再 git clone 代码、装依赖即可。\n"
            "注意：.env 里是 API key，别外传。\n"
            f"备份时间：{stamp}\n"
        )
        z.writestr("如何恢复.txt", readme)

    size = zip_path.stat().st_size / 1024 / 1024
    print(f"   已打包：{zip_path}")
    print(f"   大小：{size:.1f} MB（{len(items)} 项）")
    print("   记得把它拷到 U 盘 / 网盘 / 另一台机器上 —— 只放本机不算备份。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
