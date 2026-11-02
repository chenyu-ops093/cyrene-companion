"""「涟漪签」：每天一支签，按（人 + 日期）确定性抽取。

设计要点
- **一天一签**：同一天重复抽，永远是同一支（有仪式感，也防刷屏）；第二天自动换新。
- **按人分开**：用 owner 参与哈希，你和别人抽到的不是同一支。
- **混合签池**：`fortunes.json` 里的公共签 + 「伙伴自己写的句子」。
  伙伴自己写的存在 `config.BLESSINGS_FILE`（云端在 /data 上，重新部署不会丢），
  按 owner 分开保存，不会串到别人那里。
- **零 API 成本**：签文全在本地文件里，抽签不调用模型。
- **不写记忆**：签文绝不落进长期记忆/事实清单，避免她以后"记得"预测过什么。

文件格式见 fortunes.json 里的 _readme / _怎么自己加签。
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

import config

FORTUNE_FILE = config.BASE_DIR / "fortunes.json"
USER_FILE = config.BLESSINGS_FILE

_base_cache: dict = {"mtime": None, "slips": [], "blessings": [], "blessing_chance": 5}
_user_cache: dict = {"mtime": None, "owners": {}}
_logger = config.get_logger()


# ---------------------------------------------------------------- 读取
def _load_base() -> dict:
    """读取 fortunes.json（带修改时间缓存）。返回 {"slips", "blessings", "blessing_chance"}。"""
    try:
        mtime = FORTUNE_FILE.stat().st_mtime
    except OSError:
        return {"slips": [], "blessings": [], "blessing_chance": 5}

    if _base_cache["mtime"] == mtime:
        return _base_cache

    slips: list[dict] = []
    blessings: list[str] = []
    chance = 5
    try:
        data = json.loads(FORTUNE_FILE.read_text(encoding="utf-8"))

        # 「多久抽到一次伙伴写的句子」：1/N，默认 5；写 1 或 0 会被夹到 2
        try:
            chance = max(2, int(data.get("blessing_chance") or 5))
        except (TypeError, ValueError):
            chance = 5

        for item in data.get("slips") or []:
            if not isinstance(item, dict):
                continue
            text = str(item.get("宜") or "").strip()
            avoid = str(item.get("忌") or "").strip()
            luck = str(item.get("运势") or "").strip()
            if not (text or avoid or luck):
                continue
            slips.append(
                {
                    "宜": text,
                    "忌": avoid,
                    "运势": luck,
                    "签文": str(item.get("签文") or "").strip(),
                }
            )
        for item in data.get("blessings") or []:
            value = item.get("text") if isinstance(item, dict) else item
            if isinstance(value, str) and value.strip():
                blessings.append(value.strip())
    except Exception as exc:
        _logger.warning("读取签文库失败（本次不抽签）：%s", exc)
        return {"slips": [], "blessings": [], "blessing_chance": 5}

    _base_cache.update(
        {"mtime": mtime, "slips": slips, "blessings": blessings, "blessing_chance": chance}
    )
    return _base_cache


def _load_user() -> dict:
    """读取"伙伴自己写的句子"（按人分组）。文件不存在就当作空。"""
    try:
        mtime = USER_FILE.stat().st_mtime
    except OSError:
        return {}

    if _user_cache["mtime"] == mtime:
        return _user_cache["owners"]

    owners: dict[str, list[str]] = {}
    try:
        data = json.loads(USER_FILE.read_text(encoding="utf-8"))
        for owner, items in (data.get("owners") or {}).items():
            if not isinstance(items, list):
                continue
            cleaned = [str(x).strip() for x in items if str(x).strip()]
            if cleaned:
                owners[str(owner)] = cleaned
    except Exception as exc:
        _logger.warning("读取伙伴自写签失败（忽略）：%s", exc)

    _user_cache.update({"mtime": mtime, "owners": owners})
    return owners


def _save_user(owners: dict[str, list[str]]) -> bool:
    """原子写入（先写临时文件再替换），避免写一半把文件弄坏。"""
    try:
        USER_FILE.parent.mkdir(parents=True, exist_ok=True)
        temp = USER_FILE.with_suffix(f".tmp{os.getpid()}")
        temp.write_text(
            json.dumps({"owners": owners}, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(temp, USER_FILE)
        _user_cache["mtime"] = None   # 让下次读取重新加载
        return True
    except Exception as exc:
        _logger.warning("保存伙伴自写签失败：%s", exc)
        return False


# ---------------------------------------------------------------- 抽签
def _seed(owner: str, day: str, salt: str = "base") -> int:
    """把（人 + 日期 + 用途）揉成一个整数种子。

    salt 的作用：让"是否抽到自写句"和"抽第几条"用**互不相关**的随机数，
    否则会出现"6 条里只有 3 条能被抽到"这种相关性 bug（踩过）。
    """
    raw = f"{owner or 'local'}|{day}|{salt}".encode("utf-8")
    return int(hashlib.sha256(raw).hexdigest()[:12], 16)


def today() -> str:
    """今天（按服务器本地时区；云端已设 Asia/Shanghai）。"""
    return datetime.now().strftime("%Y-%m-%d")


def _pool(owner: str) -> tuple[list[dict], list[str], int]:
    """某个人的可用签池：公共签 + 他自己写的句子。"""
    base = _load_base()
    mine = _load_user().get(owner or "local") or []
    blessings = list(base["blessings"]) + mine
    return base["slips"], blessings, base["blessing_chance"]


def draw(owner: str = "local", day: str | None = None) -> dict:
    """抽今天的签。返回 dict（含 ok/text 字段），抽不到时 ok=False。"""
    day = day or today()
    owner = owner or "local"
    slips, blessings, chance = _pool(owner)
    if not slips and not blessings:
        return {"ok": False, "day": day, "error": "签文库是空的（检查 fortunes.json）"}

    seed = _seed(owner, day)

    # 约 1/N 概率从"公共祝福 + 自己写的句子"里抽一句
    if blessings and seed % chance == 0:
        text = blessings[_seed(owner, day, "blessing") % len(blessings)]
        return {
            "ok": True,
            "day": day,
            "source": "blessing",
            "签文": text,
            "text": f"【今日涟漪签 · {day[5:]}】\n{text}",
        }

    if not slips:
        text = blessings[_seed(owner, day, "blessing") % len(blessings)]
        return {
            "ok": True,
            "day": day,
            "source": "blessing",
            "签文": text,
            "text": f"【今日涟漪签 · {day[5:]}】\n{text}",
        }

    slip = slips[_seed(owner, day, "slip") % len(slips)]
    lines = [f"【今日涟漪签 · {day[5:]}】"]
    if slip["宜"]:
        lines.append(f"宜：{slip['宜']}")
    if slip["忌"]:
        lines.append(f"忌：{slip['忌']}")
    if slip["运势"]:
        lines.append(f"运势：{slip['运势']}")
    if slip["签文"]:
        lines.append(f"—— {slip['签文']}")
    return {
        "ok": True,
        "day": day,
        "source": "slip",
        "宜": slip["宜"],
        "忌": slip["忌"],
        "运势": slip["运势"],
        "签文": slip["签文"],
        "text": "\n".join(lines),
    }


# ---------------------------------------------------------------- 自己写
MAX_LEN = 60


def add_blessing(text: str, owner: str = "local") -> dict:
    """把伙伴写的一句话加进他自己的签池。"""
    text = " ".join(str(text or "").split()).strip()
    if not text:
        return {"ok": False, "error": "写点什么再存吧~"}
    if len(text) > MAX_LEN:
        return {"ok": False, "error": f"太长了，{MAX_LEN} 字以内更合适"}

    owner = owner or "local"
    owners = dict(_load_user())
    mine = list(owners.get(owner) or [])
    if text in mine:
        return {"ok": True, "text": text, "count": len(mine), "already": True}

    mine.append(text)
    owners[owner] = mine
    if not _save_user(owners):
        return {"ok": False, "error": "保存失败（磁盘不可写？）"}
    return {"ok": True, "text": text, "count": len(mine), "already": False}


def my_blessings(owner: str = "local") -> list[str]:
    return list(_load_user().get(owner or "local") or [])


def remove_blessing(text: str, owner: str = "local") -> dict:
    """删掉自己写过的一条（写错了可以撤）。"""
    owner = owner or "local"
    owners = dict(_load_user())
    mine = list(owners.get(owner) or [])
    target = str(text or "").strip()
    if target not in mine:
        return {"ok": False, "error": "没找到这一句"}
    mine.remove(target)
    if mine:
        owners[owner] = mine
    else:
        owners.pop(owner, None)
    if not _save_user(owners):
        return {"ok": False, "error": "保存失败"}
    return {"ok": True, "count": len(mine)}


def stats() -> dict:
    """给自检/健康检查用：文库规模。"""
    base = _load_base()
    users = _load_user()
    return {
        "slips": len(base["slips"]),
        "blessings": len(base["blessings"]),
        "written": sum(len(v) for v in users.values()),
        "blessing_chance": base["blessing_chance"],
        "file": str(FORTUNE_FILE),
    }
