"""从素材池里给她挑"今天做的两件小事"。

规则
    · 1 条跟当天天气搭（晴/雨/雾…），1 条不分天气
    · 抽过记 30 天，期间不再抽
    · 同一天重复调用返回同一组（结果存在 her_days.json 里，这里只兜底）

对外
    pick(day, weather_kind) -> list[str]
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import config

POOL_FILE = config.BASE_DIR / "her_small_things.json"
USED_FILE = config.BASE_DIR / "her_things_used.json"
KEEP_DAYS = 30


def _load_pool() -> list[dict]:
    try:
        data = json.loads(POOL_FILE.read_text(encoding="utf-8"))
        items = data.get("items") if isinstance(data, dict) else data
        return [x for x in (items or []) if isinstance(x, dict) and x.get("text")]
    except Exception:
        return []


def _load_used() -> dict[str, str]:
    try:
        if USED_FILE.is_file():
            d = json.loads(USED_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return {str(k): str(v) for k, v in d.items()}
    except Exception:
        pass
    return {}


def _save_used(used: dict[str, str]) -> None:
    try:
        # 只留最近 KEEP_DAYS 天
        cutoff = time.time() - KEEP_DAYS * 86400
        keep = {}
        for k, v in used.items():
            try:
                if time.mktime(time.strptime(v[:10], "%Y-%m-%d")) >= cutoff:
                    keep[k] = v
            except Exception:
                continue
        USED_FILE.write_text(json.dumps(keep, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def _h(*parts: str) -> int:
    return int(hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:8], 16)


def pick(day: str, weather_kind: str = "sun", owner: str = "local") -> list[str]:
    pool = _load_pool()
    if not pool:
        return []
    used = _load_used()
    free = [x for x in pool if x["id"] not in used]
    if len(free) < 2:  # 池子被抽干了就整个重来
        used = {}
        free = list(pool)

    matched = [x for x in free if x.get("tag") == weather_kind]
    anyc = [x for x in free if x.get("tag") == "any"]

    out: list[str] = []
    seed = _h(day, str(owner or "local"))

    def take(cands: list[dict], salt: int) -> None:
        if not cands:
            return
        x = cands[(seed + salt) % len(cands)]
        out.append(str(x["text"]))
        used[x["id"]] = day

    take(matched, 0)
    take(anyc, 7)

    # 不够时只在「同天气」和「不分天气」里补，不跨天气
    # （以前会补成"雪天在说雨点落在窗台"，一眼就假）
    if len(out) < 2:
        rest = [x for x in free if x.get("tag") in (weather_kind, "any") and x["id"] not in used]
        take(rest, 13)

    _save_used(used)
    return out
