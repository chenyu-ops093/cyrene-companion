"""承诺去重：同一件事，不管换几种说法，都只算一件。

伙伴的要求
    「答应过要好好学《昔涟》要做的事一定要想怎么去重！
      不然一样的事，昔涟可能说很多遍。」

现状问题
    intents.add 只做"字面包含"去重：
      「人家答应过要好好学《昔涟》，练成最想送给你的样子」
      「人家也会继续认真学《昔涟》，把想送给你的心意一点点练好」
    这两句字面不同 → 被当成两件事 → 各自提醒 → 她觉得"我在讲不同的事"，你听到的是复读。

做法
    1. 归一化成「动作:对象」的意图键（学《昔涟》→ study:昔涟）
    2. 同一个键只能有一条 open；7 天内同键被收过 → 不再立
    3. 提醒有冷却：同一条 3 天内只提醒一次；累计 3 次 → 收掉
    4. 已说过的话术也记下来，下次换说法（避免逐字复读）
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent
KEYS = BASE / "promise_keys.json"

VERBS = {
    "学": "study",
    "练": "practice",
    "弹": "play",
    "唱": "sing",
    "讲": "tell",
    "说": "tell",
    "背": "recite",
    "写": "write",
    "画": "draw",
    "做": "make",
    "整理": "organize",
    "读": "read",
}

OBJECTS = {
    "昔涟": "xilian",
    "小时候": "childhood",
    "童年": "childhood",
    "过去": "past",
    "来历": "origin",
    "故事": "story",
}

COOLDOWN_DAYS = 3      # 同一条承诺两次提醒之间至少隔 3 天
CLOSE_AFTER = 3        # 提醒满 3 次就收掉


def intent_key(text: str) -> str:
    """把一句承诺压成 "动作:对象"，用于去重。"""
    t = str(text or "")
    if not t:
        return ""
    verb = ""
    for k, v in VERBS.items():
        if k in t:
            verb = v
            break
    obj = ""
    for k, v in OBJECTS.items():
        if k in t:
            obj = v
            break
    if not obj:
        # 抓《…》里的书名/歌名
        m = re.search(r"《([^》]{1,10})》", t)
        if m:
            obj = m.group(1)
    if not obj:
        # 抓"讲讲 X"/"学 X" 后面的 2~6 个字
        m = re.search(r"(?:讲|学|练|弹|唱|写|整理|做|读)(?:讲|好|会)?([\u4e00-\u9fff]{2,6})", t)
        if m:
            obj = m.group(1)
    if not (verb and obj):
        return ""
    return f"{verb}:{obj}"


def _load() -> dict:
    try:
        return json.loads(KEYS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(d: dict) -> None:
    try:
        KEYS.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def already_exists(text: str, owner: str = "local") -> bool:
    """同键是否已经有 open 的，或最近 7 天收掉过。"""
    key = intent_key(text)
    if not key:
        return False
    try:
        import intents as _it

        rows = _it.all_open(owner)
    except Exception:
        rows = []
    for r in rows:
        if intent_key(str(r.get("text") or "")) == key:
            return True
    try:
        import sqlite3 as _sq

        import config as _cfg

        con = _sq.connect(str(_cfg.SESSION_DB))
        cur = con.cursor()
        cur.execute(
            "SELECT text, done_at FROM intents WHERE owner=? AND status!='open'", (owner,)
        )
        for txt, done in cur.fetchall():
            if intent_key(str(txt or "")) != key:
                continue
            d = str(done or "")[:10]
            if not d:
                return True
            try:
                if datetime.now() - datetime.strptime(d, "%Y-%m-%d") <= timedelta(days=7):
                    return True
            except Exception:
                return True
        con.close()
    except Exception:
        return False
    return False


def can_remind(item: dict) -> bool:
    """同一条承诺两次提醒之间要隔 COOLDOWN_DAYS 天。"""
    key = intent_key(str(item.get("text") or ""))
    if not key:
        return True
    rec = (_load().get("reminded") or {}).get(key) or {}
    last = str(rec.get("last") or "")
    if not last:
        return True
    try:
        return datetime.now() - datetime.fromisoformat(last) >= timedelta(days=COOLDOWN_DAYS)
    except Exception:
        return True


def note_remind(item: dict) -> int:
    """记一次提醒，返回累计次数。"""
    key = intent_key(str(item.get("text") or ""))
    if not key:
        return 0
    d = _load()
    rem = d.setdefault("reminded", {})
    rec = rem.get(key) or {"n": 0}
    rec["n"] = int(rec.get("n") or 0) + 1
    rec["last"] = datetime.now().isoformat(timespec="seconds")
    rec["text"] = str(item.get("text") or "")[:60]
    rem[key] = rec
    _save(d)
    return rec["n"]


def should_close(item: dict) -> bool:
    key = intent_key(str(item.get("text") or ""))
    if not key:
        return False
    rec = (_load().get("reminded") or {}).get(key) or {}
    return int(rec.get("n") or 0) >= CLOSE_AFTER


if __name__ == "__main__":
    for s in (
        "人家答应过要好好学《昔涟》，练成最想送给你的样子",
        "人家也会继续认真学《昔涟》，把想送给你的心意一点点练好",
        "等会儿人家给你讲讲小时候的事呀",
        "下次给我讲讲你小时候的事吧",
        "在你的扉页留一盏小灯",
    ):
        print(f"   {intent_key(s):<20} {s[:26]}")
