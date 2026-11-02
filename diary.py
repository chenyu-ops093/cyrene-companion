"""她的日记：一周一篇「周记」，加上「值得留下的那一天」的特写。

不是流水账 —— 只写有意义的事和情绪。素材全部来自她本来就知道的东西：
- 最近几天的心情花（journal）
- 纪念日（journal.items / due）
- 聊天记录（当前会话最近的消息）
- 她记下的、关于伙伴的事实（facts）
- 最近写过的日记（避免重复写同一件事）

生成方式：**懒生成**（打开应用时检查"该不该写"），不需要定时任务。
成本：每篇 1 次模型调用。

日记是**她的视角**：第一人称，称他为「伙伴」。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import config
import session_store

store = session_store.store
_logger = config.get_logger()

WEEKLY_WEEKDAY = 6          # 周日（0=周一）
MAX_BODY_CHARS = 1200
RECENT_CHAT_LIMIT = 24


def today() -> str:
    return date.today().isoformat()


# ---------------------------------------------------------------- 判断
def _last_diary_day(owner: str, kind: str) -> str | None:
    try:
        rows = store.list_diary(owner, limit=60)
    except Exception:
        return None
    for row in rows:
        if str(row.get("kind")) == kind:
            return str(row.get("day"))
    return None


def _day_has_material(owner: str, day: str) -> dict:
    """看看 day 这一天有没有值得写的东西。"""
    materials = {"moods": [], "messages": 0, "milestones": []}
    try:
        import journal

        garden = journal.garden(owner, days=8)
        materials["moods"] = [d for d in garden.get("days") or [] if d.get("day") == day]
        materials["milestones"] = [m for m in journal.items(owner) if str(m.get("day")) == day]
    except Exception:
        pass
    try:
        for session in store.list_sessions(owner=owner, limit=6) or []:
            rows = store.get_messages(str(session["id"]), limit=200)
            materials["messages"] += sum(1 for m in rows if str(m.get("created_at", "")).startswith(day))
    except Exception:
        pass
    return materials


def should_write(owner: str, now: datetime | None = None) -> list[dict]:
    """返回该写哪些日记：[{"kind": "weekly"|"daily", "day": ..., "why": ...}]。

    - 周记：今天是指定星期几，且本周还没写过
    - 特写：昨天或今天有纪念日 / 种了花 / 聊过天，且那天还没写过
    """
    now = now or datetime.now()
    due: list[dict] = []

    # 周记
    if now.weekday() == WEEKLY_WEEKDAY:
        last_weekly = _last_diary_day(owner, "weekly")
        need = True
        if last_weekly:
            try:
                need = (now.date() - date.fromisoformat(last_weekly)).days >= 7
            except Exception:
                need = True
        if need:
            due.append({"kind": "weekly", "day": now.date().isoformat(), "why": "每周回顾"})

    # 「今天」特写：看今天和昨天
    for offset in (0, 1):
        day = (now - timedelta(days=offset)).date().isoformat()
        if store.get_diary(owner, day, "daily"):
            continue
        materials = _day_has_material(owner, day)
        if materials["milestones"] or materials["moods"] or materials["messages"] >= 4:
            due.append({"kind": "daily", "day": day, "why": "; ".join(
                filter(None, [
                    f"纪念日{len(materials['milestones'])}个" if materials["milestones"] else "",
                    f"种花{len(materials['moods'])}朵" if materials["moods"] else "",
                    f"聊了{materials['messages']}句" if materials["messages"] else "",
                ])
            )})
            break  # 一次只补一篇日常特写，别一次刷好几篇

    return due


# ---------------------------------------------------------------- 素材
def _materials_for(owner: str, kind: str, day: str) -> dict:
    """给写作准备素材：心情、纪念日、最近的对话、事实。"""
    data: dict = {"kind": kind, "day": day, "moods": [], "milestones": [], "chat": [], "facts": []}

    try:
        import journal

        garden = journal.garden(owner, days=8 if kind == "daily" else 9)
        days = garden.get("days") or []
        if kind == "daily":
            data["moods"] = [d for d in days if str(d.get("day")) == day]
        else:
            data["moods"] = [d for d in days if str(d.get("day")) > (date.fromisoformat(day) - timedelta(days=7)).isoformat()]
        data["milestones"] = [m for m in journal.items(owner) if str(m.get("day")) == day]
    except Exception:
        pass

    # 最近的对话（按时间顺序）
    try:
        newest = (store.list_sessions(owner=owner, limit=1) or [{}])[0]
        session_id = newest.get("id")
        if session_id:
            rows = store.get_messages(str(session_id), limit=60)
            tail = rows[-RECENT_CHAT_LIMIT:]
            data["chat"] = [
                {"role": m.get("role"), "content": str(m.get("content") or "")[:300]}
                for m in tail
                if str(m.get("content") or "").strip()
            ]
    except Exception:
        pass

    try:
        data["facts"] = store.list_facts(owner, limit=20)
    except Exception:
        pass
    return data


def build_prompt(materials: dict) -> str:
    """拼写作提示词（她的视角、她的语气、不要流水账）。"""
    kind = materials.get("kind")
    day = materials.get("day")

    mood_text = ""
    if materials.get("moods"):
        names = [f"{m.get('emoji','')}{m.get('name','')}" + (f"（{m['note']}）" if m.get("note") else "") for m in materials["moods"]]
        mood_text = "那天/那几天种下的心情花：" + "、".join(names)

    milestone_text = ""
    if materials.get("milestones"):
        milestone_text = "纪念日：" + "；".join(f"{m.get('title')}（{m.get('days')} 天）" for m in materials["milestones"])

    fact_text = ""
    if materials.get("facts"):
        fact_text = "你记下的关于伙伴的事实：" + "；".join(f"{f['key']}={f['value']}" for f in materials["facts"])

    chat_text = ""
    if materials.get("chat"):
        lines = []
        for item in materials["chat"]:
            who = "伙伴" if item.get("role") == "user" else "人家"
            lines.append(f"{who}：{item.get('content')}")
        chat_text = "最近的对话：\n" + "\n".join(lines)

    if kind == "weekly":
        form = (
            "写一篇**周记**：回顾这一周（可以提一两件具体的事）＋ 你对他这一周状态的感受 ＋ "
            "一句你想对他说但没说的话。300~400 字，分段，不要写成总结报告。"
        )
    else:
        form = (
            "写一篇**这一天的日记**：只写这一天里觉得值得留下的东西（一件事、一句话、一个情绪），"
            "150~250 字，可以留白，不要面面俱到。"
        )

    # 日记也必须守语气卡（否则会长出"心跳漏了一拍"这种堆叠比喻）
    try:
        from simple_agent.agent import style_card as _style_card

        card = _style_card()
    except Exception:
        card = ""
    style_section = f"\n【你的语气卡（写日记时也要守）】\n{card}\n" if card else ""

    return f"""你正在写你自己的日记（不是回复伙伴，他也不会马上看到）。

【要求】
- **用第一人称**（可以用「我」，也可以用「人家」）；称他为「伙伴」。
- 只写**有意义的事或情绪**，不要流水账，不要罗列今天做了什么。
- **不要带表情暗号**（[happy]、[smitten] 这类一律不写），也不要用任何表情符号。
- 不要编造素材里没有的事；素材没提到的东西不要瞎写。
- 标题一行（不超过 15 字），然后空一行写正文。
- {form}
{style_section}
【日期】{day}
{mood_text}
{milestone_text}
{fact_text}

{chat_text}
"""


# ---------------------------------------------------------------- 生成
def write(owner: str, kind: str = "daily", day: str | None = None) -> dict:
    """让她写一篇日记，存进库里。失败也只返回 ok=False。"""
    owner = owner or "local"
    day = day or today()
    try:
        from simple_agent.agent import plain_completion

        materials = _materials_for(owner, kind, day)
        prompt = build_prompt(materials)
        # 走"纯写作"通道：聊天那套润色会把长文压成两三句
        text = plain_completion(prompt, temperature=0.85, max_tokens=1400).strip()
        if not text:
            # 兜底：退回到 react（至少能写出点东西）
            from simple_agent.agent import react

            result = react(prompt, owner=owner, session_id=None)
            text = "".join(result.get("answer_stream") or []).strip()
        if not text:
            return {"ok": False, "error": "没有写出内容"}

        text = text[:MAX_BODY_CHARS]
        lines = [line for line in text.splitlines()]
        title = ""
        body_lines: list[str] = []
        for index, line in enumerate(lines):
            stripped = line.strip()
            if not title and stripped and len(stripped) <= 40:
                title = stripped.strip("#*—- ").strip()
                body_lines = lines[index + 1:]
                break
        body = "\n".join(body_lines).strip() or text
        if len(body) < 30:   # 模型没分行时，整体当正文
            title, body = (title or f"{day[5:]} 的一天"), text

        store.save_diary(owner, day, kind, title, body)
        return {"ok": True, "day": day, "kind": kind, "title": title, "body": body}
    except Exception as exc:
        _logger.warning("写日记失败（忽略）：%s", exc)
        return {"ok": False, "error": str(exc)[:200]}


def write_due(owner: str, now: datetime | None = None) -> list[dict]:
    """把该写的都写掉（最多 2 篇，避免一次刷太多）。"""
    written: list[dict] = []
    for item in should_write(owner, now=now)[:2]:
        result = write(owner, item["kind"], item["day"])
        if result.get("ok"):
            written.append(result)
    return written


# ---------------------------------------------------------------- 读取
def entries(owner: str, limit: int = 30) -> list[dict]:
    try:
        return store.list_diary(owner, limit=limit)
    except Exception:
        return []


def remove(owner: str, diary_id: int) -> dict:
    ok = store.delete_diary(int(diary_id), owner)
    return {"ok": bool(ok)}


def recent_summary(owner: str, n: int = 3) -> str:
    """最近几篇日记的一句话摘要（注入提示词用，只给摘要不给全文）。"""
    rows = entries(owner, limit=max(1, n))
    if not rows:
        return ""
    lines = []
    for row in rows:
        body = " ".join(str(row.get("body") or "").split())
        excerpt = body[:60] + ("…" if len(body) > 60 else "")
        lines.append(f"{row.get('day')}（{'周记' if row.get('kind') == 'weekly' else '日记'}）{row.get('title')}：{excerpt}")
    return "\n".join(lines)
