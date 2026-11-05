"""把她的 QQ 拉进群：列出群、加白名单。

用法
    python qq_group_add.py            # 只列群（需要 NapCat 已登录）
    python qq_group_add.py 12345678   # 把这个群加入白名单
    python qq_group_add.py --list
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

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

import requests

BASE = Path(__file__).resolve().parents[1]
CFG_FILE = BASE / "qq_bridge.json"


def cfg() -> dict:
    try:
        return json.loads(CFG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"api": "http://127.0.0.1:3000", "token": "", "group_ids": []}


def api(path: str, payload: dict) -> dict:
    c = cfg()
    headers = {"Content-Type": "application/json"}
    if c.get("token"):
        headers["Authorization"] = f"Bearer {c['token']}"
    r = requests.post(f"{str(c.get('api') or 'http://127.0.0.1:3000').rstrip('/')}{path}",
                      json=payload, headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()


def list_groups() -> list[dict]:
    data = api("/get_group_list", {}).get("data") or []
    return data if isinstance(data, list) else []


def save_group(gid: str) -> None:
    c = cfg()
    groups = [str(x) for x in (c.get("group_ids") or [])]
    if gid not in groups:
        groups.append(gid)
    c["group_ids"] = groups
    c.setdefault("group_at_only", True)
    c.setdefault("group_max_chars", 120)
    CFG_FILE.write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"   已加入白名单：{gid}（现在共 {len(groups)} 个群）")


def main() -> int:
    args = [a for a in sys.argv[1:] if a.strip()]
    try:
        groups = list_groups()
    except Exception as exc:
        print(f"   连不上 NapCat（{type(exc).__name__}）。先登录 QQ：python qq_status.py")
        return 1

    if not groups:
        print("   她已经加入的群：没有。先在 QQ 里把她拉进群，再跑一次。")
        return 0

    print("   她所在的群：")
    for g in groups:
        print(f"      {g.get('group_id')}  {g.get('group_name')}  ({g.get('member_count')} 人)")

    if args and args[0].isdigit():
        save_group(args[0])
        print("   现在群里 @ 她，她才会回（别人说话她不理）。")
    else:
        print("\n   要把哪个群加进白名单？跑：python qq_group_add.py <群号>")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
