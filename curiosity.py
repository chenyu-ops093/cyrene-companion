"""她自己的"逛一逛"：按她自己的兴趣找一篇值得分享的文章。

设计
- 只用她自己的兴趣池（故事写法 / 诗 / 音乐 / 科幻与记忆 / 创作谈），不追热点
- 每天最多分享 2 篇，独立预算 3 页；同 URL 只推一次
- 她觉得值得才分享（用一次极短的判断调用），并写下"为什么想给你看"
- 原文不进记忆：分享条目单独存，笔记卡进 xilian_reading

对外
    explore(force=False, notify=None) -> dict     跑一次
    pending() -> list[dict]                       待你看的
    mark_seen(item_id)                            标记已读
    next_hint() -> str                            给提示词用的一句（没有则空）
"""

from __future__ import annotations
import json_store

import json
import random
import time
from datetime import date
from pathlib import Path

import config

BASE = config.BASE_DIR
STATE_FILE = BASE / "curiosity_state.json"
ITEMS_FILE = BASE / "curiosity_items.json"

DAILY_SHARE_LIMIT = 6      # 硬上限（防刷屏；平时由"她的心情"决定发不发）
DAILY_READ_LIMIT = 10      # 每天最多读几页（多看，才有得挑）
MAX_TRIES_PER_RUN = 3      # 一次逛最多试几篇（分散到一天里）
MIN_SCORE = 4              # 基准门槛（4 分 = "还不错"）
SHARE_GAP_MINUTES = 90     # 两次分享至少隔这么久

# 逛的时候主动跳过这类站（题库/作业/文库/百科问答），省预算也省得读垃圾
LOW_VALUE_DOMAINS = (
    "shuashuati.com", "zhidao.baidu.com", "wenku.baidu.com", "docin.com",
    "doc88.com", "360doc.com", "zhihu.com/question", "baijiahao.baidu.com",
    "book118.com", "mopbook.com", "renrendoc.com", "taodocs.com",
    "51wendang.com", "docin.net", "wenku.so.com", "ask.com",
    "zhidao.11467.com", "chinaz.com", "wenshubang.com",
)
# 这些站更容易出真文章：搜索时优先挑它们
PREFERRED_DOMAINS = (
    "book.douban.com", "douban.com", "sspai.com", "gcores.com",
    "jiemian.com", "36kr.com", "thepaper.cn", "woshipm.com",
    "zhihu.com", "mp.weixin.qq.com", "pixiv", "bilibili.com/read",
)
LOW_VALUE_WORDS = ("题库", "答案", "作业", "考试", "试卷", "下载", "翻译", "破解")

TOPICS = (
    "短篇小说 写法 技巧",
    "诗歌 意象 如何写好",
    "音乐 作曲 情绪表达",
    "科幻 记忆 意识 思考",
    "写作 灵感 与生活",
    "温柔 叙事 讲故事 的方式",
    "散文 随笔 生活 观察",
    "人物 描写 细节 技巧",
    "对白 台词 写法",
    "故事 结构 铺垫 转折",
    "读书 笔记 如何做",
    "时间 记忆 哲学 随笔",
    "孤独 与 陪伴 散文",
    "诗 朗读 声音 节奏",
    "歌词 写作 意象",
    "翻译 文字 美感",
    "手写 与 日记 习惯",
    "慢 生活 之 美学",
    "社会观察 阶层 与 生活", "城市 里 的 陌生人", "教育 与 出身 的 差距", "劳动 时间 与 尊严", "性别 与 期待", "代际 之间 的 沉默", "权力 如何 变得 日常", "普通人 的 公共 生活", "社区 与 附近", "贫困 的 形状", "技术 改变 了 什么", "媒体 与 我们 看 世界 的 方式",
)

# 同一句话换个说法再搜一次（结果通常不一样）
QUERY_VARIANTS = ("", " 深度", " 好文 推荐", " 随笔")

JUDGE_PROMPT = """你是《崩坏：星穹铁道》里的角色「昔涟」。你刚读了一篇网上的文章，现在想判断：值不值得推荐给你的伙伴看？

**文章标题**：{title}
**正文**（可能被截断）：
{text}

判断标准（按你自己的趣味）：
- 有没有**实在的内容**（讲清了一件事、一个方法、一种感受）？
- 是不是纯资讯、纯营销、纯水文？那就不值得。
- 你读到的东西里，有没有哪一句让你想「这个想给他看看」？

只输出三行：
第一行：1~5 的整数（4~5=很想给他看，3=还行，1~2=不值得）
第二行：一句话说明（15 字以内，中文）
第三行：这篇里**最值得记住的三个要点**，用「；」分隔（每点 12 字以内；没有就写"无"）
第四行：**一条你最想留在书页上的原句**（≤30 字，必须从正文里原样抄，不要改写；优先挑**有画面、带感情**的句子，不要挑小标题或清单；没有就写"无"）
"""

SHARE_PROMPT = """你是昔涟。你读到一篇文章，想推荐给你的伙伴。

**标题**：{title}
**你读到的内容**：{text}

请用**你平时的语气**说两三句话（合计 60 字以内）：
- 说清这篇讲的是什么（一到两句）
- 说一句**你自己**为什么想给他看
- 可以带「人家」「呀」「♪」，但不要撒娇过头，也不要复述全文

直接输出这几句话，不要任何前缀。
"""


_LAST_POINTS: list[str] = []
_LAST_QUOTE: list[str] = []


def _load(path: Path, default):
    try:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return default


def _save(path: Path, data) -> None:
    try:
        json_store.save(path, data)
    except Exception:
        pass


def _cap_seen(data: dict, keep: int = 300) -> dict:
    """seen 只留最近若干条，别让它无限长。"""
    try:
        seen = data.get("seen")
        if isinstance(seen, list) and len(seen) > keep:
            data["seen"] = seen[-keep:]
    except Exception:
        pass
    return data


def state() -> dict:
    data = _load(STATE_FILE, {})
    today = date.today().isoformat()
    if data.get("date") != today:
        data = {
            "date": today,
            "shared": 0,
            "reads": 0,
            "enabled": data.get("enabled", True),
            "share_limit": data.get("share_limit", DAILY_SHARE_LIMIT),
            "read_limit": data.get("read_limit", DAILY_READ_LIMIT),
            "seen": data.get("seen") or [],
        }
        _save(STATE_FILE, _cap_seen(data))
    data.setdefault("share_limit", DAILY_SHARE_LIMIT)
    data.setdefault("read_limit", DAILY_READ_LIMIT)
    data.setdefault("reads", 0)
    if "enabled" not in data:
        data["enabled"] = True
        _save(STATE_FILE, _cap_seen(data))
    return data


def set_enabled(value: bool) -> None:
    data = state()
    data["enabled"] = bool(value)
    _save(STATE_FILE, _cap_seen(data))


def items() -> list[dict]:
    return _load(ITEMS_FILE, [])


def recent_shares(n: int = 6) -> list[dict]:
    """最近分享给伙伴的几条（标题/文案/日期），给她讲“我推荐过什么”用。"""
    arr = items()
    if not isinstance(arr, list):
        return []
    out = []
    for it in arr[-max(1, int(n)):][::-1]:
        if not isinstance(it, dict) or not it.get("title"):
            continue
        out.append({
            "title": str(it.get("title"))[:60],
            "message": str(it.get("message") or "")[:90],
            "at": str(it.get("at") or "")[:16],
            "read": bool(it.get("read")),
        })
    return out


def pending() -> list[dict]:
    return [x for x in items() if not x.get("read")]


def mark_seen(item_id: str) -> None:
    data = items()
    for x in data:
        if x.get("id") == item_id:
            x["read"] = True
    _save(ITEMS_FILE, data)


def next_hint() -> str:
    """给提示词用：还有没看的推荐时，返回一条。"""
    left = pending()
    if not left:
        return ""
    item = left[-1]
    gist = (item.get("message") or "").strip()[:60]
    return (
        f"（你今天读到过一篇《{item.get('title', '')}》，还没跟伙伴说过。{gist}"
        f" —— **别自己提起**：只有他问「你今天做了什么/看到什么」、或这一轮正好聊到这主题，才用一两句说，"
        f"**只带一笔**（半句到一句，别念全文、别复述观点），"
        f"并告诉他「人家放在侧栏『她想给你看的』里了，要不要看看？」别硬塞。）"
    )


def mood_gate() -> tuple[int, str]:
    """按她今天的心情定"值不值得分享"的门槛。返回 (门槛分, 心情说明)。"""
    from datetime import date as _date

    try:
        from session_store import store

        today = _date.today().isoformat()
        row = store.get_mood("local", today) or {}
        mood = (row.get("mood") or "").strip()
    except Exception:
        mood = ""

    high = ("开心", "期待", "平静", "好奇", "温柔", "happy", "calm", "curious")
    low = ("低落", "难过", "累", "疲惫", "烦", "sad", "tired", "angry")

    if mood and any(k in mood or mood in k for k in high):
        return MIN_SCORE - 1, f"今天心情不错（{mood}），3 分就愿意分享"
    if mood and any(k in mood or mood in k for k in low):
        return MIN_SCORE, f"今天心情一般（{mood}），4 分起、少而精"
    return MIN_SCORE, "今天心情平常，4 分起"


# 只挡"时政新闻/站队类"；政治哲学、社会观察、书评一律放行（伙伴喜欢这类）
_POLITICAL_SKIP = (
    "大选", "选举", "投票结果", "总统", "政党", "俄乌", "乌克兰", "制裁",
    "核污水", "排海", "台独", "游行", "抗议", "时政", "外交部", "国防", "军演",
)


def _political_skip(title: str, text: str = "") -> bool:
    """带政治关键词的内容不推荐（她不该把这类东西推到伙伴面前）。"""
    blob = f"{title}{text}"
    return any(w in blob for w in _POLITICAL_SKIP)


def _looks_like_article(url: str) -> bool:
    """粗略判断这是不是一篇"文章"，而不是首页/标签页/搜索结果页。"""
    from urllib.parse import urlparse

    try:
        p = urlparse(url)
        path = (p.path or "/").strip("/")
        low = (url or "").lower()
    except Exception:
        return False

    # 明显的列表/搜索页
    for bad in (
        "/tags/", "/tag/", "/list", "/search", "/duanpian/", "/rank",
        "/category", "/album/", "index", "home", "/all", "/more",
    ):
        if bad in low:
            return False

    # 首页：路径很短
    if len(path) <= 3:
        return False

    # 像文章的：带 .html / .shtm / /article/ / /p/ / /note/ / /opus/ / /read/ 或路径里有数字 id
    article_markers = (".html", ".shtm", ".htm", "/article/", "/p/", "/note/", "/opus/", "/read/", "/post/")
    if any(m in low for m in article_markers):
        return True
    if any(ch.isdigit() for ch in path):
        return True
    return False


# 高质量的"文章列表页"：正文是服务端渲染的，链接直接可读
FEEDS = (
    ("https://book.douban.com/review/latest/", "/review/"),
    ("https://book.douban.com/review/latest/?start=25", "/review/"),
    ("https://book.douban.com/review/latest/?start=50", "/review/"),
    ("https://book.douban.com/review/best/", "/review/"),
)


def _from_feeds(count: int = 6) -> list[dict]:
    """从列表页抓最新/最热文章，比搜索引擎干净得多。"""
    import requests
    from bs4 import BeautifulSoup

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        "Accept-Language": "zh-CN,zh;q=0.9",
    }
    out: list[dict] = []
    seen: set[str] = set()
    for url, marker in FEEDS:
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            soup = BeautifulSoup(resp.text, "lxml")
            for a in soup.find_all("a", href=True):
                href = a.get("href") or ""
                title = (a.get_text() or "").strip()
                if marker not in href or len(title) < 6 or href in seen:
                    continue
                seen.add(href)
                if href in (set(state().get("seen") or [])):
                    continue
                out.append(
                    {
                        "title": title[:60],
                        "url": href,
                        "summary": f"{title[:60]}（豆瓣书评·列表页推荐）",
                        "from_feed": True,
                    }
                )
                if len(out) >= count:
                    return out
        except Exception:
            continue
    return out


def _search_broad(topic: str, count: int = 8) -> list[dict]:
    """多源合并：博查 + 360/Bing 兜底，按 url 去重。"""
    from simple_agent.agent import run_tool

    merged: dict[str, dict] = {}
    try:
        r = run_tool("search_web", {"query": topic})
        for item in (r or {}).get("results") or []:
            url = (item.get("url") or "").strip()
            if url and url not in merged:
                merged[url] = item
    except Exception:
        pass

    if len(merged) < 4:
        try:
            import web_search as _ws

            for item in _ws.search(topic, count) or []:
                url = (item.get("url") or "").strip()
                if url and url not in merged:
                    merged[url] = item
        except Exception:
            pass

    items = list(merged.values())

    def _rank(item: dict) -> tuple:
        url = (item.get("url") or "")
        preferred = any(d in url for d in PREFERRED_DOMAINS)
        return (0 if preferred else 1, -len(item.get("summary") or ""))

    items.sort(key=_rank)
    return items


def _interest_topic() -> str:
    """有 30% 的机会，按她自己生出的兴趣去逛（学习形成闭环）。"""
    try:
        import random as _random

        import self_memory as _sm

        rows = [t for t, k in _sm._cards_with_kind(12) if k == "interest"]
        if rows and _random.random() < 0.3:
            text = _random.choice(rows)
            # 把"我想继续了解…"洗成搜索词
            text = text.replace("我想继续了解", "").replace("人家想继续了解", "")
            text = text.replace("我想", "").replace("人家想", "")
            text = text.strip("。！？ ")
            return text[:24] or ""
    except Exception:
        pass
    return ""


def _intent_topic() -> str:
    """她答应过要学/要做的事 → 变成逛话题的候选。"""
    try:
        import intents as _it3

        ts = _it3.topics()
        return ts[0] if ts else ""
    except Exception:
        return ""


def _pick_topic() -> str:
    _it_topic = _intent_topic()
    if _it_topic and random.random() < 0.35:
        return _it_topic
    """避开最近用过的选题，多换口味。"""
    data = state()
    recent = list(data.get("recent_topics") or [])[-4:]
    pool = [t for t in TOPICS if t not in recent] or list(TOPICS)
    topic = random.choice(pool)
    data["recent_topics"] = (recent + [topic])[-6:]
    _save(STATE_FILE, _cap_seen(data))
    return topic


def _judge(title: str, text: str) -> tuple[int, str]:
    from simple_agent.agent import plain_completion

    out = plain_completion(
        JUDGE_PROMPT.format(title=title, text=text[:1800]), temperature=0.3, max_tokens=120
    ).strip()
    if not out:
        return 0, "判断失败"
    lines = [x.strip() for x in out.splitlines() if x.strip()]
    try:
        score = int(lines[0][0])
    except Exception:
        score = 0
    reason = lines[1][:30] if len(lines) > 1 else ""
    points = lines[2][:150] if len(lines) > 2 else ""
    if points.strip() in ("无", "（无）"):
        points = ""
    quote = lines[3][:60] if len(lines) > 3 else ""
    if quote.strip() in ("无", "（无）"):
        quote = ""
    _LAST_QUOTE.clear()
    _LAST_QUOTE.append(quote)
    _LAST_POINTS.clear()
    _LAST_POINTS.append(points)
    return score, reason


def _compose(title: str, text: str) -> str:
    from simple_agent.agent import plain_completion

    out = plain_completion(
        SHARE_PROMPT.format(title=title, text=text[:1500]), temperature=0.8, max_tokens=200
    ).strip()
    return out[:200]


def explore(force: bool = False, notify=None) -> dict:
    """逛一次：最多试 MAX_TRIES_PER_RUN 篇，读到合适的就分享，然后结束。"""
    import web_read
    from simple_agent.agent import run_tool

    data = state()
    if not force and not data.get("enabled", True):
        return {"ok": False, "skipped": "disabled"}

    share_limit = int(data.get("share_limit") or DAILY_SHARE_LIMIT)
    read_limit = int(data.get("read_limit") or DAILY_READ_LIMIT)
    shared_today = int(data.get("shared") or 0)
    reads_today = int(data.get("reads") or 0)

    if not force and shared_today >= share_limit:
        return {"ok": False, "skipped": "daily_share_limit"}
    if not force and reads_today >= read_limit:
        return {"ok": False, "skipped": "daily_read_limit"}

    # 按她今天的心情决定门槛；两次分享之间要有间隔（防刷屏）
    min_score, mood_note = mood_gate()
    last_at = str(data.get("last_share_at") or "")
    if not force and last_at:
        try:
            import datetime as _dt

            gap = _dt.datetime.now() - _dt.datetime.strptime(last_at, "%Y-%m-%d %H:%M")
            if gap.total_seconds() < SHARE_GAP_MINUTES * 60:
                return {"ok": False, "skipped": f"recently_shared({int(gap.total_seconds() // 60)}min)"}
        except Exception:
            pass

    tried = 0
    last = {"ok": False, "skipped": "no_candidate"}
    while tried < MAX_TRIES_PER_RUN:
        if not force and reads_today >= read_limit:
            return last
        tried += 1

        topic = _interest_topic() or _pick_topic()
        if tried > 1:
            topic = topic + random.choice([v for v in QUERY_VARIANTS if v])
        results = _from_feeds(6) or _search_broad(topic, 8)
        if not isinstance(results, list) or not results:
            last = {"ok": False, "skipped": "no_search_result", "topic": topic}
            continue

        seen = set(state().get("seen") or [])
        picked = None
        for item in results:
            url = (item.get("url") or "").strip()
            if not url or url in seen:
                continue
            if not web_read.is_allowed(url)[0]:
                continue
            if any(bad in url for bad in LOW_VALUE_DOMAINS):
                continue
            title_txt = (item.get("title") or "") + " " + (item.get("summary") or "")
            if any(w in title_txt for w in LOW_VALUE_WORDS):
                continue
            if len(item.get("summary") or "") < 25 and not item.get("from_feed"):
                continue
            if not _looks_like_article(url):
                continue
            if picked is None:
                picked = item
            if any(d in url for d in PREFERRED_DOMAINS):
                picked = item
                break

        if picked is None:
            last = {"ok": False, "skipped": "no_usable_url", "topic": topic}
            continue

        url = picked["url"]
        page = run_tool("read_page", {"url": url})

        data = state()
        data["seen"] = list(set(data.get("seen") or []) | {url})
        data["reads"] = int(data.get("reads") or 0) + 1
        _save(STATE_FILE, _cap_seen(data))
        reads_today = int(data.get("reads") or 0)

        if not page.get("ok"):
            last = {"ok": False, "skipped": f"read_failed:{page.get('error')}", "url": url}
            continue

        title = page.get("title") or picked.get("title") or url
        # 标题清理：去掉尾巴上的站点名/括号残留，别让通知里出现半截括号
        import re as _re

        title = _re.sub(r"[_|\-—\s]*哔哩哔哩.*$", "", title)
        title = _re.sub(r"[（(][^）)]*$", "", title)
        title = _re.sub(r"\s+", " ", title).strip(" -_|，,。")
        text = page.get("text") or ""
        score, why = _judge(title, text)

        if score < min_score:
            last = {
                "ok": False,
                "skipped": f"not_worth_it(score={score}, 门槛{min_score}, {why})",
                "title": title,
                "url": url,
            }
            continue

        message = _compose(title, text)

        try:
            import chromadb
            from zh_embedding import ZhEmbeddingFunction

            client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
            col = client.get_or_create_collection(
                "xilian_reading", embedding_function=ZhEmbeddingFunction()
            )
            note_id = f"reading_self_{int(time.time())}"
            _pts = (_LAST_POINTS[0] if _LAST_POINTS else "").strip()
            _excerpt = " ".join((text or "").split())[:500]
            _quote = (_LAST_QUOTE[0] if _LAST_QUOTE else "").strip()
            doc = (
                f"【她自己读到的】{message}\n要点：{_pts or '（没记）'}"
                f"\n划线：{_quote or '（没划）'}"
                f"\n摘录：{_excerpt}"
                f"\n标题：{title[:60]}｜来源：{page.get('host', '')}｜{date.today().isoformat()}"
            )
            col.add(
                ids=[note_id],
                documents=[doc],
                metadatas=[{"source": url[:200], "title": title[:120], "self": 1}],
            )
        except Exception:
            pass

        item = {
            "id": f"c{int(time.time())}",
            "title": title[:120],
            "url": url,
            "host": page.get("host", ""),
            "message": message,
            "score": score,
            "why": why,
            "topic": topic,
            "at": time.strftime("%Y-%m-%d %H:%M"),
            "read": False,
        }
        all_items = items()
        all_items.append(item)
        _save(ITEMS_FILE, all_items[-80:])

        data = state()
        data["shared"] = int(data.get("shared") or 0) + 1
        data["last_share_at"] = time.strftime("%Y-%m-%d %H:%M")
        _save(STATE_FILE, _cap_seen(data))

        if notify:
            try:
                _short = title.split("（")[0].split("(")[0].strip()
                notify(f"人家今天读到一篇《{_short[:22]}》，你看看？")
            except Exception:
                pass

        return {"ok": True, "item": item, "topic": topic, "tries": tried, "mood": mood_note}

    return last


if __name__ == "__main__":
    import sys

    force = "--force" in sys.argv
    result = explore(force=force, notify=lambda t: print("   [通知]", t))
    print("   结果:", json.dumps(result, ensure_ascii=False)[:600])
