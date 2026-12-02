"""用户资料：昵称、性别、称呼、生日、城市、时区、自我介绍。

存 `user_profile.json`（只在本机）。她会用这些信息称呼你、判断城市和时间；
不填也能用：默认称呼「伙伴」、城市「北京」、时区「Asia/Shanghai」。
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import config
import json_store

PROFILE_FILE = Path(config.BASE_DIR) / "user_profile.json"

DEFAULTS: dict = {
    "nickname": "",
    "gender": "",
    "address": "伙伴",
    "birthday": "",
    "city": "北京",
    "timezone": "Asia/Shanghai",
    "intro": "",
}

GENDERS = {
    "": "不填",
    "secret": "保密",
    "male": "男",
    "female": "女",
    "other": "其他",
}

# 只放常用时区；值用 IANA 名，显示用短标签（侧边栏窄）。
TIMEZONES = [
    ("Asia/Shanghai", "北京 / 上海 (UTC+8)"),
    ("Asia/Tokyo", "东京 (UTC+9)"),
    ("Asia/Seoul", "首尔 (UTC+9)"),
    ("Asia/Singapore", "新加坡 (UTC+8)"),
    ("Europe/London", "伦敦 (UTC+0/+1)"),
    ("Europe/Paris", "巴黎 (UTC+1/+2)"),
    ("America/New_York", "纽约 (UTC-5/-4)"),
    ("America/Los_Angeles", "洛杉矶 (UTC-8/-7)"),
    ("UTC", "UTC"),
]
TIMEZONE_LABELS = dict(TIMEZONES)

_BIRTHDAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TEXT_LIMITS = {"nickname": 20, "address": 12, "city": 20, "intro": 500}


def _text(value, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _valid_timezone(name: str) -> bool:
    try:
        from zoneinfo import ZoneInfo

        ZoneInfo(name)
        return True
    except Exception:
        return False


def _validate(raw: dict, strict: bool = False) -> dict:
    out = dict(DEFAULTS)
    if isinstance(raw, dict):
        for key in DEFAULTS:
            if key in raw:
                out[key] = raw[key]

    out["nickname"] = _text(out.get("nickname"), _TEXT_LIMITS["nickname"])
    out["address"] = _text(out.get("address"), _TEXT_LIMITS["address"]) or "伙伴"
    out["city"] = _text(out.get("city"), _TEXT_LIMITS["city"]) or "北京"
    out["intro"] = str(out.get("intro") or "").strip()[: _TEXT_LIMITS["intro"]]

    gender = str(out.get("gender") or "").strip()
    out["gender"] = gender if gender in GENDERS else ""

    birthday = str(out.get("birthday") or "").strip()
    if birthday:
        bad = not _BIRTHDAY_RE.match(birthday)
        if not bad:
            try:
                date.fromisoformat(birthday)
            except ValueError:
                bad = True
        if bad:
            if strict:
                raise ValueError("生日要写成 YYYY-MM-DD，例如 1998-09-10")
            birthday = ""
    out["birthday"] = birthday

    timezone = str(out.get("timezone") or "Asia/Shanghai").strip()
    if not _valid_timezone(timezone):
        if strict:
            raise ValueError(f"不认识的时区：{timezone}")
        timezone = "Asia/Shanghai"
    out["timezone"] = timezone
    return out


def load() -> dict:
    raw = json_store.load(PROFILE_FILE, {})
    return _validate(raw if isinstance(raw, dict) else {})


def save(patch: dict | None = None) -> dict:
    data = load()
    if isinstance(patch, dict):
        data.update(patch)
    data = _validate(data, strict=True)
    ok = json_store.save(PROFILE_FILE, data)
    if not ok:
        raise OSError("写入 user_profile.json 失败")
    return data


def reset() -> dict:
    return save(dict(DEFAULTS))


def configured(profile: dict | None = None) -> bool:
    """用户是不是真的填过（全是默认值就当没填）。"""
    data = profile or load()
    return any(str(data.get(key) or "") != str(DEFAULTS[key]) for key in DEFAULTS)


def address(profile: dict | None = None) -> str:
    data = profile or load()
    return str(data.get("address") or "伙伴")


def city(profile: dict | None = None) -> str:
    data = profile or load()
    return str(data.get("city") or "北京")


def timezone_name(profile: dict | None = None) -> str:
    data = profile or load()
    return str(data.get("timezone") or "Asia/Shanghai")


def prompt_block(profile: dict | None = None) -> str:
    """拼成一段给她的提示；没填过就返回空串。"""
    data = profile or load()
    if not configured(data):
        return ""

    lines: list[str] = []
    nickname = str(data.get("nickname") or "").strip()
    addr = str(data.get("address") or "伙伴").strip() or "伙伴"
    if nickname:
        lines.append(f"- 他叫「{nickname}」。")
    lines.append(f"- 称呼他「{addr}」；如果和旧记忆里的称呼冲突，以这里为准。")

    gender = str(data.get("gender") or "")
    if gender in ("male", "female"):
        lines.append(f"- 他填的性别：{'男' if gender == 'male' else '女'}（只在相关时用，不要主动提）。")

    birthday = str(data.get("birthday") or "")
    if birthday:
        lines.append(f"- 他的生日：{birthday}。")
    city_name = str(data.get("city") or "")
    if city_name:
        lines.append(f"- 他的默认城市：{city_name}（天气等要用城市时优先用这个）。")
    tz = str(data.get("timezone") or "")
    if tz:
        lines.append(f"- 他的时区：{TIMEZONE_LABELS.get(tz, tz)}（{tz}；只用于时间判断）。")
    intro = str(data.get("intro") or "").strip()
    if intro:
        lines.append(f"- 他这样介绍自己：{intro}")

    return (
        "\n<partner_profile>\n"
        "【关于他（他自己填的）】\n"
        + "\n".join(lines)
        + "\n（这些是他自己填的；和旧记忆冲突时，以他最近亲口说的为准。）\n"
        "</partner_profile>\n"
    )
