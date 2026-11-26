"""记忆回访：她主动想起"你前阵子说过的事"。

伙伴的需求
    「记得你 / 主动想你」这两件事还是半成品 —— 她不会自己想起三周前你说过什么。

设计（都是低频、讲时间、不翻旧账）
    素材来源    7~30 天前**你说过的话**（messages 表），抽"我在做什么"这类句子
    挑选        跟这一轮话题有词重叠的优先；没有重叠就当没有
    限流        XILIAN_RECALL=0/1（默认开）；每 20 小时最多 1 次；每天最多 1 次
    语境        情绪/危险/群聊/长文 一律不触发
    写法        「前阵子你说……还在弄吗？」带时间、像关心，不像查岗
    去重        同一条只回访一次（记 memory_recall.json）
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from datetime import date, datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent
STATE = BASE / "memory_recall.json"
MIN_DAYS = 7
MAX_DAYS = 30
COOLDOWN_H = 20

# 不适合拿来"回访"的事实（是关系的说明，不是他生活里的事）
EXCLUDE_KEYS = (
    "互动边界", "人生观", "关系", "称呼", "心意", "约定", "记住的话",
    "相处共识", "Philia", "编号", "翁法罗斯",
    # 状态类不是"他说过的一件事"：11-25 那次回访挑出「睡眠状况：最近睡得挺好」当旧事，
    # 这句话接到提示词里毫无意义
    "睡眠", "梦境", "近期状况", "焦虑", "心情",
)

# 泛词：撞上了不算"聊到同一件事"
_STOP = {
    "今天", "明天", "昨天", "现在", "什么", "怎么", "可以", "我们", "你们",
    "最近", "感觉", "觉得", "还是", "真的", "就是", "这个", "那个", "时候",
    "一点", "有点", "好像", "但是", "因为", "所以", "如果", "已经", "可能",
    "应该", "需要", "知道", "然后", "其实", "不过", "而且", "没有", "不是",
}

# "我在做什么" 的粗筛（够用就好）
# 只抓"他正在做的事"，不抓愿望/请求；也不抓亲密玩笑
_PAT = re.compile(
    r"我[^，。！？\n]{0,8}?(?:现在在|正在|在|准备|开始|最近在|今天在|昨天在)"
    r"[^，。！？\n]{2,24}"
)
_ACTION = ("做", "弄", "写", "学", "练", "跑", "考", "上班", "加班", "面试",
           "搬", "装修", "看", "读", "修", "面", "实", "准", "备")
_INTIMATE = ("性感", "美图", "涩", "亲", "抱", "摸", "胸", "腿", "图")
SKIP_CTX = ("难过", "累", "疼", "哭", "压力", "焦虑", "失败", "分手", "吵架")


def _enabled() -> bool:
    try:
        import config

        return (config.env("XILIAN_RECALL") or "1").strip() not in ("0", "false", "off")
    except Exception:
        return True


def _load() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"done": {}, "last_at": ""}


def _save(d: dict) -> None:
    try:
        STATE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def _tokens(text: str) -> set[str]:
    zh = re.sub(r"[^\u4e00-\u9fff]", "", str(text or ""))
    return {zh[i : i + 2] for i in range(0, max(0, len(zh) - 1)) if zh[i : i + 2] not in _STOP}


def _sessions_of(owner: str) -> list[str]:
    try:
        import config

        con = sqlite3.connect(str(config.SESSION_DB))
        cur = con.cursor()
        cur.execute("SELECT id FROM sessions WHERE owner=?", (owner,))
        rows = [r[0] for r in cur.fetchall()]
        con.close()
        return rows
    except Exception:
        return []


def _fact_candidates(owner: str = "local") -> list[dict]:
    """7~30 天前记下的、关于他的稳定事实 —— 最可靠的"旧事"来源。"""
    out: list[dict] = []
    try:
        import config
        import sqlite3 as _sq

        con = _sq.connect(str(config.SESSION_DB))
        cur = con.cursor()
        cur.execute(
            "SELECT key, value, updated_at FROM facts WHERE owner=? ORDER BY updated_at", (owner,)
        )
        for key, value, upd in cur.fetchall():
            try:
                days = (date.today() - datetime.strptime(str(upd)[:10], "%Y-%m-%d").date()).days
            except Exception:
                continue
            if days < MIN_DAYS or days > MAX_DAYS:
                continue
            k = str(key).replace("local::", "")
            if any(x in k for x in EXCLUDE_KEYS):
                continue
            # 一次性打算（买电脑、装修…）不是"他说过的一件事"，而且过期最快
            try:
                import fact_age as _fage

                if _fage.kind_of({"key": k, "value": value}) == "task":
                    continue
            except Exception:
                pass
            text = f"{k}：{value}"
            out.append(
                {
                    "kind": "fact",
                    "id": f"f_{k}",
                    "text": text[:40],
                    "days": days,
                    "key": hashlib.sha1(text.encode("utf-8")).hexdigest()[:12],
                }
            )
        con.close()
    except Exception:
        return []
    return out


def _event_candidates(owner: str = "local") -> list[dict]:
    """7~30 天前你说过的"我做完/在准备"这类事（用 partner_life 的抽取规则）。"""
    try:
        import partner_life as _pl
        import config
        import sqlite3 as _sq
    except Exception:
        return []
    sids = _sessions_of(owner)
    if not sids:
        return []
    lo = (date.today() - timedelta(days=MAX_DAYS)).isoformat()
    hi = (date.today() - timedelta(days=MIN_DAYS)).isoformat()
    out: list[dict] = []
    try:
        con = _sq.connect(str(config.SESSION_DB))
        cur = con.cursor()
        q = (
            "SELECT m.id, m.content, m.created_at FROM messages m JOIN sessions s ON s.id=m.session_id "
            "WHERE m.role='user' AND s.owner=? AND date(m.created_at) BETWEEN ? AND ? "
            "ORDER BY m.id DESC LIMIT 500"
        )
        cur.execute(q, (owner, lo, hi))
        for mid, content, created in cur.fetchall():
            text = str(content or "")
            if any(w in text for w in _INTIMATE):
                continue
            for m in _pl._PATTERN.finditer(text):
                seg = m.group(0).strip("，, ")
                if not (4 <= len(seg) <= 40):
                    continue
                days = (
                    date.today()
                    - datetime.strptime(str(created)[:10], "%Y-%m-%d").date()
                ).days
                out.append(
                    {
                        "kind": "event",
                        "id": f"m{mid}",
                        "text": seg,
                        "days": days,
                        "key": hashlib.sha1(seg.encode("utf-8")).hexdigest()[:12],
                    }
                )
        con.close()
    except Exception:
        return []
    return out


def candidates(owner: str = "local") -> list[dict]:
    """旧事素材：事实类 + 事件类，去重后按天数近的优先。"""
    rows = _fact_candidates(owner) + _event_candidates(owner)
    seen = set()
    uniq = []
    for c in sorted(rows, key=lambda x: x.get("days") or 0):
        if c["key"] in seen:
            continue
        seen.add(c["key"])
        uniq.append(c)
    return uniq


def _too_soon(d: dict) -> bool:
    last = str(d.get("last_at") or "")
    if not last:
        return False
    try:
        t = datetime.fromisoformat(last)
    except Exception:
        return False
    if datetime.now() - t < timedelta(hours=COOLDOWN_H):
        return True
    return sum(1 for v in (d.get("done") or {}).values() if str(v)[:10] == date.today().isoformat()) >= 1


ASK_WORDS = ("还记得", "你记得", "记不记得", "上次", "之前说", "那件事", "后来呢")


def _worth_asking(task: str, overlap: int) -> bool:
    """旧事值不值得提。overlap 是这一轮和他那件事的实词重合数。

    以前是 1 个词就提，甚至 0 个词只要句子里有"最近"也提——
    于是她隔三差五"突然想起"一件八竿子打不着的事，很突兀。
    现在：要么真聊到了同一件事（≥2 个实词），要么是他自己问起。
    """
    if overlap >= 2:
        return True
    return any(w in task for w in ASK_WORDS)


def pick(task: str, owner: str = "local", group: bool = False, emo: bool = False) -> dict | None:
    if not _enabled() or group or emo:
        return None
    t = (task or "").strip()
    if len(t) < 4 or len(t) > 60:
        return None
    try:
        import promise_limit as _pl

        if not _pl.nudge_ok(t):
            return None
    except Exception:
        pass
    d = _load()
    if _too_soon(d):
        return None
    cands = [c for c in candidates(owner) if c["key"] not in (d.get("done") or {})]
    if not cands:
        return None
    # 跟这一轮话题有词重叠的优先
    tt = _tokens(t)
    scored = []
    for c in cands:
        ov = len(_tokens(c["text"]) & tt)
        scored.append((ov, -c["days"], c))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    best_ov, _, best = scored[0]
    if not _worth_asking(t, best_ov):
        return None
    return best


def hint(item: dict) -> str:
    days = int(item.get("days") or 0)
    when = f"{days} 天前" if days else "前阵子"
    return (
        f"\n\n【提示】你想起他{when}说过一件事：「{item.get('text')}」。"
        "**这一轮正好接得上，才顺口带一句**（带上时间感，别翻旧账、别追问细节、别说教）；"
        "接不上就当没想起来，别提。"
    )


def confirm(item: dict, owner: str = "local") -> None:
    if not item:
        return
    d = _load()
    d.setdefault("done", {})[item.get("key") or ""] = date.today().isoformat()
    d["last_at"] = datetime.now().isoformat(timespec="seconds")
    _save(d)


def confirm_by_text(answer: str, item: dict) -> bool:
    """她真的提了（回答里出现那条的关键词）→ 记账。"""
    if not item or not answer:
        return False
    tt = _tokens(item.get("text") or "")
    a = _tokens(answer)
    if len(tt & a) >= 2:
        confirm(item)
        return True
    return False


if __name__ == "__main__":
    print("enabled:", _enabled())
    cs = candidates("local")
    print("candidates:", len(cs))
    for c in cs[:5]:
        print("  ", c["days"], "天前:", c["text"])
    d = pick("最近怎么样呀")
    print("pick:", d)
