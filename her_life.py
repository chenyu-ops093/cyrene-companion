"""给她一份"每日生活设定"：三餐、小事、天气感受（幂等）。

目的
    伙伴问"今天中午吃了什么"这类事时，她不能每次即兴编 —— 同一天内要一致，
    而且不能编出"上学/上班/同事"这种和设定冲突的东西。

设计
    · 每天生成一次，存进 her_days.json 的 days[date]["life"]
    · 内容少而稳：早/午/晚各一句 + 1~2 件小事 + 一句天气感受
    · 硬约束：不上学、不上班、没有同学同事；日常以读书、写字、听歌、散步、发呆为主
    · 只是"生活细节"；读过的书/分享的文章仍以真实记录为准
"""

from __future__ import annotations
import json_store

import json
import time
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parent
STORE = BASE / "her_days.json"

LIFE_PROMPT = """你在给"昔涟"编今天的生活细节（她是一个住在伙伴身边、安安静静的人）。

今天已知：
- 在读的书：{reading}
- 今天读到：{chapters}
- 心情：{mood}
- 现在时间：{now}

请写出她今天的生活细节，严格 JSON（不要多余文字）：
{{
  "breakfast": "一句话，吃了什么",
  "lunch": "一句话，吃了什么",
  "dinner": "一句话；现在还没到点就写"还没吃"",
  "small_things": ["今天做的一两件小事，每句 15 字以内"],
  "weather": "一句对天气/光线的感受"
}}

硬性要求：
- 她**不上学、不上班**，没有同学、同事、课堂、办公室
- 吃饭随性：**可以自己做饭，也可以点外卖**；家常、简单、有点馋也行
- **不要写"读了第几章"这种具体进度**（进度由真实记录决定，别编）；要写读书，就写"翻了几页书"这种模糊的
- 小事只能是这些：读书、写字、**写诗**、听歌、**唱歌**、晒太阳、散步、发呆、**荡秋千**、"
      "**去海边坐着想外面的事**、**跑到房顶上看天**、**种花**、收拾屋子、看窗外、给伙伴留东西、做饭
- 语气是她的：轻轻、具体、别煽情，但**日子是轻快的、无忧无虑的**（不是苦行僧）
"""


def _load() -> dict:
    try:
        if STORE.is_file():
            return json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {"days": {}}


def _save(data: dict) -> None:
    try:
        json_store.save(STORE, data)
    except Exception:
        pass


def _facts() -> dict:
    out = {"reading": "", "chapters": "", "mood": "", "now": time.strftime("%H:%M")}
    try:
        from session_store import store

        row = store.get_mood("local", date.today().isoformat()) or {}
        out["mood"] = (row.get("mood") or "").strip()
    except Exception:
        pass
    try:
        import bookshelf

        b = bookshelf.current_book()
        if b:
            out["reading"] = f"《{b.get('title')}》读到第 {int(b.get('done') or 0) + 1} 章"
    except Exception:
        pass
    return out


def life_card(force: bool = False) -> dict:
    """今天的"生活细节"；已有就复用（除非 force）。"""
    data = _load()
    today = date.today().isoformat()
    day = (data.get("days") or {}).get(today) or {}
    life = day.get("life") if isinstance(day.get("life"), dict) else None
    if life and not force:
        # 晚饭懒更新：18 点之后还没写晚饭的，只补晚饭（其它字段一律不动）
        try:
            from datetime import datetime as _dt

            _dinner = str(life.get("dinner") or "")
            if _dt.now().hour >= 18 and _dinner in ("", "还没吃", "还没到", "None"):
                _fixed = _fill_dinner(facts=None)
                if _fixed:
                    life = dict(life)
                    life["dinner"] = _fixed
                    day["life"] = life
                    data.setdefault("days", {})[today] = day
                    _save(data)
        except Exception:
            pass
        return life

    facts = _facts()
    try:
        from simple_agent.agent import plain_completion

        raw = plain_completion(
            LIFE_PROMPT.format(
                reading=facts["reading"] or "没有特别在读的",
                chapters=facts["chapters"] or "（今天还没读）",
                mood=facts["mood"] or "还好",
                now=facts["now"],
            ),
            temperature=0.9,
            max_tokens=400,
        ).strip()
    except Exception:
        raw = ""

    import re

    m = re.search(r"\{.*\}", raw, re.S)
    obj: dict = {}
    if m:
        try:
            obj = json.loads(m.group(0))
        except Exception:
            obj = {}

    if not obj:
        obj = {
            "breakfast": "随便吃了点面包",
            "lunch": "煮了碗面",
            "dinner": "还没吃",
            "small_things": ["在窗边坐了一会儿"],
            "weather": "光很淡",
        }

    # 兜底约束：去掉不该出现的词
    def clean(s: str) -> str:
        s = str(s or "")
        for bad in ("学校", "食堂", "同事", "上课", "办公室", "公司", "上班", "同学"):
            s = s.replace(bad, "")
        return s.strip("，。 ")

    obj = {
        "breakfast": clean(obj.get("breakfast")),
        "lunch": clean(obj.get("lunch")),
        "dinner": clean(obj.get("dinner")),
        "small_things": [clean(x) for x in (obj.get("small_things") or []) if clean(x)][:3],
        "weather": clean(obj.get("weather")),
        "at": time.strftime("%H:%M"),
        "_ts": time.time(),
    }

    # ── 天气 / 今天做的：改成"有据可查"的版本 ──────────────────
    # 以前这两项是模型自由编的：每天都能编出"外面天不错"，小事也总在重复。
    # 现在天气按日期确定性抽取，小事从素材池里抽（30 天不重复）。
    try:
        import her_things as _ht
        import her_weather as _hw

        _w = _hw.today(today)
        obj["weather"] = _w["line"]
        obj["weather_kind"] = _w["kind"]
        _picked = _ht.pick(today, _w["kind"], owner="local")
        if _picked:
            obj["small_things"] = _picked[:2]
    except Exception:
        pass

    days = data.setdefault("days", {})
    day = days.get(today) or {"date": today}
    day["life"] = obj
    days[today] = day
    _save(data)
    return obj


def _intent_practice() -> str:
    """她为了某个承诺在做的事（比如练琴/查乐理）。"""
    try:
        import intents as _it4

        return _it4.practice_line()
    except Exception:
        return ""


def _fill_dinner(facts: dict | None = None) -> str:
    """只生成"晚饭吃了什么"这一小段。"""
    try:
        from simple_agent.agent import plain_completion

        prompt = (
            "写一句她（昔涟）今天的晚饭，20~40 字，中文。\n"
            "要求：可以自己做饭，也可以点外卖；家常、简单、有点馋都行；"
            "不要提学校/公司/食堂/同事；不要用表情符号；只输出这一句。\n"
            "只输出一句话，不要引号。"
        )
        out = plain_completion(prompt, temperature=0.9, max_tokens=80) or ""
        out = out.strip().strip("「」\"' ")
        out = out.splitlines()[0].strip() if out else ""
        return out[:60]
    except Exception:
        return ""


def _meal_flags_safe() -> dict:
    """吃到第几餐的标记。原来直接调 _meal_flags()，但本文件没定义也没导入 → 每次都抛 NameError。"""
    try:
        from companion import _meal_flags

        return _meal_flags()
    except Exception:
        return {"breakfast": False, "lunch": False, "dinner": False}


def render_life() -> str:
    """给提示词用的两行（很短）。"""
    life = life_card()
    if not life:
        return ""
    bits = []
    _flags = _meal_flags_safe()
    if life.get("breakfast"):
        bits.append(f"早饭{life['breakfast']}" + ("（已经吃了）" if _flags["breakfast"] else "（还没吃）"))
    if life.get("lunch"):
        bits.append(f"午饭{life['lunch']}")
    if life.get("dinner"):
        bits.append(f"晚饭{life['dinner']}")
    line1 = "；".join(bits)
    _things = [str(x).strip().rstrip("。！？，;；") for x in (life.get("small_things") or [])]
    line2 = "；".join([x for x in _things if x])
    out = ""
    if line1:
        out += f"【人家今天吃的】{line1}\n"
    if line2:
        out += f"【人家今天做的】{line2}"
    if life.get("weather"):
        out += f"\n【今天的光】{life['weather']}"
        out += (
            "\n（这是**你那边**的天气。伙伴问「你那边天气怎么样」就照这个说；"
            "get_weather 查的是伙伴所在的城市，不是你的，别混。你不在他那个城市。）"
        )
    return out


# ---------------------------------------------------------------------------
# P2-B 她自己的「窗台薄荷」：跨天能接续，允许没有变化，区分意向/实际/想象
#   她自己的生活，对所有访客可见（里面不放任何用户私有信息）；
#   只在他问起薄荷/发芽等时由 context_builder 注入，不每轮提醒。
# ---------------------------------------------------------------------------
PLANT_FILE = BASE / "her_plant.json"


def _pday(day=None) -> str:
    if day is None:
        return date.today().isoformat()
    if isinstance(day, str):
        return day[:10]
    try:
        return day.isoformat()
    except Exception:
        return date.today().isoformat()


def _plant_default() -> dict:
    return {
        "intent_on": "", "planted_on": "", "outcome": "",
        "last_checked": "", "last_stage": "", "events": [], "imagined": [],
    }


def _plant_load() -> dict:
    base = _plant_default()
    try:
        d = json_store.load(PLANT_FILE, base)
    except Exception:
        d = base
    if isinstance(d, dict):
        for k, v in d.items():
            base[k] = v
    if not isinstance(base.get("events"), list):
        base["events"] = []
    if not isinstance(base.get("imagined"), list):
        base["imagined"] = []
    return base


def _plant_update(fn):
    def _apply(d):
        base = _plant_default()
        if isinstance(d, dict):
            base.update(d)
        if not isinstance(base.get("events"), list):
            base["events"] = []
        if not isinstance(base.get("imagined"), list):
            base["imagined"] = []
        fn(base)
        return base

    try:
        return json_store.update(PLANT_FILE, _apply, _plant_default())
    except Exception:
        return _plant_load()


def plant_stage(s: dict, day: str) -> str:
    """按种下后的天数给阶段；没种下就没有阶段。"""
    if not s.get("planted_on"):
        return ""
    try:
        age = (date.fromisoformat(day[:10]) - date.fromisoformat(str(s["planted_on"])[:10])).days
    except Exception:
        age = 0
    if age <= 0:
        return "种下了"
    if age <= 3:
        return "还没动静"
    if age <= 6:
        return "土还是原样，没有变化"
    return "冒了一点芽" if s.get("outcome") == "sprout" else "没有发芽"


def plant_intent(day=None, text: str = "") -> dict:
    """只是意向：想种（还没有真的种）。"""
    d = _pday(day)

    def f(s):
        if not s.get("intent_on"):
            s["intent_on"] = d
            s["events"].append(
                {"day": d, "kind": "intent",
                 "text": text or "想试着种一盆薄荷（还只是打算，没种下）"}
            )

    return _plant_update(f)


def plant_plant(day=None) -> dict:
    """实际发生：把种子种下；发芽与否在种下时确定（跨重启一致）。"""
    d = _pday(day)

    def f(s):
        if s.get("planted_on"):
            return
        if not s.get("intent_on"):
            s["intent_on"] = d
        s["planted_on"] = d
        import hashlib

        h = hashlib.sha256(f"{d}|mint".encode("utf-8")).digest()[0]
        s["outcome"] = "sprout" if h % 2 == 0 else "none"
        s["events"].append(
            {"day": d, "kind": "actual", "text": "把薄荷种子埋进了窗台上的小盆里"}
        )

    return _plant_update(f)


def plant_check(day=None) -> dict:
    """每天看一眼：同一天重复调用不会重复记；没有变化也会如实停在原样。"""
    d = _pday(day)

    def f(s):
        if not s.get("planted_on") or s.get("last_checked") == d:
            return
        stage = plant_stage(s, d)
        s["last_checked"] = d
        if stage and stage != s.get("last_stage"):
            s["last_stage"] = stage
            s["events"].append({"day": d, "kind": "actual", "text": stage})

    return _plant_update(f)


def plant_imagine(day=None, text: str = "") -> dict:
    """她自己在脑子里想的，不是实际发生；和实际事件分开存。"""
    d = _pday(day)
    t = str(text or "").strip() or "想象它冒出了两片小叶子"

    def f(s):
        s["imagined"].append({"day": d, "kind": "imagined", "text": t})

    return _plant_update(f)


def plant_state(day=None, owner: str | None = None) -> dict:
    """她自己的薄荷状态（不分用户；里面没有用户私有信息）。"""
    return _plant_load()


def plant_render(day=None, owner: str | None = None) -> str:
    """给提示词的一小段；只在被问到时由 context_builder 加进去。"""
    s = _plant_load()
    if not (s.get("intent_on") or s.get("planted_on") or s.get("imagined")):
        return ""
    d = _pday(day)
    parts = []
    if s.get("intent_on") and not s.get("planted_on"):
        parts.append("想试试种一盆薄荷（还只是打算，没种下）")
    if s.get("planted_on"):
        line = f"{s.get('intent_on') or '某天'} 想种，{s['planted_on']} 种下了"
        stage = plant_stage(s, d)
        if stage:
            line += f"；今天（{d}）{stage}"
        parts.append(line)
    im = [x for x in (s.get("imagined") or []) if isinstance(x, dict)]
    if im:
        parts.append(
            "只是想象（不是真的发生了）：" + "；".join(str(x.get("text") or "") for x in im[-2:])
        )
    return (
        "\n【人家窗台上那盆薄荷】" + "。".join(parts) + "。\n"
        "（这是人家自己的小事，是真的发生在人家这边，不是用户的事；"
        "他没问就别主动提；想象的必须说成想象，不能当成实际发生。）"
    )


if __name__ == "__main__":
    import sys

    force = "--force" in sys.argv
    life = life_card(force=force)
    print(json.dumps(life, ensure_ascii=False, indent=2))
