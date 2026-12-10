"""她那边今天的天气：确定性抽取，按季节加权。

为什么要有
    她现在会说"外面天不错"这种凭空的话；也没有"她不在你这里"这个事实。
    这里给一个"她自己所在地"的天气，同一天固定，写进当天卡片。

对外
    today(day=None) -> dict   {"kind": "sun", "name": "晴", "line": "晴，光很足"}
    kinds_for_month(month) -> list[str]
"""

from __future__ import annotations

import hashlib
import time
from datetime import date, datetime

# 天气类型 → 名称 + 一句客观描述（不带情绪、不谈伙伴）
# 天气本身只给"短事实"：具体景象交给素材（否则两边会说同一件事）
KINDS: dict[str, tuple[str, str]] = {
    "sun": ("晴", "晴"),
    "cloud": ("阴", "阴"),
    "fog": ("雾", "有雾"),
    "rain": ("小雨", "下小雨"),
    "storm": ("大雨", "雨很大"),
    "wind": ("大风", "风很大"),
    "snow": ("雪", "在下雪"),
}

# 按月份的权重（春夏秋冬不同，雪只在冬天）
_SEASON_WEIGHTS: dict[int, dict[str, int]] = {
    1: {"cloud": 3, "fog": 2, "rain": 1, "wind": 2, "snow": 4, "sun": 2},
    2: {"cloud": 3, "fog": 2, "rain": 2, "wind": 2, "snow": 2, "sun": 2},
    3: {"sun": 4, "cloud": 3, "wind": 3, "fog": 1, "rain": 2},
    4: {"sun": 4, "cloud": 3, "rain": 3, "wind": 2, "fog": 1},
    5: {"sun": 5, "cloud": 2, "rain": 3, "wind": 1, "fog": 1},
    6: {"sun": 4, "rain": 4, "cloud": 2, "storm": 1, "wind": 1},
    7: {"sun": 4, "rain": 3, "storm": 2, "cloud": 2},
    8: {"sun": 4, "rain": 3, "storm": 1, "cloud": 2, "wind": 1},
    9: {"sun": 4, "cloud": 3, "wind": 2, "rain": 2, "fog": 1},
    10: {"sun": 3, "cloud": 3, "wind": 2, "fog": 2, "rain": 2},
    11: {"cloud": 3, "fog": 3, "wind": 2, "rain": 2, "sun": 2},
    12: {"cloud": 4, "fog": 2, "snow": 3, "wind": 2, "sun": 2},
}

# 她的"地点"只是一个固定词：不跟伙伴所在城市绑定
_PLACE = "她那边"


def _seed(day: str) -> str:
    return hashlib.sha256(f"her-weather|{_PLACE}|{day}".encode("utf-8")).hexdigest()


def kinds_for_month(month: int) -> list[str]:
    w = _SEASON_WEIGHTS.get(month) or _SEASON_WEIGHTS[4]
    out: list[str] = []
    for kind, n in w.items():
        out.extend([kind] * max(0, int(n)))
    return out


def today(day: str | None = None) -> dict:
    d = day or date.today().isoformat()
    try:
        month = int(str(d).split("-")[1])
    except Exception:
        month = datetime.now().month
    pool = kinds_for_month(month)
    if not pool:
        pool = ["sun"]
    h = int(_seed(d)[:8], 16)
    kind = pool[h % len(pool)]
    name, line = KINDS.get(kind, (kind, kind))
    return {"kind": kind, "name": name, "line": line, "date": d}


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    for i in range(3):
        d = date.fromordinal(date.today().toordinal() + i).isoformat()
        print(d, today(d))
