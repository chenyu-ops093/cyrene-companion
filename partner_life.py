"""伙伴的「近况」：从你说的话里抽出"你最近做过什么"，让安慰有真凭据。

为什么
    "我是不是很失败" 时，她手里只有**她自己的一天**可以当证据，
    于是把"人家给伙伴留了苹果"说成"你给伙伴留了苹果"。

做法
    · 规则抽取（不调模型）：只认第一人称 + 动作词，剪成一句短话
    · 存最多 60 条，按人（owner）隔离，按时间倒序
    · 注入成 <partner_recent>，安慰时优先引用这里，不许引用她自己的日子
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

import json_store

BASE = Path(__file__).resolve().parent
STATE = BASE / "partner_life.json"
MAX_ITEMS = 60

# 动作词：做过/开始/坚持/完成 这类"能当证据"的
_VERBS = (
    "做完", "写完", "看完", "背完", "跑完", "练完", "修好", "搞定", "完成", "交了",
    "通过", "考上", "拿到", "拿到offer", "入职", "辞职", "换了", "搬到", "学会", "做了",
    "开始", "坚持", "熬夜", "加班", "复习", "面试", "健身", "跑了", "做了", "去了",
    "见了", "报名", "准备", "整理", "收拾", "煮了", "做菜", "修了",
)
_TIME = ("今天", "昨天", "前天", "最近", "这周", "上周", "这两天", "早上", "晚上", "刚才")

_PATTERN = re.compile(
    r"我[^。！？\n]{0,24}?(?:" + "|".join(_VERBS) + r")[^。！？\n]{0,20}"
)


def _state() -> dict:
    return json_store.load(STATE, {}) or {}


def _save(st: dict) -> None:
    json_store.save(STATE, st)


def add(text: str, owner: str = "local") -> bool:
    t = (text or "").strip()
    if len(t) < 4 or len(t) > 60:
        return False
    st = _state()
    bucket = st.setdefault(owner, [])
    if any(t in (x.get("text") or "") or (x.get("text") or "") in t for x in bucket[-20:]):
        return False
    bucket.append({"text": t, "date": date.today().isoformat()})
    st[owner] = bucket[-MAX_ITEMS:]
    _save(st)
    return True


def recent(owner: str = "local", n: int = 5) -> list[dict]:
    bucket = (_state().get(owner) or [])[-n:]
    return list(reversed(bucket))


def extract_and_add(user_text: str, owner: str = "local") -> int:
    """从用户这句话里抽"我做过的事"。返回条数。"""
    t = str(user_text or "")
    if not t or "我" not in t:
        return 0
    added = 0
    for m in _PATTERN.finditer(t):
        seg = m.group(0).strip("，,、 ")
        if len(seg) < 4:
            continue
        # 太长就剪到最后一个完整意思
        if len(seg) > 40:
            seg = seg[:40]
        if add(seg, owner):
            added += 1
    return added


def _rel(d: str) -> str:
    """把日期翻成"今天 / 昨天 / 3 天前"。"""
    try:
        dd = datetime.strptime(str(d)[:10], "%Y-%m-%d").date()
    except Exception:
        return ""
    delta = (date.today() - dd).days
    if delta <= 0:
        return "今天"
    if delta == 1:
        return "昨天"
    if delta == 2:
        return "前天"
    if delta < 7:
        return f"{delta} 天前"
    if delta < 30:
        return f"{delta // 7} 周前"
    return f"{delta // 30} 个月前"


def render(owner: str = "local", max_days: int = 14) -> str:
    rows = []
    for r in recent(owner, 20):
        try:
            dd = datetime.strptime(str(r.get("date"))[:10], "%Y-%m-%d").date()
        except Exception:
            continue
        age = (date.today() - dd).days
        if age > max_days:
            continue
        rows.append({**r, "rel": _rel(r.get("date"))})
        if len(rows) >= 6:
            break
    if not rows:
        return ""
    lines = [f"- {r['rel']}：{r['text']}" for r in rows]
    head = "（从他自己说过的话里记下的，真实；冒号前是「多久之前」）"
    rule = (
        "（引用时必须带上时间感：昨天的说「昨天」，几天前的说「前几天/前阵子」；"
        "不许把旧事说成「刚刚/今天」；越久的事说得越轻，别拿出来当反例；"
        "也不许拿你自己的日子当他的证据。）"
    )
    return (
        "\n<partner_recent>\n【伙伴最近做过的事】" + head + "\n"
        + "\n".join(lines)
        + "\n" + rule + "\n</partner_recent>\n"
    )


def clear(owner: str = "local") -> None:
    st = _state()
    st.pop(owner, None)
    _save(st)
