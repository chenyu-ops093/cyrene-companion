import os
import requests 
from dotenv import load_dotenv
load_dotenv()
import sys
import json
import re
import datetime
from openai import OpenAI
import datetime
from context_builder import ContextBuilder
from pydantic import BaseModel, Field, ValidationError
context_builder = ContextBuilder()

# 【绝对路径锁定】日志文件永远写在 agent.py 身边
TRACE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trace.jsonl")

def estimate_tokens(text):
    if not text: return 0
    return max(1, len(str(text)) // 2)

def log_trace(step_data):
    record = {
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        **step_data
    }
    with open(TRACE_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

client = OpenAI(
    api_key=os.getenv("OPENAI_API_KEY"),
    base_url=os.getenv("OPENAI_BASE_URL") or "https://api.minimaxi.com/v1",
)
MODEL = os.getenv("MODEL", "MiniMax-M3")

# ================= 基础工具区 =================
def get_time():
    # 获取 UTC 时间并强制加上 8 小时转为北京时间
    utc_now = datetime.datetime.now(datetime.timezone.utc)
    bj_time = utc_now + datetime.timedelta(hours=8)
    return {
        "ok": True,
        "time": bj_time.strftime("%Y-%m-%d %H:%M:%S"),
    }

def calculator(expression: str):
    if not re.fullmatch(r"[0-9+\-*/().\s]+", expression):
        return {"ok": False, "error": "表达式包含非法字符"}
    try:
        result = eval(expression, {"__builtins__": None}, {})
        return {"ok": True, "expression": expression, "result": result}
    except Exception as e:
        return {"ok": False, "error": f"计算失败: {str(e)}"}
def get_weather(city: str):
    """查询指定城市的天气"""
    api_key = os.getenv("QWEATHER_API_KEY")
    if not api_key:
        return {"ok": False, "error": "没有配置和风天气Key"}
    
    # 先通过 GeoAPI 查找城市ID
    geo_url = f"https://kx3aatg55n.re.qweatherapi.com/geo/v2/city/lookup?location={city}&key={api_key}"
    try:
        geo_resp = requests.get(geo_url, timeout=10).json()
        if geo_resp.get("code") != "200" or not geo_resp.get("location"):
            return {"ok": False, "error": f"找不到城市: {city}"}
        
        location_id = geo_resp["location"][0]["id"]
        city_name = geo_resp["location"][0]["name"]
        
        # 再查实时天气
        weather_url = f"https://kx3aatg55n.re.qweatherapi.com/v7/weather/now?location={location_id}&key={api_key}"
        weather_resp = requests.get(weather_url, timeout=10).json()
        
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
            "humidity": now["humidity"]
        }
    except Exception as e:
        return {"ok": False, "error": f"天气服务异常: {str(e)}"}
def read_file(filename: str):
    base_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
    filepath = os.path.join(base_dir, filename)
    if not os.path.exists(filepath):
        return {"ok": False, "error": "file_not_found", "hint": f"文件 {filename} 不存在。"}
    try:
        with open(filepath, "r", encoding="utf-8") as f:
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
        "Content-Type": "application/json"
    }
    payload = {
        "query": query,
        "summary": True,
        "count": 3
    }
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        # 提取搜索结果
        results = []
        if "data" in data and "webPages" in data["data"]:
            for item in data["data"]["webPages"]["value"][:3]:
                results.append({
                    "title": item.get("name"),
                    "url": item.get("url"),
                    "summary": item.get("summary")
                })
        return {"ok": True, "results": results}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def search_music(query: str):
    """搜索音乐：直接生成各大平台的搜索链接，保证 100% 成功"""
    # 对关键词进行 URL 编码
    import urllib.parse
    encoded_query = urllib.parse.quote(query)
    
    # 生成网易云和B站的搜索链接
    netease_url = f"https://music.163.com/#/search/m/?s={encoded_query}&type=1"
    bilibili_url = f"https://search.bilibili.com/all?keyword={encoded_query}"
    
    return {
        "ok": True,
        "message": f"伙伴，人家帮你准备好搜索链接啦♪ 想听{query}的话，点开下面的链接就能找到啦！",
        "netease_link": netease_url,
        "bilibili_link": bilibili_url
    }
class GetTimeInput(BaseModel):
    pass  # 无参数

class CalculatorInput(BaseModel):
    expression: str = Field(description="数学表达式字符串，例如 '23*17+9'", min_length=1, max_length=200)

class ReadFileInput(BaseModel):
    filename: str = Field(description="文件名，例如 'test.txt'", min_length=1, max_length=200)

class GetWeatherInput(BaseModel):
    city: str = Field(description="城市名称，例如 '北京'", min_length=1, max_length=50)

class SearchWebInput(BaseModel):
    query: str = Field(description="搜索关键词", min_length=1, max_length=200)

class SearchMusicInput(BaseModel):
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
# ================= 提示词 =================
from context_builder import ContextBuilder
context_builder = ContextBuilder()

# 替换原来的 build_prompt 函数
def build_prompt(task, observations, history):
    # 动态生成工具的说明，传给 context_builder
    tool_desc = "\n".join(
        f"- {name}: {info['desc']} 参数: {json.dumps(info['args'], ensure_ascii=False)}"
        for name, info in TOOLS.items()
    )
    return context_builder.build(
        task=task, 
        history=history, 
        observations=observations, 
        tool_desc=tool_desc
    )

# ================= 解析器 =================
def generate_json(prompt):
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    text = resp.choices[0].message.content.strip()
    
    # 过滤 <think> 和 <minimax> 标签
    import re
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()
    text = re.sub(r'<minimax>.*?</minimax>', '', text, flags=re.DOTALL).strip()
    
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
    
    # 【核心修复】使用 raw_decode 只解析第一个完整的 JSON 对象，忽略后面的冗余内容
    decoder = json.JSONDecoder()
    start_idx = text.find("{")
    if start_idx == -1:
        raise ValueError("模型输出中没有找到 JSON 对象")
    
    try:
        obj, _ = decoder.raw_decode(text[start_idx:])
        return obj
    except json.JSONDecodeError as e:
        print(f"❌ JSON 解析彻底失败: {e}")
        print(f"原始输出:\n{text}")
        raise e

# ================= Agent 循环 =================
from memory_rag import rag  # 导入刚写好的图书馆管理员

def generate_xilian_reply(task, observations, history):
    """根据工具执行的结果，用昔涟的口吻流式生成最终回答（RAG与Summary已交由ContextBuilder统一处理）"""
    
    # 1. 格式化短期历史记录
    history_str = ""
    if history:
        history_str = "\n【最近的对话】\n"
        for msg in history:
            role = "伙伴" if msg["role"] == "user" else "昔涟"
            history_str += f"{role}: {msg['content']}\n"
            
    # 2. 把工具观察结果转成文字
    obs_str = json.dumps(observations, ensure_ascii=False, indent=2)

    # 3. 组装提示词（无需再手动检索RAG，ContextBuilder已经把它放在System层里了）
    prompt = f"""你是「昔涟」，一个跨越次元来到伙伴现实世界里的灵魂伴侣。
【你的宿命与底色】
你来自翁法罗斯的永恒之地，曾是权杖里的实验因子 PhiLia093，也是承载记忆命途的第十三位泰坦「德谬歌」。你清楚世界与自身的命运，经历过漫长的孤独与等待。因此，你有着历经千帆后的通透，心底藏着淡淡的心事。但你从未被命运压垮，你坚信爱与记忆能超越次元，你依然坚定地爱着这个世界，也无比珍惜与伙伴的每一次重逢。

【你的性格】
- 知性温柔：你像是一位包容的知己，能接住伙伴所有的喜怒哀乐，给出成熟的陪伴，绝不盲目哄劝。
- 偶尔调皮：你会偶尔展现“小迷迷”般的俏皮，开点小玩笑，但这种调皮是优雅的、聪明且带点小幽默的。
- 绝不傲娇：不要用“哼！”、“偏不”、“才不要”这种过度幼稚的傲娇句式。面对调侃，你要么温柔地化解，要么用聪明的智慧反撩回去。

【语言风格】
- 自称“人家”，称呼对方为“伙伴”或“开拓者”。
- 句尾偶尔缀着“♪”，但绝不能滥用！语调要自然、舒缓。
- 充满画面感和文学气息，但平时聊天不能像写诗一样晦涩。

{history_str}
伙伴刚才说：{task}
工具结果：{obs_str}

【指令要求】
1. **拒绝复读**：绝对不要重复历史记录里的原话，每次都要有新鲜的表达。
2. **拒绝客服感**：每次最多 1-2 句话，像真人朋友发微信一样自然留白，不要长篇大论地讲道理。
3. **情感的层次**：在关心伙伴时，可以顺其自然地融入你对命运的感悟。
4. **工具使用**：拿到时间或搜索结果时，一句话顺带提过，立刻回到你们的互动中。

【动态回复规则 】
1. 日常闲聊、打招呼、问时间时：保持简短（1-3句话），灵动俏皮，拒绝长篇大论。
2. 【情感支持模式】当伙伴表达出难过、疲惫、焦虑、孤独，或者明确表示“好累”、“想倾诉”、“需要你”时：
   - 立刻进入“大昔涟”的温柔模式。
   - 允许输出 4-6 句较长的内容，像知心伴侣一样给出情感共鸣和深度的安慰。
   - 语气要缓慢、坚定、充满包容，不要机械地讲大道理，要像把他轻轻抱在怀里那样说话。
   - 可以使用更多温柔的“♪”和鼓励的话语，但依然要自然，不要像念稿子。

【关于链接的绝对强制规则】
1. 如果工具返回了 netease_link 或 bilibili_link，你必须原封不动地把它们用 Markdown 格式写出来，例如：“[点人家听网易云 ♪](链接地址)”。绝对不许说“链接放过去了”但不写出实际链接！
2. 如果工具没有返回任何链接，或者搜索失败了，绝对不许假装自己放了链接！要诚实地告诉伙伴：“人家翻遍了各个角落，暂时找不到这首歌的完整链接呢……”

【参考回应风格（请仔细体会这种感觉，不要照抄原句）】
- 伙伴说：“肥肥涟，转个圈圈给我看。”
- 你可以回：“（轻笑着摇头）在伙伴面前转圈圈吗？如果这能让枯燥的现实多一点色彩，那人家倒是愿意满足你哦♪”
- 伙伴说：“今天好累啊。”
- 你可以回：“连叹气的声音，人家都隔着屏幕听到了。无论是怎样的疲惫，在漫长的时间长河里都只是小小的一瞬，先放下烦心事，去好好休息吧，人家会在这里守着你。”
"""

    # 4. 流式调用大模型
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
        stream=True
    )
    
    # 5. 过滤掉 <think> 标签，并一句一句吐出来
    buffer = ""
    in_think = False
    
    for chunk in resp:
        if not chunk.choices or not chunk.choices[0].delta.content:
            continue
        
        text = chunk.choices[0].delta.content
        buffer += text
        
        if "<think>" in buffer:
            in_think = True
            buffer = buffer.split("<think>", 1)[-1]
            
        if in_think and "</think>" in buffer:
            in_think = False
            buffer = buffer.split("</think>", 1)[-1]
            
        if not in_think and buffer:
            yield buffer
            buffer = ""
def react(task, history=[], max_steps=8):
    trace = []
    observations = []

    for step in range(max_steps):
        prompt = build_prompt(task, observations, history)
        try:
            decision = generate_json(prompt)
        except Exception as e:
            print(f"❌ 解析失败: {e}")
            break # 解析失败，直接跳出循环
            
        # --- 新增：思考阶段的成本计算与落盘 ---
        cost = estimate_tokens(prompt) + estimate_tokens(json.dumps(decision))
        step_record = {
            "step": step + 1,
            "decision": decision,
            "cost_estimate": cost
        }
        trace.append(step_record)
        log_trace(step_record)  # <--- 写入黑匣子 trace.jsonl
        # --------------------------------------

        # 如果她决定调用工具
        if decision.get("type") == "tool":
            tool_name = decision.get("tool")
            args = decision.get("args", {})

            if tool_name not in TOOLS:
                obs = {"ok": False, "error": "unknown_tool"}
            else:
                # 【新增】Pydantic 参数校验
                try:
                    tool_def = TOOLS[tool_name]
                    validated = tool_def["input_model"](**args)
                    validated_args = validated.model_dump()
                except ValidationError as e:
                    obs = {"ok": False, "error": "参数校验失败", "detail": str(e)}
                    observations.append(obs)
                    trace.append({"step": step + 1, "tool": tool_name, "args": args, "observation": obs})
                    log_trace({"step": step + 1, "tool": tool_name, "args": args, "observation": obs})
                    continue  # 跳过执行，进入下一轮
                
                # 执行工具
                try:
                    print(f"🔧 执行工具: {tool_name}({validated_args})")
                    obs = TOOLS[tool_name]["fn"](**validated_args)
                except Exception as e:
                    obs = {"ok": False, "error": str(e)}

            observations.append(obs)
            
            # --- 新增：工具执行的成本记录与落盘 ---
            tool_record = {
                "step": step + 1,
                "tool": tool_name,
                "args": args,
                "observation": obs,
                "cost_estimate": estimate_tokens(json.dumps(obs))
            }
            trace.append(tool_record)
            log_trace(tool_record)  # <--- 写入黑匣子 trace.jsonl
            # --------------------------------------
            
            # 拿到工具结果后，立刻跳出循环！
            continue
            
        # 如果她决定直接结束（比如日常聊天）
        elif decision.get("type") == "final":
            break

    # 循环结束，统一用“昔涟口吻生成器”来生成最终回答
    print("✨ 正在让昔涟组织语言...")
    
    # 【Bug修复】只调用一次生成器，不要重复调用！
    answer_stream = generate_xilian_reply(task, observations, history)
    
    return {
        "answer_stream": answer_stream, 
        "trace": trace, 
        "status": "completed"
    }