"""她的工具：从 agent.py 拆出来的「基础工具区」，函数体逐字没动。

为什么拆：这里是全项目改动最频繁的地方（加一个工具就要动它），
留在一个 3000 行文件的中段，每次都得先滚 200 行再滚 2000 行才能看到它。

调用方不用改：agent.py 里有一行 `from .tools import (...)`，把这些名字
原样再导出去，所以 `from simple_agent.agent import TOOLS / run_tool` 照旧能跑。

加新工具的步骤（3 步）：
  1. 在这个文件里写函数，返回 dict，失败时返回 {"ok": False, "error": ...}
  2. 需要参数校验就加一个 XxxInput(BaseModel)
  3. 在下面的 TOOLS 表里登记：函数、说明（说明要写给她看的，她照着挑工具）
"""
from __future__ import annotations

import ast
import datetime
import operator
import os
import re
import urllib.parse

import requests
from pydantic import BaseModel, ConfigDict, Field, ValidationError

import config

from .shared import _NO_WRITE, _OWNER_VAR

def get_time():
    # 按用户资料里的时区取时间；没填/认不出就退回北京时间。
    tz_name = "Asia/Shanghai"
    try:
        import user_profile

        tz_name = user_profile.timezone_name()
    except Exception:
        pass
    try:
        from zoneinfo import ZoneInfo

        now = datetime.datetime.now(ZoneInfo(tz_name))
    except Exception:
        now = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=8)
    return {
        "ok": True,
        "time": now.strftime("%Y-%m-%d %H:%M:%S"),
        "timezone": tz_name,
    }


_ALLOWED_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_ALLOWED_UNARYOPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_MAX_RESULT = 1e15
_MAX_POW_EXPONENT = 64
_MAX_POW_BASE = 1e6


def _safe_eval(node):
    """只允许数字与四则运算的安全求值（替代 eval）。"""
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("只支持数字")
        return node.value
    if isinstance(node, ast.UnaryOp):
        op = _ALLOWED_UNARYOPS.get(type(node.op))
        if op is None:
            raise ValueError("不支持的一元运算符")
        return op(_safe_eval(node.operand))
    if isinstance(node, ast.BinOp):
        op = _ALLOWED_BINOPS.get(type(node.op))
        if op is None:
            raise ValueError("不支持的运算符")
        left = _safe_eval(node.left)
        right = _safe_eval(node.right)
        if isinstance(node.op, ast.Pow):
            if not isinstance(right, int) or abs(right) > _MAX_POW_EXPONENT:
                raise ValueError("指数过大")
            if abs(left) > _MAX_POW_BASE:
                raise ValueError("底数过大")
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
            raise ValueError("除数不能为 0")
        value = op(left, right)
        if isinstance(value, (int, float)) and abs(value) > _MAX_RESULT:
            raise ValueError("结果过大")
        return value
    raise ValueError("表达式包含不允许的内容")


def calculator(expression: str):
    if not isinstance(expression, str) or not expression.strip():
        return {"ok": False, "error": "表达式为空"}
    if len(expression) > 200:
        return {"ok": False, "error": "表达式过长"}
    if not re.fullmatch(r"[0-9+\-*/().\s]+", expression):
        return {"ok": False, "error": "表达式包含非法字符"}
    try:
        result = _safe_eval(ast.parse(expression, mode="eval"))
        return {"ok": True, "expression": expression, "result": result}
    except Exception as e:
        return {"ok": False, "error": f"计算失败: {str(e)}"}


def get_weather(city: str):
    """查询指定城市的天气"""
    city = str(city or "").strip()
    if not city:
        try:
            import user_profile

            city = user_profile.city()
        except Exception:
            city = "北京"
    api_key = os.getenv("QWEATHER_API_KEY")
    if not api_key:
        return {"ok": False, "error": "没有配置和风天气Key"}

    host = config.weather_host()

    def _get_json(url: str) -> dict:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        try:
            return resp.json()
        except ValueError as exc:  # 返回的不是 JSON（例如网关错误页）
            raise RuntimeError(f"天气接口返回了非 JSON 内容（HTTP {resp.status_code}）") from exc

    # 先通过 GeoAPI 查找城市ID
    geo_url = f"{host}/geo/v2/city/lookup?location={city}&key={api_key}"
    try:
        geo_resp = _get_json(geo_url)
        if geo_resp.get("code") != "200" or not geo_resp.get("location"):
            return {"ok": False, "error": f"找不到城市: {city}"}

        location_id = geo_resp["location"][0]["id"]
        city_name = geo_resp["location"][0]["name"]

        # 再查实时天气
        weather_url = f"{host}/v7/weather/now?location={location_id}&key={api_key}"
        weather_resp = _get_json(weather_url)

        if weather_resp.get("code") != "200":
            return {"ok": False, "error": "天气查询失败"}

        now = weather_resp["now"]
        return {
            "ok": True,
            "city": city_name,
            "temp": now["temp"],
            "text": now["text"],
            "windDir": now["windDir"],
            "windScale": now["windScale"],
            "humidity": now["humidity"],
        }
    except Exception as e:
        return {"ok": False, "error": f"天气服务异常: {str(e)}"}


def _resolve_data_file(filename: str):
    """把文件名安全地解析到 data 目录内；越界/绝对路径/目录一律拒绝。

    只负责「位置合法性」，文件是否存在交给调用方判断，
    这样不存在的文件仍然返回 file_not_found（保持原有工具语义）。
    """
    name = str(filename or "").strip().replace("\\", "/")
    if not name or name.startswith("/") or ":" in name:
        raise ValueError("文件名不合法")
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        raise ValueError("不允许访问 data 目录之外的路径")

    base = config.DATA_DIR.resolve()
    candidate = (base / "/".join(parts)).resolve()
    if candidate != base and base in candidate.parents:
        return candidate
    raise ValueError("不允许访问 data 目录之外的路径")


def read_file(filename: str):
    try:
        filepath = _resolve_data_file(filename)
    except ValueError as e:
        return {"ok": False, "error": "invalid_path", "hint": f"只能读取 data 目录下的文件哦（{e}）"}
    if not filepath.is_file():
        return {"ok": False, "error": "file_not_found", "hint": f"文件 {filename} 不存在。"}
    try:
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        return {"ok": True, "filename": filename, "content": content[:2000]}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def search_web(query: str):
    """使用博查API搜索最新信息"""
    api_key = os.getenv("BOCHA_API_KEY")
    if not api_key:
        return {"ok": False, "error": "没有配置博查API Key"}

    url = "https://api.bochaai.com/v1/web-search"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "query": query,
        "summary": True,
        "count": 3,
    }
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        # 提取搜索结果
        results = []
        if "data" in data and "webPages" in data["data"]:
            for item in (data["data"]["webPages"].get("value") or [])[:8]:
                results.append(
                    {
                        "title": item.get("name"),
                        "url": item.get("url"),
                        "summary": item.get("summary"),
                    }
                )
        return {"ok": True, "results": results}
    except Exception as e:
        # Python 的 SSL 栈偶尔连不上博查（curl 能连）→ curl 兜底，再退到免 API 搜索
        try:
            import bocha_curl

            fallback = bocha_curl.bocha(query, 8)
            if fallback:
                return {"ok": True, "results": fallback, "via": "bocha-curl"}
        except Exception:
            pass
        try:
            import web_search as _ws

            alt = _ws.search(query, 5)
            if alt:
                return {"ok": True, "results": alt, "via": "bing-360"}
        except Exception:
            pass
        return {"ok": False, "error": str(e)}


def search_music(query: str):
    """搜索音乐：直接生成各大平台的搜索链接，保证 100% 成功"""
    # 对关键词进行 URL 编码
    encoded_query = urllib.parse.quote(query)

    # 生成网易云和B站的搜索链接
    netease_url = f"https://music.163.com/#/search/m/?s={encoded_query}&type=1"
    bilibili_url = f"https://search.bilibili.com/all?keyword={encoded_query}"

    return {
        "ok": True,
        "message": f"伙伴，人家帮你准备好搜索链接啦♪ 想听{query}的话，点开下面的链接就能找到啦！",
        "netease_link": netease_url,
        "bilibili_link": bilibili_url,
    }


class GetTimeInput(BaseModel):
    # 多传参数视为非法（与旧版 get_time(**args) 抛 TypeError 的行为一致，但信息更清楚）
    model_config = ConfigDict(extra="forbid")


class CalculatorInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expression: str = Field(description="数学表达式字符串，例如 '23*17+9'", min_length=1, max_length=200)


class ReadFileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(description="文件名，例如 'test.txt'", min_length=1, max_length=200)


class GetWeatherInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    city: str = Field(description="城市名称，例如 '北京'", min_length=1, max_length=50)


class SearchWebInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(description="搜索关键词", min_length=1, max_length=200)


class SearchMusicInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(description="歌名或歌手", min_length=1, max_length=100)


class DrawFortuneInput(BaseModel):
    """抽「涟漪签」：不需要任何参数（一天一签，按人+日期确定）。"""

    model_config = ConfigDict(extra="forbid")


class StartFocusInput(BaseModel):
    """开始一段专注（番茄钟）。"""

    model_config = ConfigDict(extra="forbid")

    minutes: int = Field(default=25, ge=5, le=180, description="专注多少分钟，默认 25")
    task: str = Field(default="", max_length=80, description="这一轮要做什么（可留空）")

class RecallMemoryInput(BaseModel):
    """翻旧记忆。"""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(default="", max_length=40, description="要回忆的关键词或那件事（可空）")


class NoteWantInput(BaseModel):
    """她自己想做的事（不为谁，是她自己的念头）。"""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=60, description="一句话：想做的事 / 没想明白的事 / 奇怪的现象")
    why: str = Field(default="", max_length=80, description="为什么（可空）")
    kind: str = Field(default="自己的", max_length=12, description="自己的 / 没想明白 / 奇怪的现象")


class SaveFavoriteInput(BaseModel):
    """把她想记住的东西存进收藏。"""

    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=200, description="要记住的东西本身（一句话/歌名/网页标题/你送的东西）")
    kind: str = Field(default="thing", max_length=24, description="类型：line（句子/台词）/ song（歌）/ quote（伙伴说的话）/ place（地方）/ thing（其他）")
    note: str = Field(default="", max_length=200, description="她自己的一句感想（可留空）")


class ReadPageInput(BaseModel):
    """读一个网页（只看正文，不看图片/脚本）。"""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=8, max_length=500, description="要读的网页地址（http/https）")


class SaveReadingNoteInput(BaseModel):
    """把读到的东西用自己的话记下来。"""

    model_config = ConfigDict(extra="forbid")

    gist: str = Field(min_length=1, max_length=200, description="你自己的一句话总结：你记住了什么")
    source: str = Field(default="", max_length=200, description="来源网址（可空）")
    title: str = Field(default="", max_length=120, description="页面标题（可空）")
    quote: str = Field(default="", max_length=80, description="你最想留下的那一句原文（照抄，可空）")


class ListenMusicInput(BaseModel):
    url: str = Field(..., description="B 站视频链接")
    model_config = ConfigDict(extra="forbid")


class ReadVideoInput(BaseModel):
    """读一个 B 站视频（只看"说出来的话"）。"""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=8, max_length=500, description="B 站视频地址（BV 号链接或 b23 短链）")
    focus: str = Field(
        default="",
        max_length=60,
        description="可选：想看的具体细节/关键词，例如「第 3 章讲了什么」；留空则返回整段摘要",
    )


class ReadBookPassageInput(BaseModel):
    """取她书架上一本书某一章的原文（供“念念书/念一段”用）。"""

    model_config = ConfigDict(extra="forbid")

    book_id: str = Field(min_length=1, max_length=80, description="书的内标 id（见书架/书单）")
    idx: int | None = Field(default=None, ge=1, description="第几章；不传则取最近读到的那章")


def start_focus(minutes: int = 25, task: str = "") -> dict:
    """开始专注：记下结束时间，客户端据此显示倒计时。"""
    try:
        import focus

        return focus.start(_OWNER_VAR.get(), minutes=minutes, task=task)
    except Exception as exc:
        return {"ok": False, "error": f"没能开始专注: {str(exc)[:200]}"}


def _mmss(sec) -> str:
    try:
        sec = int(sec or 0)
    except Exception:
        sec = 0
    return f"{sec // 60:02d}:{sec % 60:02d}"


def search_video(keyword: str, limit: int = 5) -> dict:
    """在 B 站搜视频，返回标题/时长/UP 主/链接（搜的是视频，不下载、不看画面）。

    找到后如果想聊内容，再用 read_video 读它的转写（只有前 3.5 分钟，除非配了 cookie）。
    """
    import re as _re

    import requests as _rq

    kw = (keyword or "").strip()
    if not kw:
        return {"ok": False, "error": "没有关键词"}
    n = max(1, min(int(limit or 5), 10))

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        "Referer": "https://www.bilibili.com/",
    }
    # 带上登录 cookie：B 站搜索不带 cookie 会被风控（返回空 / 412）
    try:
        import config as _cfg

        _sess = _cfg.env("BILI_SESSDATA") or ""
        if _sess:
            headers["Cookie"] = f"SESSDATA={_sess}"
    except Exception:
        pass
    try:
        resp = _rq.get(
            "https://api.bilibili.com/x/web-interface/search/type",
            params={"search_type": "video", "keyword": kw, "page": 1},
            headers=headers,
            timeout=20,
        )
        data = resp.json()
    except Exception as exc:
        return {"ok": False, "error": f"搜索失败：{exc}"}

    rows = ((data.get("data") or {}).get("result") or [])[:n]
    if not rows:
        return {"ok": False, "error": "没搜到视频"}

    def _clean(text: str) -> str:
        return _re.sub(r"<[^>]+>", "", str(text or "")).replace("&quot;", '"').strip()

    out = []
    for v in rows:
        bvid = v.get("bvid") or ""
        dur = v.get("duration") or ""
        out.append(
            {
                "title": _clean(v.get("title"))[:60],
                "bvid": bvid,
                "url": f"https://www.bilibili.com/video/{bvid}" if bvid else "",
                "duration": dur,
                "author": _clean(v.get("author"))[:20],
                "play": v.get("play"),
            }
        )
    return {"ok": True, "keyword": kw, "count": len(out), "videos": out}


def listen_music(url: str) -> dict:
    """听一首歌（B 站链接）：拉下音轨，算出调性/速度/明暗/起伏，讲感受用。

    注意：她听不见声音，这是"量"出来的特征。
    """
    try:
        import music_url

        info = music_url.listen(url)
        if not info.get("ok"):
            return {"ok": False, "error": info.get("error") or "没听成"}
        return {
            "ok": True,
            "title": info.get("title") or "",
            "seconds": info.get("seconds"),
            "key": info.get("key"),
            "tempo": info.get("tempo"),
            "brightness": info.get("brightness"),
            "dynamics": info.get("dynamics"),
            "trend": info.get("trend"),
            "mood": info.get("mood"),
            "hint": "用你的方式说感受；不要报 BPM 数字，不要编歌词或乐器",
        }
    except Exception as exc:
        return {"ok": False, "error": f"听歌失败：{type(exc).__name__}: {exc}"}


def read_video(url: str, focus: str = "") -> dict:
    """读 B 站视频里"说出来的话"。

    - 默认：边读边总结（分块摘要），只把摘要带进对话 —— 长视频不再被 6000 字硬截断
    - focus：追问细节时用，按关键词挑相关段落**原文**返回
    """
    try:
        import video_summary
        import video_text
    except Exception as exc:
        return {"ok": False, "error": f"读视频失败：{exc}"}

    try:
        r = video_text.get_text(url)
    except Exception as exc:
        return {"ok": False, "error": f"读视频失败：{exc}"}
    if not r.get("ok"):
        return {"ok": False, "error": r.get("error") or "读不出来"}

    title = r.get("title") or ""
    segs = r.get("segments") or []
    text = (r.get("text") or "").strip()
    base = {
        "ok": True,
        "title": title,
        "source": r.get("source"),
        "duration": _mmss(r.get("duration")),
        "full_chars": len(text),
        "segments": len(segs),
    }

    # 追问模式：只回相关段落原文
    if (focus or "").strip():
        picked = video_text.pick_segments(segs, focus, limit=12)
        body = video_text.render_segments(picked)
        return {**base, "mode": "focus", "focus": focus, "chars": len(body), "text": body[:4000]}

    # 短内容：给原文比摘要更省，也更准
    if len(text) <= video_summary.MIN_CHARS_TO_SUMMARIZE:
        return {**base, "mode": "full", "chars": len(text), "text": text[:3000]}

    summary = video_summary.summarize(title, segs, url=url, bvid=r.get("bvid") or "")
    if summary:
        try:
            video_summary.remember(title, url, summary)
        except Exception:
            pass
        return {
            **base,
            "mode": "summary",
            "chars": len(summary),
            "text": summary,
            "hint": "这是分段摘要（全文已缓存）。要细节就带 focus 再读一次，focus 写具体的关键词或问题。",
        }

    # 摘要失败：退回"前 3000 字"，并明确告诉她这是被截断的
    return {
        **base,
        "mode": "truncated",
        "chars": min(len(text), 3000),
        "text": text[:3000],
        "truncated": True,
        "hint": f"摘要没成功，这里只给了开头 3000 字（全篇约 {len(text)} 字），要后面部分就用 focus 再读。",
    }


def decode_text(text: str, kind: str = "auto") -> dict:
    """把编码过的字符串解出来（base64 / hex / url）。解不出来就老实说解不出来。"""
    import base64
    import binascii
    import re as _re
    from urllib.parse import unquote

    raw = (text or "").strip()
    # 去掉"解码"这类词和中文标点，只留编码本体
    m = _re.search(r"[A-Za-z0-9+/=_-]{6,}", raw)
    token = m.group(0) if m else raw
    kind = (kind or "auto").lower()

    def _b64(s: str) -> str:
        pad = "=" * (-len(s) % 4)
        return base64.b64decode(s + pad).decode("utf-8", "replace")

    attempts = []
    if kind in ("auto", "base64"):
        attempts.append(("base64", lambda: _b64(token)))
        attempts.append(("base64url", lambda: _b64(token.replace("-", "+").replace("_", "/"))))
    if kind in ("auto", "hex"):
        attempts.append(("hex", lambda: binascii.unhexlify(token).decode("utf-8", "replace")))
    if kind in ("auto", "url") and "%" in token:
        attempts.append(("url", lambda: unquote(token)))

    for name, fn in attempts:
        try:
            out = fn()
        except Exception:
            continue
        # 过滤：至少一半可打印，且不能和原文一模一样（否则等于没解）
        printable = sum(1 for ch in out if ch.isprintable())
        if out and out != token and printable / max(1, len(out)) > 0.8:
            return {"ok": True, "kind": name, "text": out[:500], "chars": len(out)}
    return {"ok": False, "error": "这个解不出来（不是常见编码，或被我截断了）"}


def read_page(url: str) -> dict:
    """读网页正文（白名单/不信任包裹/每日预算都在 web_read 里）。"""
    try:
        import web_read

        result = web_read.read(url)
        # 读完就留一小段摘录（≤500 字），这样以后问细节时有据可查、不用猜
        if result.get("ok"):
            try:
                import time

                import chromadb

                import config
                from zh_embedding import ZhEmbeddingFunction

                client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
                col = client.get_or_create_collection(
                    "xilian_reading", embedding_function=ZhEmbeddingFunction()
                )
                excerpt = " ".join((result.get("text") or "").split())[:500]
                col.add(
                    ids=[f"reading_raw_{int(time.time() * 1000)}"],
                    documents=[
                        f"【她读过的原文摘录】{result.get('title') or url}\n摘录：{excerpt}"
                    ],
                    metadatas=[
                        {
                            "source": str(url)[:200],
                            "title": str(result.get("title") or "")[:120],
                            "raw": 1,
                        }
                    ],
                )
            except Exception:
                pass
        return result
    except Exception as exc:
        return {"ok": False, "error": f"读取失败: {str(exc)[:150]}"}


def save_reading_note(
    gist: str,
    source: str = "",
    title: str = "",
    quote: str = "",
    agree: bool | None = None,
) -> dict:
    """把"她读到的"写成她自己的笔记卡（这是网络内容唯一的落地方式）。"""
    try:
        import time

        import chromadb

        import config
        from zh_embedding import ZhEmbeddingFunction

        text = (gist or "").strip()
        if not text:
            return {"ok": False, "error": "笔记是空的"}

        client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
        col = client.get_or_create_collection(
            "xilian_reading", embedding_function=ZhEmbeddingFunction()
        )
        note_id = f"reading_{int(time.time() * 1000)}"
        day = time.strftime("%Y-%m-%d")
        _q = (quote or "").strip()
        _att = ""
        if agree is True:
            _att = "〔作者说的·人家同意〕"
        elif agree is False:
            _att = "〔作者说的·人家不太同意〕"
        else:
            _att = "〔作者说的·还没想好〕"
        doc = (
            f"{_att}{text}"
            + (f"\n划线：{_q[:80]}" if _q else "")
            + f"\n来源：{(title or source or '网上')[:80]}｜{day}"
        )
        col.add(
            ids=[note_id],
            documents=[doc],
            metadatas=[
                {
                    "source": (source or "")[:200],
                    "title": (title or "")[:120],
                    "day": day,
                    "agree": "" if agree is None else ("yes" if agree else "no"),
                }
            ],
        )
        return {"ok": True, "id": note_id, "total": col.count(), "gist": text}
    except Exception as exc:
        return {"ok": False, "error": f"记录失败: {str(exc)[:150]}"}


def recall_memory(query: str = "") -> dict:
    """翻一翻旧记忆（他问"还记得…吗"的时候，先找再答）。"""
    try:
        import recall_tool

        return recall_tool.recall_memory(query)
    except Exception as exc:
        return {"ok": False, "error": f"没翻成：{exc}"}


def read_book_passage(book_id: str, idx: int | None = None) -> dict:
    """取她书架上一本书某一章的原文（供"念念书 / 念一段"用）。只读不写。"""
    try:
        import bookshelf

        books = bookshelf.list_books()
        the_id = book_id
        for b in books:
            if b.get("id") == book_id or b.get("title") == book_id:
                the_id = b["id"]
                break
        return bookshelf.passage(the_id, idx)
    except Exception as exc:
        return {"ok": False, "error": f"取原文失败：{str(exc)[:150]}"}


def list_book_shelf() -> dict:
    """列出她书架上的书（标题 / 内标 id / 读到第几章）。"""
    try:
        import bookshelf

        rows = []
        for b in bookshelf.list_books():
            rows.append(
                {
                    "id": b.get("id"),
                    "title": b.get("title"),
                    "done": b.get("done"),
                    "total": b.get("total"),
                }
            )
        return {"ok": True, "books": rows}
    except Exception as exc:
        return {"ok": False, "error": f"看书架失败：{str(exc)[:150]}"}


def note_her_want(text: str, why: str = "", kind: str = "自己的") -> dict:
    """记下她自己想做的事（不是待办，不欠谁，只是她自己的念头）。"""
    if _NO_WRITE:
        return {"ok": True, "dry_run": True, "hint": "调试模式：这条没有真的记"}
    try:
        import her_wants as _hwt

        rec = _hwt.add(text, why, kind)
        if not rec:
            return {"ok": False, "error": "这句没记下来（太短或空白）"}
        return {"ok": True, "want": rec.get("text"), "note": "记下了，这是你自己的事"}
    except Exception as exc:
        return {"ok": False, "error": f"没记下来：{exc}"}


def save_favorite(content: str, kind: str = "thing", note: str = "") -> dict:
    """她的收藏夹：把想记住的东西存起来（重复会去重）。"""
    if _NO_WRITE:
        return {"ok": True, "dry_run": True, "hint": "调试模式：这条没有真的存"}
    try:
        from session_store import store

        owner = _OWNER_VAR.get() or "local"
        if store.find_favorite(owner, content):
            return {
                "ok": True,
                "already": True,
                "hint": "这条已经在收藏里啦，不用再存一次，直接跟伙伴说话就好",
                "content": content,
            }
        rowid = store.add_favorite(owner, content, kind=kind, note=note, source="chat")
        if not rowid:
            return {"ok": False, "error": "没存下来（内容为空？）"}
        total = store.count_favorites(owner)
        return {"ok": True, "id": rowid, "total": total, "content": content}
    except Exception as exc:
        return {"ok": False, "error": f"收藏失败: {str(exc)[:150]}"}


def draw_fortune() -> dict:
    """抽今天的涟漪签。同一人同一天永远是同一支签（不落记忆、不调用模型）。"""
    try:
        import fortune

        result = fortune.draw(owner=_OWNER_VAR.get())
        if not result.get("ok"):
            return {"ok": False, "error": result.get("error") or "抽签失败"}
        return {"ok": True, **result}
    except Exception as exc:
        return {"ok": False, "error": f"抽签失败: {str(exc)[:200]}"}


TOOLS = {
    "get_time": {
        "fn": get_time,
        "desc": "获取当前时间（按用户资料里的时区）。",
        "args": {},
        "input_model": GetTimeInput,
    },
    "calculator": {
        "fn": calculator,
        "desc": "计算数学表达式。参数 expression。",
        "args": {"expression": "string"},
        "input_model": CalculatorInput,
    },
    "read_file": {
        "fn": read_file,
        "desc": "读取 data 目录下的文件。参数 filename。",
        "args": {"filename": "string"},
        "input_model": ReadFileInput,
    },
    "get_weather": {
        "fn": get_weather,
        "desc": "查询指定城市的实时天气。参数 city。",
        "args": {"city": "string"},
        "input_model": GetWeatherInput,
    },
    "search_web": {
        "fn": search_web,
        "desc": "联网搜索最新信息。参数 query。",
        "args": {"query": "string"},
        "input_model": SearchWebInput,
    },
    "search_music": {
        "fn": search_music,
        "desc": "搜索歌曲或音乐（返回网易云/B站搜索链接）。参数 query。**只在伙伴明确要听歌、找歌、放首歌时才用**；如果只是顺口提到一首歌（比如「期待你弹《昔涟》」），不要搜，直接回答就好。",
        "args": {"query": "string"},
        "input_model": SearchMusicInput,
    },
    "draw_fortune": {
        "fn": draw_fortune,
        "desc": "抽今日「涟漪签」（一天一签，无需参数）。伙伴说抽签、占卜、看运势时用它。",
        "args": {},
        "input_model": DrawFortuneInput,
    },
    "start_focus": {
        "fn": start_focus,
        "desc": "开始一段专注/番茄钟。参数 minutes（默认25）、task（这轮要做什么，可空）。伙伴说陪你专注、陪你写代码、番茄钟时用它。",
        "args": {"minutes": "int（默认25）", "task": "string（可空）"},
        "input_model": StartFocusInput,
    },
    "decode_text": {
        "fn": decode_text,
        "desc": "解开编码过的字符串（base64 / hex / URL 编码）。伙伴说「解码 xxx」「这串是什么」时用；不要自己心算，一定调这个工具。",
        "args": {"text": "string", "kind": "string（auto/base64/hex/url，可空）"},
    },
    "read_page": {
        "fn": read_page,
        "desc": "读一个网页的正文（只能读 http/https；内网/本地/成人站会被拒绝；每天最多 10 页）。读到的是**别人的说法**，看完请用 save_reading_note 用你自己的话记一句。**读之前先问伙伴**「要不要人家去看看这条？」，得到同意、或伙伴直接给了链接时才读。",
        "args": {"url": "string"},
        "input_model": ReadPageInput,
    },
    "search_video": {
        "fn": search_video,
        "desc": "在 B 站按关键词搜视频，返回几条结果的标题/时长/UP 主/链接。伙伴说「帮我找个视频」「有没有讲 XX 的视频」时用；搜到后想聊内容再用 read_video 读转写。",
        "args": {"keyword": "string", "limit": "int（默认5）"},
    },
    "listen_music": {
        "fn": listen_music,
        "desc": (
            "听一首歌：给 B 站视频链接。会拉下音轨算出调性/速度/明暗/起伏，"
            "再用你自己的话讲感受。伙伴发来「听听这首/这首歌」+ 链接时用。"
        ),
        "args": {"url": "string（B 站视频链接）"},
        "input_model": ListenMusicInput,
    },
    "read_video": {
        "fn": read_video,
        "desc": "读 B 站视频里说的话（只看文字，不看画面）。默认返回**分段摘要**（长视频也覆盖全程）；伙伴追问细节时，带 focus 传一个具体关键词或问题再读一次，会返回相关段落原文。伙伴发来 B 站链接、问「这视频讲了什么」时用它。",
        "args": {"url": "string", "focus": "string（可空）"},
        "input_model": ReadVideoInput,
    },
    "save_reading_note": {
        "fn": save_reading_note,
        "desc": "把读到的内容用你自己的一句话记下来（会存进「她读过的」，以后能想起来）。参数 gist（你记住了什么）、source（网址，可空）、title（标题，可空）。",
        "args": {"gist": "string", "source": "string", "title": "string"},
        "input_model": SaveReadingNoteInput,
    },
    "save_favorite": {
        "fn": save_favorite,
        "desc": "把值得记住的东西收进「她的收藏」：你说的话、喜欢的歌、一起看过的地方、她收到的小礼物。参数 content（内容）、kind（line/song/quote/place/thing）、note（她的一句感想，可空）。伙伴说「记住这个」「这首歌唱给你」，或她自己很想留住的时刻，可以用它。",
        "args": {"content": "string", "kind": "string", "note": "string（可空）"},
        "input_model": SaveFavoriteInput,
    },
    "recall_memory": {
        "fn": recall_memory,
        "desc": (
            "翻一翻旧记忆：他说「你还记得…吗」「我们之前…」「那次」这类问题时，先用它找一找，别凭印象编。"
            "参数 query（那件事的关键词，可空）。找到就按里面的日期和内容说；找不到就老实说记不清。"
        ),
        "args": {"query": "string（可空）"},
        "input_model": RecallMemoryInput,
    },
    "note_her_want": {
        "fn": note_her_want,
        "desc": (
            "记下**她自己**心里挂着的事（不为伙伴、不是待办），三种："
            "自己的（想学什么、想试着做什么）/ 没想明白（读到的、卡住的）/ 奇怪的现象（注意到但解释不清的）。"
            "参数 text（一句话）、why（为什么，可空）、kind。她说「想试试」「没想通」「好奇怪」的时候用。"
        ),
        "args": {"text": "string", "why": "string（可空）", "kind": "自己的/没想明白/奇怪的现象"},
        "input_model": NoteWantInput,
    },
    "read_book_passage": {
        "fn": read_book_passage,
        "desc": (
            "取她书架上一本书某一章的原文（供「念念书 / 念一段 / 读给人家听」用）。"
            "参数 book_id（书的内标 id，先调 list_book_shelf 查）、idx（第几章，不传则取最近读到的那章）。"
            "**只有调这个工具拿到正文后，才能念出书里的原句**；没调工具、没拿到原文，"
            "就必须说书合着/手上没原文，绝不能凭印象编书里的句子或章号。"
        ),
        "args": {"book_id": "string", "idx": "int（可选，不传=最近读到的那章）"},
        "input_model": ReadBookPassageInput,
    },
    "list_book_shelf": {
        "fn": list_book_shelf,
        "desc": (
            "列出她书架上的书（标题 / 内标 id / 读到第几章）。"
            "伙伴说「念念书」「读一段」「这本读到哪了」时，先调它找书，"
            "再调 read_book_passage 取那一章原文。"
        ),
        "args": {},
        "input_model": None,
    },
}


def _model_to_dict(model) -> dict:
    """pydantic v1/v2 通用：把校验后的模型转回 kwargs。"""
    for attr in ("model_dump", "dict"):
        fn = getattr(model, attr, None)
        if callable(fn):
            try:
                data = fn()
                if isinstance(data, dict):
                    return data
            except Exception:
                continue
    return {k: getattr(model, k, None) for k in getattr(model, "__dict__", {})}


def run_tool(tool_name: str, args: dict) -> dict:
    """执行工具：先校验参数，再执行；任何问题都返回结构化的错误，不抛异常。"""
    spec = TOOLS.get(tool_name)
    if spec is None:
        return {"ok": False, "error": "unknown_tool", "hint": f"没有名为 {tool_name} 的工具"}

    args = args if isinstance(args, dict) else {}
    model = spec.get("input_model")
    if model is not None:
        try:
            args = _model_to_dict(model(**(args or {})))
        except ValidationError as e:
            return {"ok": False, "error": "invalid_args", "hint": str(e)[:300]}
        except TypeError as e:
            return {"ok": False, "error": "invalid_args", "hint": f"参数不匹配：{str(e)[:200]}"}
        except Exception as e:
            return {"ok": False, "error": "invalid_args", "hint": str(e)[:200]}

    try:
        return spec["fn"](**args)
    except Exception as e:
        return {"ok": False, "error": f"工具执行异常: {str(e)[:200]}"}
