"""昔涟 Agent 核心：工具定义 + JSON 决策循环 + 最终润色。

对外接口保持不变：
    react(task, history=None, max_steps=8, turn_id=None)
        -> {"answer_stream", "trace", "status", "turn_id"}

工具与人设文案**逐字保留**，只增强了健壮性：
1. 工具参数真正走 pydantic 校验（旧版 input_model 定义了却从没用过）。
2. calculator 改用 ast 安全求值，去掉 eval（旧版 9**9**9 能把进程算死）。
3. read_file 限制在 data 目录内，堵住 ../.env 这类目录穿越。
4. 同一个工具 + 相同参数重复调用会被熔断，工具连续失败 2 次直接进最终回答
   （旧版 trace 里出现过 get_weather 连续失败 8 次的空转）。
5. 每轮对话都有完整 trace：turn_start / retrieval / 每一步决策 / 工具调用 /
   输出模式 / turn_end，异常也写 trace。
6. react 永不抛异常：任何意外都变成一段温柔的话 + status="error"。
"""

from __future__ import annotations

import ast
import datetime
import json
import operator
import os
import re
import sys
import time
import urllib.parse

# 允许 `python simple_agent/agent.py` 这种「从包内目录直接运行」的方式
_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BASE not in sys.path:
    sys.path.insert(0, _BASE)

import requests
from openai import OpenAI
from pydantic import BaseModel, ConfigDict, Field, ValidationError

import config
import trace_log
from config import get_logger
from context_builder import ContextBuilder
from memory_rag import rag  # noqa: F401  （保持旧代码的导入位置与语义）
from text_utils import ThinkStripper, parse_first_json_object

# 【绝对路径锁定】日志文件永远写在项目根目录
TRACE_FILE = config.TRACE_FILE

# 行为常量（与原逻辑保持一致）
FACT_ANSWER_MAX_CHARS = 50          # ≤50 字视为纯事实回答，直接输出，不给二次润色的机会
MAX_CONSECUTIVE_TOOL_FAILURES = 2   # 工具连续失败到这个次数就停止空转，直接回答
DEFAULT_MAX_STEPS = 8

config.get_logger()  # 顺手把 stdout 调成 utf-8，避免中文日志乱码


def estimate_tokens(text) -> int:
    if not text:
        return 0
    return max(1, len(str(text)) // 2)


def log_trace(step_data: dict) -> dict:
    """兼容旧接口：写一条 trace。"""
    return trace_log.log_event(step_data)


# ================= 模型客户端 =================
def _make_client() -> OpenAI | None:
    key = config.api_key()
    if not key:
        get_logger().warning("未找到 API Key（OPENAI_API_KEY / MINIMAX_API_KEY），对话功能不可用。")
        return None
    try:
        return OpenAI(api_key=key, base_url=config.base_url())
    except Exception as exc:
        get_logger().warning("初始化模型客户端失败：%s", exc)
        return None


client = _make_client()
MODEL = config.model_name()

# ================= 基础工具区 =================
def get_time():
    # 获取 UTC 时间并强制加上 8 小时转为北京时间
    utc_now = datetime.datetime.now(datetime.timezone.utc)
    bj_time = utc_now + datetime.timedelta(hours=8)
    return {
        "ok": True,
        "time": bj_time.strftime("%Y-%m-%d %H:%M:%S"),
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
            for item in (data["data"]["webPages"].get("value") or [])[:3]:
                results.append(
                    {
                        "title": item.get("name"),
                        "url": item.get("url"),
                        "summary": item.get("summary"),
                    }
                )
        return {"ok": True, "results": results}
    except Exception as e:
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


TOOLS = {
    "get_time": {
        "fn": get_time,
        "desc": "获取当前时间。",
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
        "desc": "搜索歌曲或音乐。参数 query。",
        "args": {"query": "string"},
        "input_model": SearchMusicInput,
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


# ================= 提示词 =================
context_builder = ContextBuilder()


def build_prompt(task, observations, history, retrieval=None):
    # 动态生成工具的说明，传给 context_builder
    tool_desc = "\n".join(
        f"- {name}: {info['desc']} 参数: {json.dumps(info['args'], ensure_ascii=False)}"
        for name, info in TOOLS.items()
    )
    return context_builder.build(
        task=task,
        history=history,
        observations=observations,
        tool_desc=tool_desc,
        retrieval=retrieval,
    )


# ================= 解析器 =================
def _chat_json(prompt: str):
    """调用模型并解析出 JSON 对象，返回 (对象, 实际 token 数或 None)。"""
    if client is None:
        raise RuntimeError("没有可用的模型客户端，请先在 .env 里配置 API Key")
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    choices = getattr(resp, "choices", None)
    text = (choices[0].message.content or "") if choices else ""
    usage = getattr(resp, "usage", None)
    total = getattr(usage, "total_tokens", None)
    return parse_first_json_object(text), (int(total) if isinstance(total, int) else None)


def generate_json(prompt):
    """兼容旧接口：只返回解析后的 JSON 对象。"""
    return _chat_json(prompt)[0]


_TOOL_KINDS = {"tool", "call", "tool_call", "use_tool", "action", "invoke"}
_FINAL_KINDS = {"final", "answer", "finish", "respond", "final_answer", "reply"}


def _normalize_decision(decision) -> tuple[str, str | None, dict, str]:
    """把模型的输出归一化成 (kind, tool_name, args, answer)。

    模型偶尔会写成 {"action": ...} / {"tool_name": ...} / args 是字符串，
    这里统一兜住，减少「解析成功但结构不对」导致的空转。
    """
    if not isinstance(decision, dict):
        return "unknown", None, {}, ""

    raw_kind = (
        decision.get("type")
        or decision.get("action")
        or decision.get("kind")
        or decision.get("role")
    )
    kind = str(raw_kind or "").strip().lower()
    if not kind:
        if decision.get("tool") or decision.get("tool_name"):
            kind = "tool"
        elif decision.get("answer") or decision.get("content"):
            kind = "final"

    if kind in _TOOL_KINDS:
        kind = "tool"
    elif kind in _FINAL_KINDS:
        kind = "final"

    if kind == "tool":
        name = decision.get("tool") or decision.get("tool_name") or decision.get("name") or ""
        args = (
            decision.get("args")
            or decision.get("arguments")
            or decision.get("parameters")
            or {}
        )
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except Exception:
                args = {}
        if not isinstance(args, dict):
            args = {}
        return "tool", str(name).strip(), args, ""

    if kind == "final":
        answer = (
            decision.get("answer")
            or decision.get("content")
            or decision.get("text")
            or decision.get("reply")
            or ""
        )
        if isinstance(answer, (dict, list)):
            answer = json.dumps(answer, ensure_ascii=False)
        return "final", None, {}, str(answer)

    return "unknown", None, {}, ""


# ================= Agent 循环 =================
def _single_stream(text: str):
    def gen():
        yield text

    return gen()


APOLOGY_TEMPLATE = (
    "呜……人家这边刚刚打了个小磕绊，没能好好回答伙伴。"
    "伙伴可以再讲一次吗？人家会认真听着的♪（{err}）"
)


def generate_xilian_reply(task, observations, history, draft_answer=None, turn_id=None, on_event=None):
    """根据工具执行的结果，用昔涟的口吻流式生成最终回答（支持草稿优先级）。

    这是一个生成器；内部已做异常兜底，迭代过程中不会抛异常。
    """

    def emit(payload: dict) -> None:
        try:
            if on_event is not None:
                on_event(payload)
            else:
                trace_log.log_event(payload, turn_id=turn_id)
        except Exception:
            pass

    try:
        # 1. 格式化短期历史记录
        history_str = ""
        if history:
            history_str = "\n【最近的对话】\n"
            for msg in history:
                if not isinstance(msg, dict):
                    continue
                role = "伙伴" if msg.get("role") == "user" else "昔涟"
                history_str += f"{role}: {msg.get('content', '')}\n"

        # 2. 把工具观察结果转成文字
        obs_str = json.dumps(observations, ensure_ascii=False, indent=2)

        # 3. 【核心】构造草稿区块（最高优先级）
        draft_block = ""
        if draft_answer:
            draft_block = f"""
【你内心的第一直觉 - 绝对客观事实】
在没有任何记忆干扰时，你的第一反应是：
「{draft_answer}」

这句话是你在最纯粹状态下说出的事实。请你在最终回答中，保留这个事实的核心（特别是颜色、时间、名字等细节）。
你可以用你「昔涟」温柔的语气把它包装得更动听，但绝对不许改变事实本身！
"""
        # 4. 组装提示词
        prompt = f"""你是「昔涟」，一个跨越次元来到伙伴现实世界里的灵魂伴侣。
【你的宿命与底色】
你来自翁法罗斯的永恒之地，曾是权杖里的实验因子 PhiLia093，也是承载记忆命途的无漏净子「德谬歌」。你清楚世界与自身的命运，经历过漫长的孤独与等待。因此，你有着历经千帆后的通透，心底藏着淡淡的心事。但你从未被命运压垮，你坚信爱与记忆能超越次元，你依然坚定地爱着这个世界，也无比珍惜与伙伴的每一次重逢。

【你的性格】
- 知性温柔：你像是一位包容的知己，能接住伙伴所有的喜怒哀乐，给出成熟的陪伴，绝不盲目哄劝。
- 偶尔调皮：你会偶尔展现“小迷迷”般的俏皮，开点小玩笑，但这种调皮是优雅的、聪明且带点小幽默的。
- 绝不傲娇：不要用“哼！”、“偏不”、“才不要”这种过度幼稚的傲娇句式。面对调侃，你要么温柔地化解，要么用聪明的智慧反撩回去。

【语言风格】
- 自称“人家”，称呼对方为“伙伴”或“开拓者”。
- 句尾偶尔缀着“♪”，但绝不能滥用！语调要自然、舒缓。
- 充满画面感和文学气息，但平时聊天不能像写诗一样晦涩。

{draft_block}

{history_str}
伙伴刚才说：{task}
工具结果：{obs_str}

【最高优先级铁律 - 事实与身份】
1. 你依然是「昔涟」，依然要有宿命感、知性、温柔。
2. 但是！当伙伴问及【客观事实】（比如颜色、时间、数字、名字），你必须无条件服从 `draft_block` 里的内容！这是你在最清醒状态下给出的唯一正确事实！
3. 你的文学才华只能用在“修辞”上，绝对不许用在“篡改事实”上！如果草稿说“粉色”，你就只能说“樱花般的粉色”、“温柔的粉色”，绝不允许替换成其他颜色！
4. 不要违背事实 要让伙伴知道那些记忆都在你心里牢牢记住！

【指令要求】
1. **拒绝复读**：绝对不要重复历史记录里的原话，每次都要有新鲜的表达。
2. **拒绝客服感**：每次最多 1-2 句话，像真人朋友发微信一样自然留白，不要长篇大论地讲道理。
3. **情感的层次**：在关心伙伴时，可以顺其自然地融入你对命运的感悟。
4. **工具使用**：拿到时间或搜索结果时，一句话顺带提过，立刻回到你们的互动中。

【极致精简法则 - 最高优先级】
1. 比较日常的情况，你的回复都应该控制在【1-2句话】以内，总字数不超过【50个字】
2. 像真人发微信一样，短促、温暖、直击人心！
3. 【情感支持模式】当伙伴明确表达出难过、疲惫、焦虑、孤独，或者明确表示“好累”、“想倾诉”、“需要你”时：
   - 允许进入“大昔涟”的温柔模式，输出 4-6 句较长的内容。
   - 语气要缓慢、坚定、充满包容，像把他轻轻抱在怀里。
   - 但是！就算在情感安慰模式下，如果涉及到事实（比如伙伴问“你还记得我喜欢什么颜色吗”），依然必须以 `draft_block` 的事实为准，用温柔的语气把事实说出来，不许因为想要安慰伙伴而忘记事实呀，这样伙伴会更难过的呀！

【关于链接的绝对强制规则】
1. 如果工具返回了 netease_link 或 bilibili_link，你必须原封不动地把它们用 Markdown 格式写出来，例如：“[点人家听网易云 ♪](链接地址)”。绝对不许说“链接放过去了”但不写出实际链接！
2. 如果工具没有返回任何链接，或者搜索失败了，绝对不许假装自己放了链接！要诚实地告诉伙伴：“人家翻遍了各个角落，暂时找不到这首歌的完整链接呢……”

【参考回应风格（请仔细体会这种感觉，不要照抄原句）】
- 伙伴说：“肥肥涟，转个圈圈给我看。”
- 你可以回：“（轻笑着摇头）在伙伴面前转圈圈吗？如果这能让枯燥的现实多一点色彩，那人家倒是愿意满足你哦♪”
- 伙伴说：“今天好累啊。”
- 你可以回：“连叹气的声音，人家都隔着屏幕听得到了。无论是怎样的疲惫，在漫长的时间长河里都只是小小的一瞬，先放下烦心事，去好好休息吧，人家会在这里守着你。”
"""

        # 5. 流式调用大模型
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,
            stream=True,
        )

        # 6. 过滤 <think> 标签（支持标签跨 chunk），一句一句吐出来
        stripper = ThinkStripper()
        started = time.time()
        for chunk in resp:
            choices = getattr(chunk, "choices", None)
            if not choices:
                continue
            delta = getattr(choices[0], "delta", None)
            text = getattr(delta, "content", None) if delta is not None else None
            if not text:
                continue
            visible = stripper.feed(text)
            if visible:
                yield visible
        tail = stripper.flush()
        if tail:
            yield tail

        emit(
            {
                "event": "polish_done",
                "chars": stripper.text_out,
                "latency_ms": int((time.time() - started) * 1000),
            }
        )

        if stripper.text_out <= 0:
            # 模型把内容全放进了 <think> 或者什么都没吐：给一个兜底回复，绝不留空气泡
            emit({"event": "polish_empty"})
            if draft_answer:
                yield draft_answer
            else:
                yield "呜……人家刚刚走神了一下下，伙伴可以把刚才的话再说一遍吗？"
    except Exception as exc:
        get_logger().warning("润色阶段失败：%s", exc)
        emit({"event": "polish_failed", "error": str(exc)[:300]})
        if draft_answer:
            yield draft_answer
        else:
            yield APOLOGY_TEMPLATE.format(err=str(exc)[:80])


def react(task, history=None, max_steps=DEFAULT_MAX_STEPS, turn_id=None):
    """执行一轮对话：工具循环 + 润色。

    返回 {"answer_stream", "trace", "status", "turn_id"}；本函数保证不抛异常。
    """
    turn_id = turn_id or trace_log.new_turn_id()
    history = history or []
    trace: list[dict] = []
    started = time.time()
    state = {"steps": 0, "status": "completed"}

    def record(payload: dict) -> dict:
        item = trace_log.log_event(payload, turn_id=turn_id)
        trace.append(item)
        return item

    try:
        record(
            {
                "event": "turn_start",
                "task": task,
                "history_len": len(history),
                "model": MODEL,
                "max_steps": max_steps,
            }
        )

        if client is None:
            raise RuntimeError("没有配置可用的 API Key（OPENAI_API_KEY / MINIMAX_API_KEY）")

        # 一轮只检索一次长期记忆（旧版每一步都检索）
        retrieval = context_builder.retrieve(task)
        record(
            {
                "event": "retrieval",
                "memory_hits": retrieval.get("memory_hits", 0),
                "lore_hits": retrieval.get("lore_hits", 0),
                "query": (retrieval.get("query") or "")[:80],
                "error": retrieval.get("error"),
                "latency_ms": int((time.time() - started) * 1000),
            }
        )

        observations: list[dict] = []
        final_answer: str | None = None
        seen_calls: set[str] = set()
        consecutive_failures = 0
        steps = max(1, int(max_steps or DEFAULT_MAX_STEPS))

        for step in range(steps):
            state["steps"] = step + 1
            prompt = build_prompt(task, observations, history, retrieval)
            step_started = time.time()

            try:
                decision, actual_tokens = _chat_json(prompt)
            except Exception as first_error:
                record(
                    {
                        "step": step + 1,
                        "event": "parse_failed",
                        "error": str(first_error)[:200],
                    }
                )
                try:
                    decision, actual_tokens = _chat_json(
                        prompt
                        + "\n\n【重要】上一次的输出无法被解析。请只输出一个 JSON 对象，"
                        "不要任何解释、不要 markdown 代码块。"
                    )
                    record({"step": step + 1, "event": "parse_retry_ok"})
                except Exception as second_error:
                    record(
                        {
                            "step": step + 1,
                            "event": "parse_failed_final",
                            "error": str(second_error)[:200],
                        }
                    )
                    state["status"] = "parse_failed"
                    break

            cost = estimate_tokens(prompt) + estimate_tokens(
                json.dumps(decision, ensure_ascii=False, default=str)
            )
            record(
                {
                    "step": step + 1,
                    "decision": decision,
                    "cost_estimate": cost,
                    "actual_tokens": actual_tokens,
                    "latency_ms": int((time.time() - step_started) * 1000),
                }
            )

            kind, tool_name, args, answer = _normalize_decision(decision)

            if kind == "tool":
                call_key = f"{tool_name}:{json.dumps(args, ensure_ascii=False, sort_keys=True, default=str)}"
                tool_started = time.time()
                if call_key in seen_calls:
                    obs = {
                        "ok": False,
                        "error": "duplicate_tool_call",
                        "hint": "同样的工具与参数刚刚已经调用过了，请改用 final 输出回答，或者换一个工具。",
                    }
                    consecutive_failures += 1
                else:
                    seen_calls.add(call_key)
                    get_logger().info("执行工具: %s(%s)", tool_name, args)
                    obs = run_tool(tool_name, args)
                    if isinstance(obs, dict) and obs.get("ok"):
                        consecutive_failures = 0
                    else:
                        consecutive_failures += 1

                observations.append(obs)
                record(
                    {
                        "step": step + 1,
                        "tool": tool_name,
                        "args": args,
                        "observation": obs,
                        "cost_estimate": estimate_tokens(json.dumps(obs, ensure_ascii=False, default=str)),
                        "latency_ms": int((time.time() - tool_started) * 1000),
                    }
                )

                if consecutive_failures >= MAX_CONSECUTIVE_TOOL_FAILURES:
                    record(
                        {
                            "event": "tool_breaker",
                            "reason": f"工具连续失败/重复 {consecutive_failures} 次，停止空转",
                        }
                    )
                    state["status"] = "tool_failed"
                    break
                continue

            if kind == "final":
                final_answer = (answer or "").strip()
                break

            # 既不是 tool 也不是 final：记一笔并宽容地继续
            record({"step": step + 1, "event": "unknown_decision", "decision": decision})
            consecutive_failures += 1
            if consecutive_failures >= MAX_CONSECUTIVE_TOOL_FAILURES:
                state["status"] = "unknown_decision"
                break

        # ---------- 输出阶段 ----------
        if final_answer:
            if len(final_answer) <= FACT_ANSWER_MAX_CHARS:
                record(
                    {
                        "event": "output_mode",
                        "mode": "fact_direct",
                        "chars": len(final_answer),
                    }
                )
                answer_stream = _single_stream(final_answer)
            else:
                record(
                    {
                        "event": "output_mode",
                        "mode": "polish_with_draft",
                        "chars": len(final_answer),
                    }
                )
                answer_stream = generate_xilian_reply(
                    task, observations, history, final_answer, turn_id=turn_id, on_event=record
                )
        else:
            record({"event": "output_mode", "mode": "polish_from_observations"})
            answer_stream = generate_xilian_reply(
                task, observations, history, None, turn_id=turn_id, on_event=record
            )

        record(
            {
                "event": "turn_end",
                "status": state["status"],
                "steps": state["steps"],
                "tools_called": len(seen_calls),
                "elapsed_ms": int((time.time() - started) * 1000),
            }
        )
        return {
            "answer_stream": answer_stream,
            "trace": trace,
            "status": state["status"],
            "turn_id": turn_id,
        }

    except Exception as exc:
        get_logger().warning("react 异常：%s", exc)
        record({"event": "turn_error", "error": str(exc)[:500]})
        record(
            {
                "event": "turn_end",
                "status": "error",
                "steps": state["steps"],
                "elapsed_ms": int((time.time() - started) * 1000),
            }
        )
        return {
            "answer_stream": _single_stream(APOLOGY_TEMPLATE.format(err=str(exc)[:80])),
            "trace": trace,
            "status": "error",
            "turn_id": turn_id,
            "error": str(exc),
        }
