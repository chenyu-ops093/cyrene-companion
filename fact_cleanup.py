"""过期"当天型"事实清扫：把 7 天前记下、还带着近期/今天/明天这类时效词的事实结掉。

为什么
    有些事实是"当天型"的：key 里带"近期"（近期梦境、近期状态），
    或 value 里带"等会/今天/现在/今晚/明天"（等他今天说的、今晚要做的）。
    过了一周还没被结掉，多半是当时随口一说的念头，再挂着会显得"她记得这种小事"。

做法
    · 只动 status='open' 且满足下面三条的事实：
      （key 含"近期" 或 value 含 等会/今天/现在/今晚/明天 任一）
      且 updated_at 距今 > 7 天；
    · 并且这条事实不是"喜欢/身份/观念"类——用 fact_age.kind_of() 分一下，
      trait / core / relation 一律不碰（喜好、身份、关系不该因"过了几天"就结掉）；
    · 只把 status 从 'open' 改成 'settled'（不删除）。

用法
    python fact_cleanup.py           先 dry-run，只打印"会改哪几条"
    python fact_cleanup.py --apply   真的落库（把 status 改成 settled）
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

try:
    import config
except Exception:  # 不在项目根目录也能跑：直接落在 sessions.db 旁边
    config = None

# 当天型时效词：value 命中任一即视为"当天型"
DAY_WORDS = ("等会", "今天", "现在", "今晚", "明天")
# key 命中即视为"当天型"
KEY_WORD = "近期"
# 超过多少天算"过期"
STALE_DAYS = 7

# 喜欢/身份/观念类：fact_age.kind_of 会归成这几个，一律不碰
KEEP_KINDS = {"relation", "core", "trait"}


def _today() -> date:
    return date.today()


def _db_path() -> Path:
    if config is not None:
        try:
            return Path(config.SESSION_DB)
        except Exception:
            pass
    return Path(__file__).with_name("sessions.db")


def _days_since(stamp) -> int:
    """updated_at 距今多少天；解析不了就按 0 天算（不误杀）。"""
    today = _today()
    try:
        s = str(stamp or "").strip()
        if len(s) >= 19:
            s = s[:19]
        dt = datetime.strptime(s, "%Y-%m-%d %H:%M:%S").date()
    except Exception:
        try:
            dt = datetime.strptime(str(stamp or "")[:10], "%Y-%m-%d").date()
        except Exception:
            return 0
    return max(0, (today - dt).days)


def kind_of(item: dict) -> str:
    """复用 fact_age 的分类（只看键名/值，与那条文件同一套标准）。"""
    try:
        import fact_age
    except Exception:
        return "minor"
    return fact_age.kind_of(item)


def is_stale_day_fact(row: dict) -> bool:
    """这条 open 事实是不是"过期当天型"（该结掉、且不是喜欢/身份/观念类）。"""
    key = str(row.get("key") or "")
    value = str(row.get("value") or "")
    is_day = (KEY_WORD in key) or any(w in value for w in DAY_WORDS)
    if not is_day:
        return False
    if _days_since(row.get("updated_at")) <= STALE_DAYS:
        return False
    if kind_of(row) in KEEP_KINDS:
        return False
    return True


def scan(con: sqlite3.Connection) -> list[dict]:
    cur = con.execute(
        "SELECT key, value, status, updated_at FROM facts WHERE status='open'"
    )
    cols = [d[0] for d in cur.description]
    out = []
    for row in cur.fetchall():
        item = dict(zip(cols, row))
        if is_stale_day_fact(item):
            out.append(item)
    return out


def apply(con: sqlite3.Connection, items: list[dict]) -> int:
    n = 0
    for it in items:
        cur = con.execute(
            "UPDATE facts SET status='settled' WHERE key=? AND status='open'",
            (it["key"],),
        )
        n += cur.rowcount
    return n


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(description="清扫过期的当天型事实")
    ap.add_argument("--apply", action="store_true", help="真的落库（默认只打印）")
    ns = ap.parse_args(argv)

    con = sqlite3.connect(str(_db_path()), timeout=10)
    try:
        items = scan(con)
        if not items:
            print("没有过期事实。")
            return 0
        print(f"以下 {len(items)} 条过期事实{'（将标记为 settled）' if ns.apply else '（dry-run，不落库）'}：")
        for it in items:
            key = str(it["key"]).split("::")[-1]
            value = str(it["value"])[:40]
            print(f"  - {key}: {value}  (updated_at={it['updated_at']})")
        if ns.apply:
            changed = apply(con, items)
            con.commit()
            print(f"已把 {changed} 条标记为 settled。")
        else:
            print("（加 --apply 才落库）")
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    raise SystemExit(main())
