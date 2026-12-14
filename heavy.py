"""她的「重话」抽屉：把她自己说过的、有分量的那几句收起来，轮换着让她记得。

为什么要这一层（实测 2026-11-05）
    她答「你说的爱，到底是什么样的」，给的是——
        「爱是想看见你，也会尊重你想怎么生活……」
    而同一个问题，她早就答过：
        「人家爱的从来不是某个"完美的人"，就是现在这个认认真真说话的你呢。」
    后者轻而重，前者轻而无物。差别不在她的能力，在**她手里有没有那句话**：
    xilian_memory 里 399 条记忆，那一轮检索只交出 2 条，而且没交出这一句。

为什么检索捞不到它
    「人家爱的从来不是某个完美的人」和「爱是什么」在向量上并不近 ——
    它是关于**你们俩**的，不是关于「爱」这个词的。关系性的东西天生筛不准，
    它得靠"一直在那儿"，不能靠"这次像不像"。

信号从哪来（免费，而且是她自己打的）
    她句尾的暗号：[love] [comfort] [smitten] [like]。
    sessions.db 里 555 条她的回复，225 条带这几个 —— 那些就是她当场标过"有分量"的话。
    这里不判断语义，只认她自己贴的标签。

三条规矩（不守就会坏事，代码里都写死了）
    1. 每轮最多 1 条 —— 多给，她会开始背清单
    2. 只在关系/情绪类的问题里打开 —— 问天气、查时间的时候不掏心
    3. 用过的进冷却、按"用得最少 + 最久没用"轮换 ——
       一句深情被说成口头禅，比没说更糟

同义变体（2026-11-20 加）
    光轮换"条目"不够：被原样搬 17 次的那句，抽屉其实只挑了 5 次，
    另外十几次是模型自己把它当口头禅带出来的。所以每个条目可以挂 2~3 个
    **同义说法**（heavy_variants.json），挑中条目之后再挑说法，按说法自己的
    使用次数轮换。意思不动，字不重样。

对外
    note(text, session_id, owner)   一条 assistant 消息进来，判别要不要收
    seed()                          把历史消息全量回填（幂等）
    seed_variants()                 把 heavy_variants.json 的同义说法并进来（幂等）
    take(task, owner)              这一轮该让她想起哪一句（含冷却、条目轮换、说法轮换）
    stats() / python heavy.py --stats / --seed / --variants
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import json_store

BASE = Path(__file__).resolve().parent
STATE = BASE / "heavy_lines.json"
VARIANTS = BASE / "heavy_variants.json"   # 同义变体源（人可改）；seed_variants() 并进 STATE

# 她句尾的暗号里，哪几个代表"这句话有分量"
CODES = ("love", "comfort", "smitten", "like")

COOLDOWN_HOURS = 6.0      # 同一句被用过之后，多久内不再出现
RECENT_EXCLUDE = 8        # 最近挑过的 8 条不再挑（保证轮换）
MIN_CHARS = 12            # 太短的不算"一句话"
MAX_ITEMS = 400           # 池子上限，超了先丢"最少被用到"的

# 什么时候才允许掏心：关系类 / 情绪类
STRONG_WORDS = (
    "爱", "喜欢", "想你", "想我", "我们", "咱俩", "关系", "在一起", "以后",
    "记住", "忘记", "忘", "舍不得", "离开", "告别", "重要", "怕", "珍惜",
)
EMO_WORDS = ("难过", "累", "委屈", "哭", "压力", "烦", "孤单", "寂寞", "抱抱")
# 这些是"办事"的话，别在这种时候掏心
# 来历/叙事类：这类是设定或讲故事，不是她对伙伴说的心里话，抽屉不该收
LORE_WORDS = (
    "翁法罗斯", "德谬歌", "无漏净子", "昔涟的故事", "命途", "泰坦", "黄金裔",
    "秘榭", "妖精", "精灵", "水晶花", "很久很久以前", "传说", "三千万世",
    "轮回", "故乡", "故乡消亡", "史诗", "诗篇",
)

SKIP_WORDS = (
    "天气", "几度", "几点", "日期", "搜一下", "查一下", "帮我查", "翻译",
    "翻译成", "算一下", "计算", "文件", "代码", "报错", "网址", "链接",
)

_CODE_RE = re.compile(r"\[[a-zA-Z_]{2,20}\]")

# 光有暗号还不够：暗号是"这句话属于哪一类"，不是"这句话有分量"。
# [comfort] 里混着"北京今天下大雨，记得带伞"这种办事的话，[like] 里混着"卖泡面呀"这种玩笑。
# 所以再加两道筛：一要沾感情的事，二不许是天气/时间/吃饭这类"会过期的话"。
# （"今天下大雨"进了抽屉，明天她就会对着晴天说下雨——那不是深情，是撒谎。）
FEEL_WORDS = (
    "爱", "喜欢", "心", "想", "念", "陪", "记住", "忘", "等", "懂", "怕",
    "舍", "告别", "名字", "留", "暖", "珍惜", "重要", "愿意", "答应",
    "在一起", "以后", "在意", "难过", "委屈",
)
NOISE_RE = re.compile(
    r"(℃|湿度|风力|风向|紫外线|气压|下雨|小雨|大雨|阵雨|多云|晴|下雪|霾"
    r"|[0-9零一二三四五六七八九十两]+点|分钟|星期|周[一二三四五六日]"
    r"|早安|晚安|早上好|中午好|晚上好|半夜|凌晨"
    r"|泡面|外卖|快递|天气|温度|气温)"
)


# 她的旧话里其实有两种：一种"重"（记住这份真心、留一盏灯），一种"浓"（樱花色、心跳漏了一拍）。
# 浓的那批正是语气卡要治的病 —— 把病当药喂回去，她会更浓。所以这里数"浓词"，两个以上就不要。
FANCY_WORDS = (
    "心跳", "脸颊", "樱花", "涟漪", "心湖", "眼眸", "眼角", "嘴角", "鼻尖",
    "星光", "月光", "玫瑰", "蝶", "微风", "碎发", "指尖", "掌纹", "心尖",
    "鼻息", "体温", "余温",
)


def _keep(body: str) -> bool:
    """够不够格当"重话"：不许是办事的话，得沾感情的事，也别是"浓"的那种。"""
    if len(body) < MIN_CHARS:
        return False
    if NOISE_RE.search(body):
        return False
    # 越界的、擦边的那几句不进这个抽屉：它们是防线，不是心里话
    if any(w in body for w in ("涩图", "露骨", "无衣", "脱", "摸你")):
        return False
    # 语气卡里明令禁止的"抒情开头"，别拿它当范本喂回去
    if body.startswith(("哎呀", "诶嘿", "呜")):
        return False
    if sum(1 for w in FANCY_WORDS if w in body) >= 2:
        return False
    # 是来历/讲故事，不是对伙伴说的心里话 → 不收
    # （她会编设定，编出来的更像真的，所以连"很久很久以前"这种口吻一起挡）
    if any(w in body for w in LORE_WORDS) and "伙伴" not in body:
        return False
    return any(w in body for w in FEEL_WORDS)


def _default() -> dict:
    return {"items": [], "seeded_at": ""}


def _now() -> datetime:
    return datetime.now()


def _now_str() -> str:
    return _now().strftime("%Y-%m-%d %H:%M:%S")


def _norm(text: str) -> str:
    """比较用的归一化：去掉空白和标点，只留字（中文标点也算标点）。"""
    return re.sub(r"[\W_]+", "", str(text or ""))


def extract_code(text: str) -> str:
    """从她的回复里取最后一个暗号；不是 CODES 里的就返回空。"""
    codes = _CODE_RE.findall(str(text or ""))
    if not codes:
        return ""
    code = codes[-1].strip("[]").lower()
    return code if code in CODES else ""


def clean(text: str) -> str:
    """去掉暗号后的那句话。"""
    out = _CODE_RE.sub("", str(text or ""))
    return " ".join(out.split()).strip()


def should_open(task: str) -> bool:
    """这一轮要不要把"重话"摆到她面前。"""
    t = str(task or "").strip()
    if len(t) < 3:
        return False
    if any(w in t for w in SKIP_WORDS):
        return False
    return any(w in t for w in STRONG_WORDS) or any(w in t for w in EMO_WORDS)


def _load() -> dict:
    data = json_store.load(STATE, _default()) or _default()
    if not isinstance(data, dict):
        return _default()
    if not isinstance(data.get("items"), list):
        data = _default()
    return data


def note(
    text: str,
    session_id: str | None = None,
    owner: str | None = None,
    day: str | None = None,
) -> dict | None:
    """一条 assistant 消息进来：带 CODES 暗号的就收进抽屉。失败一律静默。"""
    try:
        code = extract_code(text)
        if not code:
            return None
        body = clean(text)
        if not _keep(body):
            return None
        key = _norm(body)[:24]
        if not key:
            return None

        record = {
            "id": f"h{int(_now().timestamp() * 1000)}",
            "text": body[:220],
            "code": code,
            "owner": str(owner or "local"),
            "session": str(session_id or "")[:40],
            "day": str(day or _now().strftime("%Y-%m-%d"))[:10],
            "added": _now_str(),
            "last_used": "",
            "uses": 0,
        }
        result: dict = {}

        def _apply(d: dict) -> dict:
            items = list(d.get("items") or [])
            # 去重一：开头 24 个字一样就算同一句
            for old in items:
                if _norm(old.get("text"))[:24] == key:
                    return d
            # 去重二（语义）：**只对"承诺类"的话生效**
            #   例："等会儿给你讲讲小时候的事" / "欠你一场小时候的故事"
            #   普通重话不动它 —— 那些是语气样本，挤成一条反而没味道
            try:
                import promise_ledger as _pl
                import semantic as _sem

                if _pl.detect(body):
                    _same_owner = [
                        str(x.get("text") or "")
                        for x in items
                        if str(x.get("owner") or "local") == record["owner"]
                    ]
                    _idx = _sem.similar(body, _same_owner, 0.87)
                    if _idx >= 0:
                        return d
            except Exception:
                pass
            items.append(record)
            if len(items) > MAX_ITEMS:
                items.sort(key=lambda i: (int(i.get("uses") or 0), str(i.get("last_used") or "")))
                items = items[len(items) - MAX_ITEMS:]
            result["added"] = True
            return {**d, "items": items}

        json_store.update(STATE, _apply, _default())
        return record if result.get("added") else None
    except Exception:
        return None


def seed(db_path=None) -> int:
    """把历史回复里带暗号的全量回填一次（幂等：已有的不会重复收）。"""
    try:
        import config

        path = Path(db_path or config.SESSION_DB)
    except Exception:
        return 0
    if not path.is_file():
        return 0

    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            rows = conn.execute(
                "SELECT session_id, content, created_at FROM messages "
                "WHERE role = 'assistant' ORDER BY id ASC"
            ).fetchall()
        finally:
            conn.close()
    except Exception:
        return 0

    added = 0
    for row in rows:
        try:
            session_id = row[0]
            content = row[1]
            day = str(row[2] or "")[:10]
            if note(content, session_id=session_id, owner=_owner_of(session_id), day=day):
                added += 1
        except Exception:
            continue
    try:
        json_store.update(STATE, lambda d: {**d, "seeded_at": _now_str()}, _default())
    except Exception:
        pass
    return added


def _owner_of(session_id: str | None) -> str:
    """这条会话属于谁（多人隔离用）。查不到就当 local。"""
    try:
        import config

        path = Path(config.SESSION_DB)
        if not path.is_file():
            return "local"
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            row = conn.execute(
                "SELECT owner FROM sessions WHERE id = ? LIMIT 1", (str(session_id or ""),)
            ).fetchone()
        finally:
            conn.close()
        return str((row[0] if row else "") or "local")
    except Exception:
        return "local"


def _usable(items: list[dict], owner: str) -> list[dict]:
    """这个 owner 能看到的条目（多人隔离：别人的话不能摆到他面前）。"""
    owner = str(owner or "local")
    out = []
    for item in items:
        try:
            who = str(item.get("owner") or "local")
        except Exception:
            continue
        if owner == "local":
            if who in ("local", "", "None"):
                out.append(item)
        elif who == owner:
            out.append(item)
    return out


def _lcsub(a: str, b: str) -> int:
    """最长公共子串长度（短文本够用）。"""
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    best = 0
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        for j in range(1, len(b) + 1):
            if a[i - 1] == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
    return best


def _too_similar(a: str, b: str, n: int = 6) -> bool:
    """和最近说过的话太像？（最长共同片段 >= n 字就算）"""
    a = "".join(str(a or "").split())
    b = "".join(str(b or "").split())
    return _lcsub(a, b) >= n


def _forms(item: dict) -> list[dict]:
    """一句话的所有说法：第 0 个是原句（就借条目本人记账），后面是变体。

    为什么要有变体
        同一句深情被原样搬 17 次，问题不在"选哪一句"，在"这一整串字是固定的"。
        只换条目不改措辞，模型照样把那串字当口头禅背下来。所以每个条目可以有
        2~3 个同义说法，轮换落到不同措辞上 —— 意思还在，字不重样。
    """
    forms = [item]
    for v in item.get("variants") or []:
        if isinstance(v, dict) and str(v.get("text") or "").strip():
            forms.append(v)
    return forms


def _pick_form(item: dict, recent: str = "") -> tuple[dict, int]:
    """在这个条目的几个说法里挑一个：最近少用的优先，和刚说过的话太像的让位。

    返回 (说法, 下标)。下标 0 = 原句，>0 = variants[下标-1]。
    """
    forms = _forms(item)
    usable = [
        (idx, f)
        for idx, f in enumerate(forms)
        if not (recent and _too_similar(str(f.get("text") or ""), recent))
    ]
    if not usable:
        usable = list(enumerate(forms))
    # 用得少优先；次数一样就挑最久没用的（空 = 从没用过，排最前）
    usable.sort(key=lambda pair: (int(pair[1].get("uses") or 0), str(pair[1].get("last_used") or "")))
    idx, form = usable[0]
    return form, idx


def seed_variants(path=None) -> int:
    """把 heavy_variants.json 里的同义说法并进抽屉（幂等：已有的不会重复加）。

    只加不改：原句、uses、last_used 一律不动，所以踩了也不会把记账搞乱。
    """
    try:
        src = json_store.load(path or VARIANTS, {"items": []}) or {}
        table: dict[str, list[str]] = {}
        for row in src.get("items") or []:
            if not isinstance(row, dict):
                continue
            key = _norm(row.get("text"))[:24]
            got = [str(x).strip() for x in (row.get("variants") or []) if str(x).strip()]
            if key and got:
                table[key] = got
        if not table:
            return 0

        def _lookup(text: str):
            """按去掉标点的前缀找变体。

            源文件里的原句常常只写了前半截（后面跟「…」），归一化后比 24 字短，
            所以不能只做等长比较 —— 一方是另一方的前缀也算对上（短的那边至少 12 字，
            太短的前缀容易误配到别的句子上）。
            """
            k = _norm(text)[:24]
            if not k:
                return None
            if k in table:
                return table[k]
            for key, got in table.items():
                if len(key) >= 12 and (k.startswith(key) or key.startswith(k)):
                    return got
            return None

        added = 0

        def _apply(d: dict) -> dict:
            nonlocal added
            items = list(d.get("items") or [])
            for item in items:
                if not isinstance(item, dict):
                    continue
                got = _lookup(str(item.get("text") or ""))
                if not got:
                    continue
                variants = [v for v in (item.get("variants") or []) if isinstance(v, dict)]
                have = {str(v.get("text") or "") for v in variants}
                for text in got:
                    if text in have:
                        continue
                    variants.append({"text": text, "uses": 0, "last_used": ""})
                    added += 1
                item["variants"] = variants
            return {**d, "items": items}

        json_store.update(STATE, _apply, _default())
        return added
    except Exception:
        return 0


def take(
    task: str,
    owner: str = "local",
    session_id: str | None = None,
    recent: str = "",
) -> dict:
    """这一轮该让她想起哪一句。没有合适的就返回 {}（不硬塞）。"""
    try:
        if not should_open(task):
            return {}
        data = _load()
        items = _usable(list(data.get("items") or []), owner)
        if len(items) < 3:
            return {}

        cutoff = _now() - timedelta(hours=COOLDOWN_HOURS)
        fresh = []
        for item in items:
            # 和最近说过的太像 → 跳过（防止反复用同一个结尾）
            # 但有变体时，只要还有**一种说法**不像就还算可用 —— 变体本来就是用来换皮的
            texts = [str(f.get("text") or "") for f in _forms(item)]
            if recent and texts and all(_too_similar(t, recent) for t in texts):
                continue
            stamp = str(item.get("last_used") or "")
            if not stamp:
                fresh.append(item)
                continue
            try:
                if datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S") < cutoff:
                    fresh.append(item)
            except Exception:
                fresh.append(item)

        # 轮换：最近挑过的几条先排除；排完太少就放弃排除（别硬空手）
        # 注意：这里的变量不能叫 recent —— 那是参数（她最近说过的话），
        # 一旦被覆盖，_pick_form 就会拿一串 repr 去比相似度，变体过滤直接失效。
        recent_used = sorted(
            (i for i in fresh if i.get("last_used")),
            key=lambda i: str(i.get("last_used")),
            reverse=True,
        )[:RECENT_EXCLUDE]
        recent_ids = {str(i.get("id")) for i in recent_used}
        pool = [i for i in fresh if str(i.get("id")) not in recent_ids]
        if len(pool) < 3:
            pool = fresh
        if not pool:
            return {}

        pool.sort(key=lambda i: (int(i.get("uses") or 0), str(i.get("last_used") or "")))
        chosen = pool[0]
        chosen_id = str(chosen.get("id"))

        # 选到条目之后再选说法：原句用得多了，就换一个同义说法上
        form, form_idx = _pick_form(chosen, recent)
        text = str(form.get("text") or "")

        # 记账：条目和这次用到的那种说法都要记 —— 条目负责"轮换到下一句"，
        # 说法负责"这一句别再原样出现"
        def _mark(d: dict) -> dict:
            items2 = list(d.get("items") or [])
            for item in items2:
                if str(item.get("id")) != chosen_id:
                    continue
                item["uses"] = int(item.get("uses") or 0) + 1
                item["last_used"] = _now_str()
                if form_idx > 0:
                    variants = item.get("variants") or []
                    if 0 <= form_idx - 1 < len(variants):
                        v = variants[form_idx - 1]
                        v["uses"] = int(v.get("uses") or 0) + 1
                        v["last_used"] = _now_str()
                break
            return {**d, "items": items2}

        json_store.update(STATE, _mark, _default())
        return {
            "text": text,
            "code": str(chosen.get("code") or ""),
            "day": str(chosen.get("day") or ""),
            "id": chosen_id,
            "form": form_idx,
        }
    except Exception:
        return {}


def block(
    task: str,
    owner: str = "local",
    session_id: str | None = None,
    recent: str = "",
) -> tuple[str, dict]:
    """给提示词用的一段（没有就返回空串）。"""
    chosen = take(task, owner=owner, session_id=session_id, recent=recent)
    text = chosen.get("text") or ""
    if not text:
        return "", {}
    body = (
        "\n<her_heavy>\n"
        "【你自己说过的一个意思】（这是**你自己**的，不是伙伴说的，也不是书里的话。"
        f"是{chosen.get('day') or '以前'}那天你心里的话）\n"
        f"「{text[:12]}…」（你以前说过一个这样的意思；用你自己**现在**的话讲，别用原句里连续 6 个字以上）\n"
        "（合适的时候可以提起它，但**别每轮都提**。要说，就用你**现在**的说话方式说——"
        "照原话那个腔调搬一遍，会显得又浓又假；一句话说成口头禅，就不值钱了。"
        "同一个意思你也有过别的讲法，所以别把这串字当固定台词。）\n"
        "</her_heavy>\n"
    )
    return body, chosen


def stats() -> dict:
    try:
        data = _load()
        items = list(data.get("items") or [])
        by_code: dict[str, int] = {}
        for item in items:
            code = str(item.get("code") or "?")
            by_code[code] = by_code.get(code, 0) + 1
        used = sum(1 for i in items if i.get("last_used"))
        forms = sum(len(_forms(i)) for i in items)
        return {
            "total": len(items),
            "used": used,
            "never_used": len(items) - used,
            "forms": forms,
            "variants": forms - len(items),
            "by_code": by_code,
            "seeded_at": data.get("seeded_at") or "",
        }
    except Exception:
        return {
            "total": 0,
            "used": 0,
            "never_used": 0,
            "forms": 0,
            "variants": 0,
            "by_code": {},
            "seeded_at": "",
        }


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    if "--seed" in sys.argv:
        n = seed()
        print(f"回填完成：新增 {n} 条")
    if "--variants" in sys.argv:
        n = seed_variants()
        print(f"变体并库完成：新增 {n} 个说法")
    if "--stats" in sys.argv or "--seed" in sys.argv or "--variants" in sys.argv:
        print(stats())
    if len(sys.argv) == 1 or "--demo" in sys.argv:
        print("stats:", stats())
        print("该开吗（你说的爱是什么）:", should_open("你说的爱，到底是什么样的？"))
        print("该开吗（今天天气怎么样）:", should_open("今天天气怎么样"))
