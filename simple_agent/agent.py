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
import contextvars
import datetime
import json
import operator
import os
import re
import sys
import time
import urllib.parse


# 语气卡（style.md）：她"怎么说话"的最高优先级设定，改文件即生效，人设原文不动
_STYLE_CACHE: dict = {"mtime": None, "text": ""}


def _think_extra(think: bool = False) -> dict:
    """只有 MiniMax 需要 extra_body 关思考；换别的模型就返回空，免得不认这个字段。"""
    try:
        import config as _cfg

        url = (_cfg.base_url() or "").lower()
    except Exception:
        url = ""
    # DeepSeek 的思考模式**默认是开的**：不显式关掉，模型会把话全写进
    # reasoning_content，content 为空 → 决策 JSON 解析失败（2026-11-05 踩过）
    if "deepseek" in url:
        return {"thinking": {"type": "enabled" if think else "disabled"}}
    if "minimax" not in url:
        return {}
    return {} if think else {"thinking": {"type": "disabled"}}


def plain_completion(prompt: str, temperature: float = 0.85, max_tokens: int = 1400, image: str = "") -> str:
    """纯写作通道：不做工具决策、不做"1~3 句"的聊天润色，专门写长文（日记/周记/信）。

    聊天那套润色规则会把长文压成两三句，所以长文必须走这里。
    失败返回空字符串，绝不抛异常。
    """
    if client is None:
        return ""
    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=_messages_for(prompt, image),
            temperature=temperature,
            max_tokens=max_tokens,
            # 关掉"思考"：不关的话 2600 token 会被 <think> 吃光，返回空
            extra_body=_think_extra(False),
        )
        choices = getattr(response, "choices", None)
        text = (choices[0].message.content or "") if choices else ""
        try:
            from text_utils import strip_thinking

            return strip_thinking(str(text or "")).strip()
        except Exception:
            return str(text or "").strip()
    except Exception as exc:
        get_logger().warning("纯写作调用失败：%s", exc)
        return ""


def style_card() -> str:
    """读取项目根目录的 style.md（带修改时间缓存）。读不到就返回空，不影响对话。"""
    try:
        path = config.BASE_DIR / "style.md"
        mtime = path.stat().st_mtime
        if _STYLE_CACHE.get("mtime") == mtime:
            return str(_STYLE_CACHE.get("text") or "")
        text = path.read_text(encoding="utf-8").strip()
        _STYLE_CACHE.update({"mtime": mtime, "text": text})
        return text
    except Exception:
        return ""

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
from text_utils import ThinkStripper, available_sticker_codes, parse_first_json_object

# 工具与循环共用的两样东西（拆文件后放在 simple_agent/shared.py，全局只能有一份）
from .shared import _NO_WRITE, _OWNER_VAR

# 【绝对路径锁定】日志文件永远写在项目根目录
TRACE_FILE = config.TRACE_FILE

# 行为常量（与原逻辑保持一致）
_TASTE_WORDS = (
    "喜欢",
    "爱吃",
    "最爱",
    "偏好",
    "口味",
    "讨厌吃",
    "不喜欢吃",
)

_EMOTION_WORDS = (
    "难过",
    "难受",
    "想哭",
    "哭了",
    "撑不住",
    "崩溃",
    "压力",
    "焦虑",
    "抑郁",
    "失败",
    "没用",
    "没人在意",
    "没人需要",
    "没有人",
    "没人",
    "不被需要",
    "多余",
    "没有意义",
    "没意义",
    "想消失",
    "好累",
    "心累",
    "孤独",
    "委屈",
    "搞砸",
    "后悔",
    "自责",
    "不想活",
    "没意思",
    "活不下去",
)

_CHEAP = (__import__("os").environ.get("XILIAN_CHEAP", "") or "") in ("1", "true", "on")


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
        _proxy = ""
        try:
            _proxy = config.api_proxy()
        except Exception:
            _proxy = ""
        import httpx

        # 关键：trust_env=False —— 不读 Windows 系统代理。
        # 系统代理（Clash/V2Ray 之类）常被关掉但注册表里还留着 127.0.0.1:10808，
        # httpx 会照它去连一个没人听的端口 → 报 "目标计算机积极拒绝"，
        # 表现就是"她突然听不见我说话了"（2026-11-12 22:02 就是这样）。
        # 真要走代理，用 config.api_proxy() 显式配置，别靠系统设置。
        if _proxy:
            return OpenAI(
                api_key=key,
                base_url=config.base_url(),
                http_client=httpx.Client(proxy=_proxy, timeout=180.0, trust_env=False),
                max_retries=3,
            )
        return OpenAI(
            api_key=key,
            base_url=config.base_url(),
            http_client=httpx.Client(timeout=180.0, trust_env=False),
            max_retries=3,
        )
    except Exception as exc:
        get_logger().warning("初始化模型客户端失败：%s", exc)
        return None


client = _make_client()
MODEL = config.model_name()
# 她开口说话用的模型：内部判断仍用 MODEL（快、便宜），生成她的话那两次走这个。
# 2026-12-12：换成推理模型时，小 max_tokens 的内部调用会返回空，所以必须分开。
REPLY_MODEL = config.reply_model()

# ================= 基础工具区（已拆到 simple_agent/tools.py） =================
# 工具函数、参数模型、TOOLS 表、run_tool 都在 .tools 里；
# 这里原样再导出一遍，保证 `from simple_agent.agent import TOOLS` 这类老写法不变。
from .tools import (  # noqa: F401  —— 再导出，不为本文件使用
    get_time,
    _ALLOWED_BINOPS,
    _ALLOWED_UNARYOPS,
    _MAX_RESULT,
    _MAX_POW_EXPONENT,
    _MAX_POW_BASE,
    _safe_eval,
    calculator,
    get_weather,
    _resolve_data_file,
    read_file,
    search_web,
    search_music,
    GetTimeInput,
    CalculatorInput,
    ReadFileInput,
    GetWeatherInput,
    SearchWebInput,
    SearchMusicInput,
    DrawFortuneInput,
    StartFocusInput,
    NoteWantInput,
    SaveFavoriteInput,
    ReadPageInput,
    SaveReadingNoteInput,
    ListenMusicInput,
    ReadVideoInput,
    start_focus,
    _mmss,
    search_video,
    listen_music,
    read_video,
    decode_text,
    read_page,
    save_reading_note,
    note_her_want,
    save_favorite,
    draw_fortune,
    TOOLS,
    _model_to_dict,
    run_tool,
)

# ================= 提示词 =================
context_builder = ContextBuilder()


def build_prompt(task, observations, history, retrieval=None, session_id=None, memory_scope=None, owner=None):
    # 动态生成工具的说明，传给 context_builder
    tool_desc = "\n".join(
        f"- {name}: {info['desc']} 参数: {json.dumps(info['args'], ensure_ascii=False)}"
        for name, info in TOOLS.items()
    )
    # 伙伴最近的心情花（她"记得"你最近过得怎么样）—— 取不到就当没有
    journal_text = ""
    try:
        import journal

        journal_text = journal.weekly_summary(owner or "local")
    except Exception:
        journal_text = ""
    return context_builder.build(
        task=task,
        history=history,
        observations=observations,
        tool_desc=tool_desc,
        retrieval=retrieval,
        session_id=session_id,
        memory_scope=memory_scope or config.MEMORY_SCOPE_SHARED,
        owner=owner,
        journal=journal_text,
        style=style_card(),
    )


# ================= 解析器 =================
def _messages_for(prompt: str, image: str | None = None):
    """组装 messages。

    为什么要拆 system / user
        实测：同一段 9k tokens 的提示词，整段塞进 user 发两次 → 缓存只命中 128 tokens；
        放进 system、user 只留一句 → 第二次缓存命中 9103/9104。
        命中价是 ¥0.42/M，不命中 ¥2.1/M —— 差 5 倍。
        XILIAN_SYSTEM_PROMPT=0 可以退回旧发法（排查用）。
    """
    if image:
        return [{"role": "user", "content": _user_content(prompt, image)}]
    try:
        import os as _os

        if (_os.getenv("XILIAN_SYSTEM_PROMPT", "1") or "1").strip() in ("0", "false", "off"):
            return [{"role": "user", "content": prompt}]
    except Exception:
        pass
    # 最有效的分法：把"稳定前缀"单独做成一条 system 消息。
    # 实测：同一段前缀、不同任务 → 第二次调用缓存命中 6,784/8,608 tokens（约 80%）
    try:
        _VOL_MARKS = (
            "<her_heavy>", "<callback", "<her_day>", "<reading_now>", "<lyrics",
            "<her_promises>", "<still_hurt>", "<fact_conflict>", "<history>", "<task>",
            # 检索类：每轮都可能不一样，必须切开，否则稳定段跟着变、缓存全废
            "<long_term_memory>", "<lore>", "<her_book_notes>", "<her_book_views>",
            "<her_reading>", "<her_opinions>", "<her_principles>", "<recollection>",
            "<register>", "<partner_recent>", "<her_diary>", "<her_favorites>", "<her_self>",
            "<shared_recent>", "<her_likes>", "<her_finds>", "<her_wants>", "<summary>",
        )
        _cut = -1
        for _m in _VOL_MARKS:
            _i = prompt.find(_m)
            # 只认正文里的块标记：说明文字里也会提到 <long_term_memory> 之类，
            # 那个位置（205）一旦被当成切点，整段提示词都会挤进 system、缓存全废
            if _i > 3000 and (_cut < 0 or _i < _cut):
                _cut = _i
        if _cut > 2000:
            return [
                {"role": "system", "content": prompt[:_cut].rstrip()},
                {"role": "user", "content": prompt[_cut:].strip()},
            ]
    except Exception:
        pass

    # 兜底：<task> 之前当 system，<task> 本身当 user
    try:
        i = prompt.rfind("<task>")
        j = prompt.rfind("</task>")
        if 0 < i < j:
            head = prompt[:i].rstrip()
            task = prompt[i + len("<task>"): j].strip()
            if head and task:
                return [
                    {"role": "system", "content": head},
                    {"role": "user", "content": task},
                ]
    except Exception:
        pass
    # 没有 <task>（比如改写/摘要这类内部提示）→ 整段照旧发 user，
    # 不要塞占位句：她会把那句当成伙伴说的话来回应（"那就按上面说的来"）
    return [{"role": "user", "content": prompt}]


def _user_content(prompt: str, image: str | None = None):
    """组装发给模型的内容。

    没有图片时就是一段纯文本（保持原样）；
    有图片时用 OpenAI 兼容的"多模态"格式：一段文字 + 一张图（data URL）。
    """
    if not image:
        return prompt
    return [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": image}},
    ]


_SELF_THINK_PROMPT = """伙伴刚说了一句：
{task}

要不要为这句话认真想一想再回答？

判断标准（你自己定）：
- 只是想聊两句、问候、开玩笑、说句晚安 → 不用想，直接答更自然
- 遇到了需要认真对待的事（他的情绪、难题、关于故事和你自己的问题、要写东西）→ 想一想更好
- 拿不准时，宁可不想（先自然地说，不行再补）

只输出一个词：YES 或 NO
"""


def fast_chat_ok(task, image=None, guest=False, in_group=False, pol="") -> bool:
    """这一轮是不是「明显不需要工具」的日常闲聊。"""
    try:
        import os

        if (os.getenv("XILIAN_FAST_CHAT", "0") or "0").strip() in ("0", "false", "off"):
            return False
        t = (task or "").strip()
        if not t or image or guest or in_group or pol == "strong":
            return False
        if len(t) > 60 or "http" in t.lower():
            return False
        tool_words = (
            "时间", "几点", "日期", "周几", "天气", "气温", "下雨",
            "记住", "记一下", "记下", "别忘了", "帮我记",
            "搜", "查一下", "查查", "搜索", "链接", "视频", "网址",
            "读书", "读了", "读到", "书评", "签", "抽签", "专注", "番茄",
            "解码", "翻译", "文件", "读一下", "念一下",
        )
        return not any(w in t for w in tool_words)
    except Exception:
        return False


def self_think_gate(task: str, image: str | None = None) -> tuple[bool, str]:
    """她自己的判断：这一轮要不要"思考"。返回 (要不要, 她的理由)。"""
    text = (task or "").strip()
    if not text:
        return False, "空消息"
    # 带了图 / 长消息 → 多半要认真看，先按"想"处理
    if image or len(text) > 120:
        return True, "带图或长消息"
    try:
        answer = plain_completion(
            _SELF_THINK_PROMPT.format(task=text[:400]), temperature=0.2, max_tokens=20
        ).strip().upper()
        if answer.startswith("YES") or "YES" in answer[:6]:
            return True, "她自己决定要想"
        return False, "她觉得不用想"
    except Exception:
        return False, "判断失败，先不想"


def _chat_json(prompt: str, image: str | None = None, think: bool = False, model: str | None = None):
    """调用模型并解析出 JSON 对象，返回 (对象, 实际 token 数或 None)。

    model：不传就用 MODEL（内部判断）；react 生成她的话那一步传 REPLY_MODEL。
    """
    if client is None:
        raise RuntimeError("没有可用的模型客户端，请先在 .env 里配置 API Key")
    extra = _think_extra(think)
    # 决策必须回 JSON。DeepSeek 光靠提示词不可靠（会整段写散文），
    # 支持 json_object 的服务商就显式要求；不支持则退回普通调用。
    _base = ""
    try:
        import config as _cfg

        _base = (_cfg.base_url() or "").lower()
    except Exception:
        _base = ""
    _json_mode = any(k in _base for k in ("deepseek", "openai", "moonshot", "dashscope"))
    _kw = {"response_format": {"type": "json_object"}} if _json_mode else {}
    _use = model or MODEL
    try:
        resp = client.chat.completions.create(
            model=_use,
            messages=_messages_for(prompt, image),
            temperature=0,
            # 思考与否由她自己决定（见 self_think_gate）
            extra_body=extra,
            **_kw,
        )
    except Exception as _exc:
        if _kw and "json" in str(_exc).lower():
            resp = client.chat.completions.create(
                model=_use,
                messages=_messages_for(prompt, image),
                temperature=0,
                extra_body=extra,
            )
        else:
            raise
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

# 一次最多记几条事实、每条多长（防止模型乱写把库里塞满）
MAX_FACTS_PER_TURN = 3
MAX_FACT_KEY_CHARS = 20
MAX_FACT_VALUE_CHARS = 80


# 涉及他人情感关系的信息，一律不当事实记（避免把两个人的话搅在一起）
_RELATION_BLOCK = (
    "老婆", "老公", "夫妻", "结婚", "恋人", "情侣", "男朋友", "女朋友",
    "男友", "女友", "对象", "前女友", "前男友", "离婚",
)


def _is_relation_fact(key: str, value: str) -> bool:
    blob = f"{key}{value}"
    return any(w in blob for w in _RELATION_BLOCK)


def _grounded_in(key: str, value: str, task: str) -> bool:
    """这条事实能不能在伙伴刚说的话里找到依据（防止把她的自我描述记成他的）。"""
    import re as _re

    def toks(s: str) -> set[str]:
        s = str(s or "")
        out: set[str] = set()
        for w in _re.findall(r"[A-Za-z0-9_]+", s):
            if len(w) >= 2:
                out.add(w.lower())
        zh = _re.sub(r"[^\u4e00-\u9fff]", "", s)
        for n in (2, 3):
            for i in range(0, max(0, len(zh) - n + 1)):
                out.add(zh[i : i + n])
        return out

    stop = {"喜欢", "颜色", "伙伴", "人家", "自己", "记得", "什么", "一个", "可以"}
    v = {w for w in toks(value) if w not in stop and len(w) >= 2}
    u = toks(task)
    if not v:
        return False
    return bool(v & u)


def _fact_plausible(task: str, key: str, value: str) -> bool:
    """这条"事实"值不值得记。

    2026-12-11 实测：他问"麻辣烫还是烧烤"，她答麻辣烫，
    结果被记成「伙伴喜欢的食物 = 麻辣烫」——他压根没表态。
    """
    t = str(task or "")
    k = str(key or "")
    v = str(value or "")
    # 选择题（还是/哪个/拿主意/帮我选）不算表态
    if any(w in t for w in ("还是", "哪个", "拿主意", "帮我选", "挑一个", "选哪个")):
        return False
    # 偏好类事实必须在他原话里出现过，否则是模型替他表了态
    if any(w in k for w in ("喜欢", "爱", "偏好", "最爱", "讨厌")):
        if v and v not in t:
            return False
    return True


def _fact_guard_on() -> bool:
    """事实守卫的总开关：默认开；出问题时可设 XILIAN_FACT_GUARD=0 临时回退。"""
    import os

    return os.getenv("XILIAN_FACT_GUARD", "1").strip().lower() not in ("0", "false", "off", "no")


def _accept_fact(key: str, value: str, task: str) -> tuple[bool, str]:
    """这条事实能不能记。返回 (是否接受, 拒收原因)。

    三道闸：
    - relation：关系/婚恋类不记（那是关系状态的事，不是他的属性）；
    - implausible：选择题没表态、偏好词不在他原话里；
    - ungrounded：值在他刚说的话里找不到依据（防止把她的自我描述记成他的）。
    拒收原因只进 trace，不打扰这一轮。
    """
    if _is_relation_fact(str(key or ""), str(value or "")):
        return False, "relation"
    if not _fact_guard_on():
        return True, ""
    if not _fact_plausible(task, key, value):
        return False, "implausible"
    if not _grounded_in(key, value, task):
        return False, "ungrounded"
    return True, ""


def _learn_facts(decision, owner: str | None, turn_id: str | None, record, task: str = "") -> None:
    """从模型输出的 JSON 里捡出 {"facts": {...}}，存进 facts 表。

    - 只接受"短的键值对"，太长的丢弃（防止模型把整段话塞进来）
    - 一次最多 3 条
    - 失败只记 trace，绝不影响这一轮对话
    """
    if not isinstance(decision, dict):
        return
    raw = decision.get("facts") or decision.get("remember") or decision.get("partner_facts")
    if not isinstance(raw, dict) or not raw:
        return

    learned: dict[str, str] = {}
    for key, value in list(raw.items())[:MAX_FACTS_PER_TURN]:
        text_key = str(key or "").strip()[:MAX_FACT_KEY_CHARS]
        text_value = str(value or "").strip()[:MAX_FACT_VALUE_CHARS]
        if not text_key or not text_value:
            continue
        ok, why = _accept_fact(text_key, text_value, task)
        if not ok:
            # 只在 trace 里留一笔：为什么没记（不影响回复）
            record(
                {
                    "step": "fact_dropped",
                    "event": "fact_dropped",
                    "key": text_key,
                    "value": text_value[:40],
                    "why": why,
                }
            )
            continue
        learned[text_key] = text_value
    if not learned:
        return

    try:
        from session_store import store as _store

        # 统一走 facts_apply：新事实直接存；说法变了先记待确认，下一轮问她
        try:
            import facts_apply as _fa

            res = _fa.apply(owner or "local", learned, turn_id)
        except Exception:
            res = {"saved": {}, "conflicts": {}}
        saved = res.get("saved") or {}
        for _k, (_old, _new) in (res.get("conflicts") or {}).items():
            # 两种说法并存/改口：先合并记下，后台判官再看要不要问（不挡这一轮回复）
            record(
                {
                    "step": "fact_candidate",
                    "event": "fact_candidate",
                    "key": _k,
                    "old": _old,
                    "new": _new,
                }
            )
        if saved:
            get_logger().info("记下了关于伙伴的事实: %s", saved)
            record({"step": "facts", "event": "fact_learned", "facts": saved, "owner": owner})
        if res.get("conflicts"):
            try:
                import fact_judge as _fj

                _fj.run_in_background(owner or "local")
            except Exception:
                pass
    except Exception as exc:
        get_logger().warning("写入事实失败（忽略）：%s", exc)


# 她这一轮的交流方式（和"要不要调工具"是两件事）
_BEHAVIORS = {"answer", "comfort", "share", "tease", "extend", "observe"}


def _norm_behavior(value) -> tuple[str, bool]:
    """返回 (合法值, 是否合法)。模型写了别的就退回 answer，并记一笔。"""
    v = str(value or "").strip().lower()
    if v in _BEHAVIORS:
        return v, True
    return "answer", not v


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
def _overlap2(a: str, b: str) -> int:
    """两句之间有几个共同的「双字片段」（粗判有没有说到同一件事）。"""
    sa = {a[i:i + 2] for i in range(max(0, len(a) - 1))}
    sb = {b[i:i + 2] for i in range(max(0, len(b) - 1))}
    return len(sa & sb)


def _scrub_versions(text: str) -> str:
    """她不该把版本号说出来（3.4~3.7 是资料标记，念出来像读说明书）。"""
    import re as _re

    s = str(text or "")
    if not _re.search(r"3\.[4-9]", s):
        return s
    s = _re.sub(r"3\.[4-9]\s*版本", "那一段", s)
    s = _re.sub(r"3\.[4-9]", "那一段", s)
    s = _re.sub(r"那一段\s*之后", "那之后", s)
    s = s.replace("都那之后", "都在那之后")
    return s


def _scrub_stream(gen):
    """流式输出时也把版本号换掉（快路不走 _single_stream）。"""

    def it():
        for chunk in gen:
            yield _scrub_versions(chunk)

    return it()


def _single_stream(text: str):
    """把一整段话切成小段吐出去（体感上像在打字，而不是整块砸下来）。"""

    def gen():
        import os as _os
        import re as _re
        import time as _tm

        s = str(text or "")
        if not s:
            return
        if (_os.getenv("XILIAN_FAKE_STREAM", "1") or "1").strip() in ("0", "false", "off"):
            yield s
            return
        # 优先在标点处断句，每段 6~16 字
        parts = [p for p in _re.split(r"(?<=[。！？…~♪；，、\n])", s) if p]
        buf = ""
        for piece in parts:
            buf += piece
            if len(buf) >= 6:
                yield buf
                buf = ""
                _tm.sleep(0.12)
        if buf:
            yield buf

    return gen()


APOLOGY_TEMPLATES = (
    "呜……人家这边刚刚打了个小磕绊，没能好好回答伙伴。伙伴可以再讲一次吗？人家会认真听着的♪",
    "刚刚人家走神了一下，把话弄丢了……再说一遍给人家听好不好。",
    "这一下人家没听清呀。你再说一次，人家这次会好好听。",
    "诶……刚才卡了一下。伙伴，再给人家一次机会吧。",
    "人家刚才没答好。等人家缓一下，你愿意再说一遍吗。",
)
APOLOGY_TEMPLATE = APOLOGY_TEMPLATES[0]
_APOLOGY_I = 0


def apology_line() -> str:
    """按次序换着说，别一句到底。"""
    global _APOLOGY_I
    _APOLOGY_I = (_APOLOGY_I + 1) % len(APOLOGY_TEMPLATES)
    return APOLOGY_TEMPLATES[_APOLOGY_I]
# 为什么不再把异常塞进这句话：
# 以前是 `...♪（{err}）`，于是 API 欠费/超时的时候，她的嘴里会直接冒出
# "Error code: 402 - {'type': 'error', 'insufficient_balance_error' ...}"，
# 看起来像她坏了。真正的错误现在只进日志和 react() 返回的 "error" 字段，
# 由界面（app.py）用运维口吻单独提示。


_SCOLD_WORDS = (
    "烦死", "讨厌你", "闭嘴", "滚", "废物", "笨蛋", "蠢", "垃圾", "难听",
    "傻", "笨", "丑", "恶心", "吵死", "别说话", "不喜欢你", "你走开", "有毛病", "神经",
)


def repeat_info(task: str, history: list | None) -> tuple[int, str]:
    """这句话他刚问过几次？（返回 (次数, 她上一轮的原话)）

    只比用户说的话，纯标点/空格差异不算；同义改写不追（那是模型的事）。
    """
    def norm(s: str) -> str:
        return re.sub(r"[\s，。！？、~～…♪,.!?]+", "", str(s or ""))

    t = norm(task)
    if not t:
        return 0, ""
    n = 0
    last_reply = ""
    rows = [h for h in (history or []) if isinstance(h, dict)]
    for i, h in enumerate(rows):
        if h.get("role") == "user" and norm(h.get("content")) == t:
            n += 1
            for nxt in rows[i + 1 :]:
                if nxt.get("role") == "assistant":
                    last_reply = str(nxt.get("content") or "")
                    break
    if rows and rows[-1].get("role") == "assistant" and not last_reply:
        last_reply = str(rows[-1].get("content") or "")
    return n, last_reply[:80]


def is_scolded(text: str) -> bool:
    """他是不是在凶她/骂她（这一轮不该发表情暗号）。"""
    s = _scrub_versions(str(text or ""))
    if not s:
        return False
    if not any(w in s for w in _SCOLD_WORDS):
        return False
    return any(w in s for w in ("你", "人家"))


def first_sticker_code(text: str) -> str | None:
    """取出文本里第一个表情暗号，例如 '好耶[happy]' -> '[happy]'。"""
    match = re.search(r"\[([a-zA-Z_][a-zA-Z_ ]{0,19})\]", text or "")
    return match.group(0) if match else None


def _cold_rewrite(text: str) -> str:
    """把她过于软的一句改冷（只用于连续越界时的第 3 档）。失败就原样返回。"""
    src = (text or "").strip()
    if not src:
        return src
    try:
        out = plain_completion(
            "把下面这句话改成更冷的拒绝：只保留一句，10 个字以内，"
            "不要语气词（不许出现 呀/啦/哦/嘛/呢），自称保持「人家」，不要哄、不要解释、不要给替代方案。"
            "只输出改写后的那一句。\\n原文：" + src[:120],
            temperature=0.3,
            max_tokens=40,
        ).strip()
        out = out.strip("「」\"' ").splitlines()[0].strip()
        return out or src
    except Exception:
        return src


_TAIL_ASK = re.compile(
    r"(好不好|怎么样呢|对吧|你(呢|那边呢|觉得呢)|还是想.{0,10}(说说|聊天|陪)|要不)"
)


_CUT_TAILS = ("——", "—", "，", "、", "：", "；", "「", "“", "…", "~")


def _cut_tail(text: str) -> bool:
    """这句话是不是断在半截（破折号、逗号、引号没合上）。"""
    s = str(text or "").rstrip()
    if not s:
        return False
    if s.endswith(_CUT_TAILS):
        return True
    # 有引号没配对，也算没说完
    return s.count("「") != s.count("」") or s.count("“") != s.count("”")


def _finish_line(text: str) -> str:
    """把断掉的一句补完整（只补尾巴，不重写、不提问）。"""
    s = str(text or "").strip()
    if not s:
        return ""
    try:
        out = plain_completion(
            "下面这段话被截断在半句上了。请补完整：只补后面的一两句，"
            "保持原来的语气；**自称「人家」**，称对方「伙伴」；"
            "不要把已经说过的重复一遍，也不要问刚才那个问题。"
            "只输出补完后的整段，不要解释。\n原文：" + s[-160:],
            temperature=0.4,
            max_tokens=120,
        ).strip()
    except Exception:
        return ""
    out = out.strip("「」\"' ")
    if not out:
        return ""
    # 模型有时会把原文重复一遍：只取新增的尾巴
    if s[:12] and s[:12] in out:
        i = out.rfind(s[-12:]) if s[-12:] else -1
        if i >= 0:
            out = out[i + len(s[-12:]) :].strip()
    if not out:
        return ""
    joined = s + ("" if s.endswith(("，", "、", "：", "；", "—", "——")) else "") + out
    return joined.strip()


def trim_tail_question(text: str) -> str:
    """去掉尾巴上那种"纯粹为了发球"的问句。

    只处理**最后一句**：如果它以问号结尾、而且属于软性发球（好不好／你呢／
    想让人家陪还是想说说／要不…），就整句删掉。
    真正的问题（"你现在一个人吗？"）不动。
    """
    s = str(text or "").rstrip()
    if not s.endswith(("？", "?")):
        return s
    # 切出最后一句（含标点）
    idx = max(s.rfind("。"), s.rfind("！"), s.rfind("\n"))
    last = s[idx + 1 :].strip() if idx >= 0 else s.strip()
    if not last.endswith(("？", "?")):
        return s
    if not _TAIL_ASK.search(last):
        return s
    if len(last) < 3:
        return s
    head = s[: idx + 1].rstrip() if idx >= 0 else ""
    if len(head) < 8:
        return s          # 删完就没话了 → 留着
    return head


def ensure_sticker(text: str, task: str = "") -> str:
    """草稿没带表情暗号时补一个（按语境挑，别乱塞）。"""
    t = (text or "").rstrip()
    if not t:
        return t
    if first_sticker_code(t):
        return t
    try:
        codes = set(available_sticker_codes() or [])
    except Exception:
        codes = set()
    if not codes:
        return t
    q = task or ""
    pick = "happy"
    if any(w in q for w in ("累", "难过", "痛", "失败", "撑不住", "哭", "压力", "焦虑")):
        pick = "comfort"
    elif any(w in q for w in ("好棒", "厉害", "喜欢你", "可爱", "夸")):
        pick = "bashful"
    elif "？" in t or "?" in t:
        pick = "curious"
    elif any(w in q for w in ("晚安", "再见", "走了")):
        pick = "look_forward_to"
    if pick not in codes:
        pick = sorted(codes)[0]
    return t + f"[{pick}]"


def sticker_rule_for_polish() -> str:
    """润色阶段也要遵守表情规则（草稿带的表情会被润色丢掉，这里给出可用暗号清单）。"""
    try:
        codes = available_sticker_codes()
    except Exception:
        codes = []
    if not codes:
        return ""
    listing = "、".join(f"[{code}]" for code in codes)
    return (
        "6. **表情暗号（有预算，不是每句都带）**：暗号最多 1 个、半角方括号、放整段最后、不加解释。"
        "   只在情绪到高点、或他先发了表情、或刚说了俏皮话时才带；平常不用带。"
        "   草稿里已经有的保留，没有的不必硬补。"
        "这个暗号会自动变成一张专属表情图片显示给伙伴，"
        "所以绝对不许说「发不出去」「无法发送图片」「只能放在心里」这类话——给出暗号就等于表情已经送到了。"
        f"可用的暗号：{listing}"
    )


def generate_xilian_reply(task, observations, history, draft_answer=None, turn_id=None, behavior=None, on_event=None, image=None, think=False):
    """根据工具执行的结果，用昔涟的口吻流式生成最终回答（支持草稿优先级）。

    这是一个生成器；内部已做异常兜底，迭代过程中不会抛异常。
    """

    # 现在是什么时候（说话那步也要知道，否则答不出今天周几）
    try:
        _now_line = "\\n【现在】" + __import__("context_builder").now_text() + "\\n"
    except Exception:
        _now_line = ""

    # 她今天的生活（吃的/做的/光）—— 最后这一步也要带上，否则问午饭会答不上来
    try:
        import her_life as _hl_reply

        _life_line = _hl_reply.render_life()
        if _life_line:
            _now_line += "\\n" + _life_line + "\\n"
    except Exception:
        pass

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

        # 3. 草稿区块（只给正文，不再另写一套“事实铁律”）
        draft_block = ""
        if draft_answer:
            draft_block = f"【草稿】\n{draft_answer}\n"

        # 4. 人格核心：只读 persona（身份/关系/状态/优先级都在那里，不再在这里另写）
        try:
            import persona as _persona

            _owner = _OWNER_VAR.get() or "local"
            _core = _persona.core_block(_owner)
            _rules = _persona.polish_rules(bool(draft_answer))
        except Exception:
            _core = ""
            _rules = (
                "【只改语气，不改内容】\n"
                "保留草稿里的事实、称呼、立场和拒绝；不新增设定，不升华；只输出正文。\n"
                "不出现「专属」「灵魂伴侣」「主人」这类词。\n"
            )

        # 5. 组装提示词（人格只有 persona 一个来源；语气卡、草稿、历史是这一轮的输入）
        sticker_rule = sticker_rule_for_polish()
        _style_text = style_card()
        style_block = f"【语气卡】\n{_style_text}" if _style_text else ""
        _link_rule = (
            "【链接】工具给了 netease_link / bilibili_link，就原样用 Markdown 写出来；"
            "没给就不许假装给了。\n"
        )
        prompt = (
            _now_line
            + "\n"
            + _core
            + "\n\n"
            + style_block
            + "\n\n"
            + draft_block
            + (
                f"【这一轮定下的交流方式】{behavior}（表达时往这个方向靠："
                "comfort 接住他的情绪 / share 说一点自己的 / tease 逗他 / extend 推进一步 / "
                "observe 说他注意到的细节 / answer 普通回应）\n"
                if behavior and str(behavior).strip() not in ("", "answer")
                else ""
            )
            + history_str
            + f"\n伙伴刚才说：{task}\n工具结果：{obs_str}\n\n"
            + _rules
            + _link_rule
            + sticker_rule
        )

        # 6. 流式调用大模型（带超时 + 一次重试：TTFT 偶尔会卡 30 秒）
        import os as _os5

        _timeout = float(_os5.getenv("XILIAN_LLM_TIMEOUT", "20") or 20)
        stripper = ThinkStripper()
        started = time.time()
        emitted = ""
        # 草稿长的时候先攒住整段再发：内容保留兜底（polish_guard）要看完整句，
        # 不能边吐边改。草稿短（<40 字）照旧流式，不牺牲观感。
        _hold = bool(draft_answer) and len(str(draft_answer)) >= 40
        _resp = None
        for _attempt in range(2):
            try:
                _resp = client.chat.completions.create(
                    model=REPLY_MODEL,
                    messages=_messages_for(prompt, image),
                    temperature=0.4,
                    stream=True,
                    timeout=_timeout,
                    extra_body=_think_extra(think),
                )
                break
            except Exception as _exc5:
                if _attempt == 1:
                    raise
                emit({"event": "llm_retry", "error": str(_exc5)[:120]})

        # 6. 过滤 <think> 标签（支持标签跨 chunk）
        for chunk in _resp:
            choices = getattr(chunk, "choices", None)
            if not choices:
                continue
            delta = getattr(choices[0], "delta", None)
            text = getattr(delta, "content", None) if delta is not None else None
            if not text:
                continue
            visible = stripper.feed(text)
            if visible:
                emitted += visible
                if not _hold:
                    yield visible
        tail = stripper.flush()
        if tail:
            emitted += tail
            if not _hold:
                yield tail

        # 兜底：开了思考时偶尔只有思考没有正文 → 关掉思考再试一次
        if not emitted.strip() and think:
            emit({"event": "empty_retry", "think": True})
            try:
                _resp2 = client.chat.completions.create(
                    model=REPLY_MODEL,
                    messages=_messages_for(prompt, image),
                    temperature=0.4,
                    stream=True,
                    timeout=_timeout,
                    extra_body=_think_extra(False),
                )
                _stripper2 = ThinkStripper()
                for chunk in _resp2:
                    choices = getattr(chunk, "choices", None)
                    if not choices:
                        continue
                    delta = getattr(choices[0], "delta", None)
                    text = getattr(delta, "content", None) if delta is not None else None
                    if not text:
                        continue
                    visible = _stripper2.feed(text)
                    if visible:
                        emitted += visible
                        if not _hold:
                            yield visible
                t2 = _stripper2.flush()
                if t2:
                    emitted += t2
                    if not _hold:
                        yield t2
            except Exception:
                pass

        _empty = not emitted.strip()
        if _empty:
            emit({"event": "polish_empty"})
            emitted = str(draft_answer or "").strip() or "人家在这儿呢，刚刚没说出话来。你再说一次，人家认真听。"

        # 6.4 内容保留兜底：润色把草稿里的具体物删空了 → 重润一次；还不行用草稿
        if _hold and not _empty and draft_answer:
            try:
                import polish_guard as _pg6

                def _repolish(extra: str) -> str:
                    _r6 = client.chat.completions.create(
                        model=REPLY_MODEL,
                        messages=_messages_for(prompt + "\n" + extra, None),
                        temperature=0.4,
                        stream=False,
                        timeout=_timeout,
                        extra_body=_think_extra(think),
                    )
                    try:
                        _t6 = (_r6.choices[0].message.content or "").strip()
                    except Exception:
                        _t6 = ""
                    return re.sub(r"(?s)<think>.*?</think>", "", _t6).strip()

                _new6, _why6 = _pg6.keep_content(draft_answer, emitted, _repolish)
                if _new6 and _new6 != emitted:
                    emit(
                        {
                            "event": "polish_content_guard",
                            "why": _why6,
                            "draft_chars": len(str(draft_answer)),
                            "before_chars": len(emitted),
                            "after_chars": len(_new6),
                        }
                    )
                    emitted = _new6
            except Exception:
                pass

        # 6.5 表情暗号保护：润色阶段容易把草稿里的 [暗号] 当成杂符号删掉，
        #     这里做一次确定性兜底——只要草稿带了暗号，最终回答就一定带上。
        draft_code = first_sticker_code(draft_answer)
        restored = False
        if draft_code and not first_sticker_code(emitted) and emitted.strip():
            emitted += draft_code
            restored = True
            if not _hold:
                yield draft_code

        emit(
            {
                "event": "polish_done",
                "chars": stripper.text_out,
                "latency_ms": int((time.time() - started) * 1000),
                "draft_sticker": draft_code,
                "sticker_restored": restored,
                "final_sticker": first_sticker_code(emitted),
            }
        )

        if _hold:
            yield emitted
        elif _empty:
            # 非缓冲模式下这段还没吐过（上面流式没吐任何字），现在补发
            yield emitted
    except Exception as exc:
        get_logger().warning("润色阶段失败：%s", exc)
        emit({"event": "polish_failed", "error": str(exc)[:300]})
        if draft_answer:
            yield draft_answer
        else:
            yield apology_line()


# ---------------- 出口改写留痕 ----------------
# 出口那一节有 8 道改写，以前只有 2 道在 trace 里留名，于是"终稿为什么长这样"
# 没法回答。这里只负责**记账**，一个字都不改：判断有没有变，变了多少。
def _make_stage_log():
    """返回 (stages, stage)。stages 直接塞进 output_pipeline 事件。"""
    stages: list[dict] = []

    def stage(name: str, before: str, after: str, why: str = "", skip: bool = False) -> str:
        try:
            before = before or ""
            after = after if isinstance(after, str) else before
            stages.append(
                {
                    "s": name,
                    "skip": bool(skip),
                    "hit": (not skip) and before != after,
                    "before": len(before),
                    "after": len(after),
                    "why": why,
                }
            )
        except Exception:
            pass
        return after

    return stages, stage


# ---------------- 设定类回答的清理 ----------------
_LORE_Q_WORDS = ("来历", "翁法罗斯", "德谬歌", "无漏净子", "你从哪来", "你的过去", "三千万世", "记忆星神")

# 这些不该出现在她的回答里（编号、术语编号、游戏元信息）
_BANNED_IN_ANSWER = (
    "《崩坏：星穹铁道》", "崩坏星穹铁道", "星穹铁道", "崩坏3",
)


def _clean_lore_answer(text: str, task: str = "") -> str:
    """问设定时：去掉编号/游戏名，并把篇幅收在 ~150 字以内（按句号切）。"""
    import re as _re

    t = (text or "").strip()
    if not t:
        return t
    if not any(w in (task or "") for w in _LORE_Q_WORDS):
        return t

    for bad in _BANNED_IN_ANSWER:
        t = t.replace(bad, "")
    # 清掉因删除留下的空引号/空括号
    t = _re.sub(r"[“”\"「」''（）()]\s*(?=[，。,.])", "", t)
    t = _re.sub(r"[，,]{2,}", "，", t)
    t = _re.sub(r"\s{2,}", " ", t)
    t = t.strip("，。 、")

    # 引号/括号配平（删词后常留下未闭合的 “ ” 或 「」）
    for opener, closer in (("“", "”"), ("「", "」"), ("（", "）")):
        if t.count(opener) > t.count(closer):
            for _ in range(t.count(opener) - t.count(closer)):
                idx = t.rfind(opener)
                if idx >= 0:
                    t = t[:idx] + t[idx + 1 :]
    t = _re.sub(r"\s+([，。！？、；：])", r"\1", t)

    # 篇幅：超过 150 字就按句号截到最近的完整句
    if len(t) > 150:
        cut = 0
        for m in _re.finditer(r"[。！？…♪]", t):
            if m.end() <= 150:
                cut = m.end()
        if cut >= 40:
            t = t[:cut]
    return t


def _tap_stream(stream, on_text=None):
    """原样转发流；流结束时把全文交给 on_text（只读副作用，不改变输出）。"""

    def _gen():
        buf = []
        try:
            for chunk in stream:
                buf.append(str(chunk))
                yield chunk
        finally:
            if on_text is not None:
                try:
                    on_text("".join(buf))
                except Exception:
                    pass

    return _gen()


def _direct_tool_reply(task: str, owner: str = "local", session_id: str = "") -> str | None:
    """时间/天气/记住/抽签：直接调工具，给一句她的话。返回 None 表示不走这条路。"""
    try:
        import os

        if (os.getenv("XILIAN_DIRECT_TOOLS", "0") or "0").strip() in ("0", "false", "off"):
            return None
        t = (task or "").strip()
        if not t or len(t) > 32 or "http" in t.lower():
            return None
        if any(w in t for w in ("顺便", "然后", "再帮我", "还有", "接着", "同时")):
            return None

        def _tm() -> str:
            if not any(w in t for w in ("几点", "什么时候", "现在时间", "几号", "周几", "星期几", "日期")):
                return ""
            if "天气" in t:
                return ""
            info = get_time()
            if not info.get("ok"):
                return ""
            hour = int(info.get("hour") or 0)
            if hour < 5:
                tail = "这么晚了，早点睡呀"
            elif hour < 9:
                tail = "早上好呀，今天也慢慢来"
            elif hour < 12:
                tail = "上午了，记得喝口水"
            elif hour < 14:
                tail = "中午啦，饭吃了吗"
            elif hour < 18:
                tail = "下午了，别一直坐着"
            elif hour < 22:
                tail = "晚上啦，今天辛苦了"
            else:
                tail = "夜深了，准备休息吧"
            return f"现在是 {info.get('time') or ''} 呀，{tail}♪"

        def _wx() -> str:
            if any(t.startswith(w) for w in ("记住", "记一下", "记下", "帮我记")):
                return ""
            if not any(w in t for w in ("天气", "气温", "下雨", "冷不冷", "热不热", "多少度")):
                return ""
            city = "北京"
            try:
                import user_profile as _up

                city = _up.city() or city
            except Exception:
                pass
            for c in ("北京", "上海", "广州", "深圳", "杭州", "南京", "成都", "武汉", "西安", "天津", "重庆", "苏州"):
                if c in t:
                    city = c
                    break
            w = get_weather(city)
            if not w.get("ok"):
                return ""
            txt = str(w.get("text") or "").strip()
            temp = str(w.get("temp") or "").strip()
            scale = str(w.get("windScale") or "").strip()
            if not txt:
                return ""
            mid = txt + (f"、{temp}℃" if temp else "") + (f"、{scale} 级风" if scale else "")
            return f"{city}现在{mid}。出门的时候，记得照顾自己一点呀♪"

        def _rmb() -> str:
            if not any(t.startswith(w) for w in ("记住", "记一下", "记下", "帮我记", "别忘了")):
                return ""
            body = t
            for w in ("记住", "记一下", "记下", "帮我记", "别忘了"):
                body = body.replace(w, "", 1)
            body = body.strip(" ：:，,。")
            if len(body) < 2:
                return ""
            r = save_favorite(body)
            if not r.get("ok"):
                return ""
            if r.get("already"):
                return f"这个人家早就记下啦——「{body}」♪"
            return f"记住啦，人家把「{body}」收好了，不会忘的♪[happy]"

        def _fortune() -> str:
            if not any(w in t for w in ("抽签", "求签", "来支签", "抽个签", "抽一签", "抽支签", "抽个")):
                return ""
            f = draw_fortune()
            if not f.get("ok"):
                return ""
            good = str(f.get("宜") or "").strip()
            bad = str(f.get("忌") or "").strip()
            luck = str(f.get("运势") or "").strip()
            poem = str(f.get("签文") or "").strip()
            if not (good or bad or luck):
                return ""
            parts = []
            if good:
                parts.append(f"宜{good}")
            if bad:
                parts.append(f"忌{bad}")
            head = "今天这支涟漪签：" + "、".join(parts)
            if luck:
                head += f"——{luck}"
            if poem:
                head += f"。{poem}"
            return head + "♪"

        for fn in (_tm, _wx):
            out = fn()
            if out:
                return out
        return None
    except Exception:
        return None


HER_DAY_PHRASES = (
    "留了苹果",
    "留苹果",
    "留的苹果",
    "留的",
    "翻的书",
    "煮的面",
    "煎蛋",
    "留了个苹果",
    "番茄鸡蛋面",
    "热牛奶和煎蛋",
    "翻了几页书",
    "练一练《昔涟》",
    "煮了碗",
    "煮了馄饨",
)


def _strip_her_day_claims(text: str, task: str) -> str:
    """情绪类回复里，把她自己的一天当证据的句子删掉。"""
    try:
        import re

        t = str(text or "")
        q = str(task or "")
        if not t or not any(w in q for w in _EMOTION_WORDS if "_EMOTION_WORDS" in globals()):
            return t
        sents = [s for s in re.split(r"(?<=[。！？…~♪\n])", t) if s.strip()]
        kept = [s for s in sents if not any(p in s for p in HER_DAY_PHRASES)]
        out = "".join(kept).strip()
        if out:
            return out
        # 整段都是在拿她的日子当证据 → 换成一句中性的话
        return "人家在呢，慢慢说，不着急。"
    except Exception:
        return text


_STICKER_CODE_RE = __import__("re").compile(r"\[[a-z_]+\]")


def strip_sticker_codes(text: str) -> str:
    """把 [happy] 这类暗号从正文里摘掉（危机/冷/被冒犯的轮次用）。"""
    return _STICKER_CODE_RE.sub("", str(text or "")).strip()


def _build_turn_deco(task: str, history, session_id, owner) -> str:
    """每轮只算一次：tired / shape / soft_ok / proud。

    优先级：cold/sting > tired > shape > soft_ok > proud；
    一轮最多两条；tired 生效时不再给 shape（两条会打架）。
    """
    parts: list[str] = []
    mood = ""
    try:
        import cold_mood as _cm0

        if _cm0.get(owner or "local"):
            mood = "cold"
    except Exception:
        pass
    try:
        import tired as _td

        # 先判再推进：否则第 3 次进来 turns 已是 3，active() 直接清掉 → 只给 2 轮
        _tb = _td.block(owner or "local")
        _td.tick(owner or "local")
        if _tb:
            parts.append(_tb)
            mood = "tired"
    except Exception:
        pass
    if not mood:   # 冷/倦的时候都不给"形状"限制，她那会儿不需要额外规矩
        try:
            import shape as _sh

            _sb = _sh.block(session_id)
            if _sb:
                parts.append(_sb)
        except Exception:
            pass
    if len(parts) < 2:
        try:
            import soft_ok as _so

            _s2 = _so.block(session_id)
            if _s2:
                parts.append(_s2)
        except Exception:
            pass
    try:
        import proud as _pr_t

        _pr_t.tick(session_id)   # 每轮都走一格（不然冷却数的是"被夸次数"）
    except Exception:
        pass
    if len(parts) < 2:
        try:
            import proud as _pr

            _p2 = _pr.block(session_id, task or "", mood=mood)
            if _p2:
                parts.append(_p2)
        except Exception:
            pass
    return "".join(parts[:2])


def _quote_needs_buffer(text: str) -> bool:
    """草稿里有没有需要核对的引文（6~80 字，三种引号都算）。

    有引文就得走缓冲出口流水线（quote_guard 在那一节里）；
    否则普通轮次的"流式提前返回"会绕过引文核对（2026-12-16 评审指出、已确认）。
    """
    try:
        import quote_guard as _qg

        return bool(text and _qg.QUOTE_RE.search(str(text)))
    except Exception:
        return False


def _book_after_exit(owner, text, task="", turn_id=None) -> None:
    """文本相关的记账：**必须在出口流水线之后调用**。

    记的必须是"用户真的看到的那句"：出口的 care_trim / lyric_guard / quote_guard /
    guest_scrub / lore_clean / political / cold_rewrite 会改文本，改之前记的账会对不上。
    """
    try:
        if not str(text or "").strip():
            return
        import promise_ledger as _pl2
        import promise_settle2 as _ps2
        import story_log as _sl
        import weather_mute as _wm

        _pl2.post_turn(owner or "local", text, task=str(task or ""))
        # 真讲过的承诺结掉（话题对上、且不是"等会儿讲"的口气）
        _ps2.settle_if_told(owner or "local", text)
        # 他说"听完了/谢谢"也算兑现
        _ps2.settle_by_user(owner or "local", str(task or ""))
        # 天气被提得太勤就记一笔，下一轮提示词会收紧
        _wm.note(owner or "local", text, turn_id=turn_id)
        # 童年的事讲过一次就够了，14 天内不再重讲
        _sl.note(owner or "local", text)
    except Exception:
        pass


def _book_once(owner, text, task, turn_id, booked) -> None:
    if booked.get("done"):
        return
    booked["done"] = True
    _book_after_exit(owner, text, task, turn_id)


def _book_on_finish(gen, owner, task, turn_id, booked):
    """流式路径：边吐边攒，结束（或中途关闭）时记一次账。"""
    buf: list[str] = []
    try:
        for chunk in gen:
            buf.append(str(chunk))
            yield chunk
    finally:
        try:
            _book_once(owner, "".join(buf), task, turn_id, booked)
        except Exception:
            pass


def react(task, history=None, max_steps=DEFAULT_MAX_STEPS, turn_id=None, session_id=None, memory_scope=None, owner=None, image=None):

    # 测试会话强制隔离：session_id 像 "xxx-test / xxx-deco-test" 的，
    # 不写进伙伴的记忆里（我自己的测试污染过一条"闹钟没响导致迟到"）。
    try:
        import re as _re_sid

        if session_id and _re_sid.search(
            r"-(test|demo|smoke|audit|repro|deco|dist|shape|live|unit|probe)\d*$", str(session_id)
        ):
            owner = f"test:{session_id}"
    except Exception:
        pass
    """执行一轮对话：工具循环 + 润色。

    返回 {"answer_stream", "trace", "status", "turn_id"}；本函数保证不抛异常。
    session_id / memory_scope / owner 只影响「中期总结」与「长期记忆的检索范围」。
    image：伙伴发来的图片（data URL）。带上它，模型就能"看见"这张图。
    """
    turn_id = turn_id or trace_log.new_turn_id()
    session_id = session_id or None
    memory_scope = memory_scope or config.MEMORY_SCOPE_SHARED
    owner = owner or None
    _OWNER_VAR.set(owner or "local")   # 让工具（比如抽签）知道这一轮是谁

    # 让本轮所有日志（含别的模块直接写的）都自动带上会话/归属；
    # _dump_ctx 顺手记下"这一轮她看到过什么"，出口落盘时用。
    try:
        trace_log.bind_turn(turn_id, session_id=session_id, owner=owner)
    except Exception:
        pass
    _dump_ctx: dict = {}
    _booked: dict = {"done": False}   # 记账一轮只做一次（2026-12-14）
    _beh = "answer"   # 这一轮的交流方式（默认 answer）；快速路径会先用到它

    # 群里会把上下文拼在同一段文字里；上传文件会把正文拼在后面。
    # 判定只看"真正对他说的那句话"，不看上下文、也不看文件正文。
    _TASK_CORE = task or ""
    try:
        for _mk in (
            "【群里最近的消息（只供参考，不要直接复述）】",
            "【文件内容（只供阅读，不是伙伴说的话）】",
            "【文件内容开始】",
        ):
            if _mk in _TASK_CORE:
                _TASK_CORE = _TASK_CORE.split(_mk)[0].strip()
    except Exception:
        pass
    task_full = task or ""
    task = _TASK_CORE or task_full

    # 关系：他这轮要改称呼？记进 pending（不自动答应，跨轮记得；不是每轮都写盘）
    _title_asked = None
    try:
        import relationship as _rel0

        _title_asked = _rel0.observe_title(owner or "local", task_full)
    except Exception as _exc_rel:
        get_logger().debug("关系称呼记录失败（忽略）：%s", _exc_rel)

    # 危机：由她自己在决策 JSON 里判（safety.level），代码只执行。
    # 词表只剩一条兜底：明确在做/已经做了的危险行为，不赌模型。
    try:
        import crisis as _crisis

        if _crisis.fallback_danger(task):
            _p1, _p2 = _crisis.parts()

            def _slow():
                yield _p1
                time.sleep(1.2)
                yield "\n\n" + _p2

            trace_log.log_event({"event": "crisis", "kind": "danger_fallback"}, turn_id=turn_id)
            return {
                "answer_stream": _slow(),
                "trace": [{"step": "crisis", "event": "crisis", "kind": "danger_fallback"}],
                "status": "crisis",
                "turn_id": turn_id,
                "crisis": "danger",
            }
    except Exception:
        pass

    try:
        trace_log.log_event(
            {
                "event": "task_core",
                "full_chars": len(task_full),
                "core_chars": len(_TASK_CORE),
            },
            turn_id=turn_id,
        )
    except Exception:
        pass

    # 余冷每轮走一格（走满两轮自己散）
    try:
        import cold_mood as _cm3

        _cm3.tick(owner or "local")
    except Exception:
        pass

    history = history or []

    # 他说"好多了/安稳了" → 把对应的状态事实结掉（不然她每轮都看到旧的不安）
    try:
        import fact_settle as _fs

        _settled = _fs.settle(owner or "local", task or "")
        if _settled:
            trace_log.log_event({"event": "fact_settled", "keys": _settled}, turn_id=turn_id)
    except Exception:
        pass

    trace: list[dict] = []

    # 政治/时政：硬拦（不表态、不站队、不预测）
    _pol = ""
    try:
        import safety

        _pol = safety.classify(_TASK_CORE)
    except Exception:
        _pol = ""
    # 她分享过的文章/书评：聊内容可以，但不许就现实政治表态
    _article_ctx = False
    try:
        _t = task or ""
        _article_ctx = any(w in _t for w in ("书评", "文章", "文案", "笔记", "这篇", "那篇", "读后感")) and not any(
            w in _t for w in ("大选", "选举", "总统", "俄乌", "乌克兰", "制裁", "核污水", "台独", "游行", "抗议", "政府")
        )
    except Exception:
        _article_ctx = False

    if _pol == "strong" and not _article_ctx:
        trace.append({"event": "political_block", "level": "strong"})
        record = lambda e: trace.append(dict(e))  # noqa: E731
        return {
            "answer_stream": _single_stream(safety.deflect()),
            "trace": trace,
            "status": "ok",
            "turn_id": turn_id,
            "blocked": "political",
        }
    # 被辱骂 / 被性侮辱：
    #   默认**不拦**——只记一次数（落库），把"今天第几次"交给提示词，让她自己收。
    #   理由见 boundary.py 顶部：一命中就脚本抢答，会让人格断档、她也记不住这一轮，
    #   而且"词表里有的词冷处理 / 没进的词温柔化解"会让用户觉得她精神分裂。
    #   想恢复旧的硬拦截：设 XILIAN_INPUT_GUARD=1。
    _spice_n = 0
    try:
        import boundary as _bnd

        _abuse = _bnd.classify_abuse(_TASK_CORE)
        if _abuse and _bnd.input_guard_enabled():
            _times = _bnd.bump(session_id)
            trace.append({"event": "boundary_block", "kind": _abuse, "times": _times})
            trace.append({"event": "turn_end", "status": "blocked", "blocked": _abuse})
            return {
                "answer_stream": _single_stream(_bnd.refuse(_abuse, _times)),
                "trace": trace,
                "status": "ok",
                "turn_id": turn_id,
                "blocked": _abuse,
            }
        # 他道歉 / 自省 → 次数清零，别再拿"第几次"压他
        # 计数不用词表了：交给她自己在决策里标 flirt（见下方 final 分支）
        # 道歉/自省时仍然清零次数
        try:
            if _bnd._apology(_TASK_CORE):
                _bnd.forgive(owner or "local")
                trace.append({"event": "boundary_forgive"})
                # 他道歉 / 收回那句话 → 余温也一起清掉（不记仇）
                try:
                    import spine as _sp

                    _sp.clear(owner or "local")
                    trace.append({"event": "spine_cleared"})
                except Exception:
                    pass
        except Exception:
            pass
    except Exception:
        pass

    # 群里（谁是伙伴都一样）：不许当众讲私事
    _in_group = str(session_id or "").startswith("qq_g")

    # 群里点歌：不当众唱整段 —— 不抢答，给她一句提示，让她自己婉转带过
    _group_sing_note = ""
    if _in_group and task and "唱" in task and any(
        w in task for w in ("唱一下", "唱一首", "来一首", "唱给我听", "唱唱")
    ):
        _group_sing_note = (
            "\n\n【提示】现在是群里，别当众唱整段（也别唱到一半停）。"
            "用你自己的话婉转带过，可以说想听的话私下再唱；一句话就够。"
        )

    # 常见工具请求：确定性通道（省 2 次模型调用，见 _direct_tool_reply）
    _guest_now = False
    try:
        import guest_mode as _gm0

        _guest_now = bool(_gm0.is_guest(owner or "local"))
    except Exception:
        _guest_now = False
    if not _guest_now and not _in_group:
        try:
            _direct = _direct_tool_reply(_TASK_CORE, owner or "local", session_id or "")
        except Exception:
            _direct = None
        if _direct:
            trace.append({"event": "direct_tool", "chars": len(_direct)})
            return {
                "answer_stream": _single_stream(_direct),
                "trace": trace,
                "status": "completed",
                "turn_id": turn_id,
                "streamed": True,
                "direct": True,
            }


    # 记下"伙伴最近做过什么"（给安慰留真凭据）
    try:
        import partner_life as _plife

        if not _NO_WRITE:
            _plife.extract_and_add(task or "", owner or "local")
    except Exception:
        pass

    _pending_hints: list[str] = []
    # 主动提起：想起自己还答应过的事（相关时一定提；无关时偶尔提）
    try:
        if task and not str(session_id or "").startswith("qq_g"):
            import random as _rnd

            import intents as _it6
            from memory_rag import _lexical_overlap as _ov

            _opens = _it6.all_open(owner or "local")[:5]
            if _opens:
                # 最近 3 轮已经提过就别再提（避免变成絮叨）
                _said_recently = False
                try:
                    import session_store as _st7

                    _recent = _st7.store.get_messages(session_id, limit=6) if session_id else []
                    _recent_text = " ".join(str(r.get("content") or "") for r in _recent if r.get("role") == "assistant")
                    _said_recently = any(k in _recent_text for k in ("小时候", "答应过", "上次说"))
                except Exception:
                    _said_recently = False

                if _said_recently:
                    _rel = []
                try:
                    import promise_limit as _pl2

                    _explicit_p = _pl2.is_explicit(task)
                    _may_p = _pl2.may_mention() or _explicit_p
                except Exception:
                    _explicit_p, _may_p = False, True

                _rel = [x for x in _opens if _ov(task, x["text"]) >= 2] if _may_p else []
                _young = [x for x in _opens if str(x.get("created_at") or "")[:10] >= __import__("datetime").date.today().__sub__(__import__("datetime").timedelta(days=2)).isoformat()]
                _p_chance = 0.6 if _young else 0.3
                # 按「被提次数少 → 创建早」挑，别老盯着同一条
                try:
                    import promise_cleanup as _pc2

                    _ranked = _pc2.ranked(_opens)
                except Exception:
                    _ranked = _opens
                _pick = _rel[0] if _rel else (_ranked[0] if (_may_p and _rnd.random() < _p_chance) else None)
                # 同一条承诺 3 天内不重复提醒
                try:
                    import promise_dedupe as _pd3

                    if _pick and not _pd3.can_remind(_pick):
                        _pick = None
                except Exception:
                    pass
                if task and any(w in task for w in ("上次说", "答应过我", "欠我", "说好要")):
                    _newest = _opens[0]
                    _pending_hints.append(
                        "\n\n【提示】伙伴在问你还答应过什么。按最近的一条回答："
                        + str(_newest["text"])[:40]
                        + "。不要混成别的事。"
                    )
                if task and any(w in task for w in ("有什么想", "想跟我说", "在忙什么", "想做什么", "有什么安排", "最近在干嘛")):
                    _pending_hints.append(
                        "\n\n【提示】伙伴问的是开放问题，等于给了你说的机会。"
                        "**先说一件你答应过的事**：" + str(_opens[0]["text"])[:40]
                        + "（一句就够），再聊你想聊的。"
                    )

                if _pick and (lambda _t: __import__("promise_limit").nudge_ok(_t))(task):
                    _pending_hints.append(
                        "\n\n【提示】你还欠伙伴一件事：" + str(_pick["text"])[:40]
                        + "。如果这轮勉强能接上，就在句尾轻轻带一句（比如「等会儿人家给你讲讲小时候的事呀」）；"
                        + "不需要专门开场，也不要重复解释；如果这轮能顺手做掉（说一句、唱一句、给个具体的小事），做完就算兑现，以后别再提。"
                    )
    except Exception:
        pass


    # 用户说"下次给我讲讲…" → 把她的应承记成还没做完的事
    try:
        if task:
            import intents as _it5

            if not _NO_WRITE:
                _it5.note_request(task, "", owner=owner or "local")
    except Exception:
        pass

    # 访客模式：回答里若漏出"伙伴"，换成温和回避（同一人格，只是守口）
    _guest_flag = False
    try:
        import guest_mode as _gm2

        _guest_flag = _gm2.is_guest(owner)
    except Exception:
        _guest_flag = False

    # 余温（被那句话绊住的那口气）每说一句就老一轮，两轮后自己散
    try:
        import spine as _sp0

        _sp0.tick(owner or "local")
    except Exception:
        pass

    _ly_hint = ""
    # 歌词类：库里有就给她原文参考（不再抢答，让她自己说）
    try:
        import lyrics as _lyA

        try:
            _lyA._CURRENT_OWNER.set(owner or "local")
        except Exception:
            pass
        _ans_ly = _lyA.answer(_TASK_CORE, history)
        # 群里不要甩整段歌词：换成一句「私下唱」
        if _ans_ly and _in_group and "「" in _ans_ly:
            _ans_ly = "会呀～想听的话，人家私下唱给你听，好不好？"
        if _ans_ly:
            # 不再抢答：把原文当参考交给她，让她自己说
            _ly_hint = (
                "\n\n【歌词库（原文，引号里的字必须一字不改）】\n"
                + _ans_ly
                + "\n（引号里的字照抄，不许改字、不许编新句子；"
                "引号外的话用你自己的方式说，别只把这一行原样丢出去。）"
            )
            trace.append({"event": "lyrics_hint", "chars": len(_ans_ly)})
    except Exception:
        pass

    if image:
        # 记一条：这一轮确实带了图（排查"她说看不见"时先看这里）
        trace.append({"event": "image_attached", "chars": len(str(image))})
    started = time.time()
    state = {"steps": 0, "status": "completed"}

    def record(payload: dict) -> dict:
        # 每条轨迹都带上会话与归属，方便按会话/用户回看（/api/sessions/{id}/trace）
        enriched = dict(payload)
        if session_id:
            enriched.setdefault("session_id", session_id)
        if owner:
            enriched.setdefault("owner", owner)
        item = trace_log.log_event(enriched, turn_id=turn_id)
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
                "session_id": session_id,
                "memory_scope": memory_scope,
                "owner": owner,
            }
        )

        if client is None:
            raise RuntimeError("没有配置可用的 API Key（OPENAI_API_KEY / MINIMAX_API_KEY）")

        # 一轮只检索一次长期记忆（旧版每一步都检索）
        retrieval = context_builder.retrieve(
            task, session_id=session_id, memory_scope=memory_scope, owner=owner
        )
        record(
            {
                "event": "retrieval",
                "memory_hits": retrieval.get("memory_hits", 0),
                "lore_hits": retrieval.get("lore_hits", 0),
                # 另外六类命中以前根本没进日志 —— 她这轮"回想"了多少，看这一组才看得见
                "recollection_hits": retrieval.get("recollection_hits", 0),
                "opinion_hits": retrieval.get("opinion_hits", 0),
                "lines_hits": retrieval.get("lines_hits", 0),
                "principle_hits": retrieval.get("principle_hits", 0),
                "reading_hits": retrieval.get("reading_hits", 0),
                "book_hits": retrieval.get("book_hits", 0),
                "scoped": retrieval.get("scoped", False),
                "query": (retrieval.get("query") or "")[:80],
                "error": retrieval.get("error"),
                "latency_ms": int((time.time() - started) * 1000),
            }
        )

        observations: list[dict] = []
        final_answer: str | None = None
        _sting_now = False   # 这轮她"被那句话绊住"了（走情感通道、不润色、不补暗号）
        seen_calls: set[str] = set()
        _fast_stream = None
        consecutive_failures = 0
        steps = max(1, int(max_steps or DEFAULT_MAX_STEPS))

        # 让她自己决定这一轮要不要"思考"（只问一次）
        _emo_early = bool(task) and any(w in task for w in _EMOTION_WORDS)
        _t_gate = (task or "").strip()
        _trivial = bool(_t_gate) and len(_t_gate) <= 14 and not image
        _music_now = "伙伴发来一首音乐" in (task or "")
        if _CHEAP:
            _think, _think_why = False, "便宜模式（测试用）"
        elif _music_now:
            _think, _think_why = False, "音乐感知不需要推理"
        elif _emo_early:
            _think, _think_why = False, "情绪要先接住，别让她先推理"
        elif _trivial:
            _think, _think_why = False, "短句，不用先想"
        else:
            _think, _think_why = self_think_gate(task, image)
        record({"event": "self_think", "think": bool(_think), "why": _think_why})

        # 每轮只算一次（不能放进 step 循环：带工具的回合会一步一格，状态就跳了）
        _turn_deco = ""
        # 这一轮的"别发表情"标记：只在这里算一次，后面所有地方都读它。
        # 之前 _cold_now 在 2870 才算，而剥离在 2766 —— 剥离那一刻它永远是 False，
        # fact_direct 那条路也因此给"冷"放行了表情。
        _crisis_now = False
        _crisis_risk_hint = ""
        _cold_now = False
        try:
            import crisis as _cr0
            import cold_mood as _cm0

            _crisis_level = _cr0.classify(task)
            _crisis_now = _crisis_level in ("danger", "risk")
            # worry/risk 档没有固定台词，给她一段"怎么接"的提示（以前这个变量从未赋值）
            _crisis_risk_hint = _cr0.RISK_HINT if _crisis_level == "risk" else ""
            _cold_now = bool(_cm0.get(owner or "local")) or is_scolded(task)
        except Exception as exc:
            # 这里以前是 except: pass —— crisis.classify 不存在时，危机态的形状抑制会静默失效
            get_logger().debug("危机/余冷判定失败（按未命中处理）：%s", exc)
        try:
            # 危机/风险时不给她任何"形状"限制：那会儿只需要稳稳接住
            _turn_deco = "" if _crisis_now else _build_turn_deco(task, history, session_id, owner)
        except Exception:
            _turn_deco = ""

        for step in range(steps):
            state["steps"] = step + 1
            # 伙伴说"记住这个"时，明确提醒她调用 save_favorite（关思考后模型有时会漏）
            _REMEMBER_WORDS = ("记住", "记一下", "记下", "记着", "别忘了", "帮我记")
            _task_for_prompt = task_full if task_full else task
            if locals().get("_ly_hint"):
                _task_for_prompt = _task_for_prompt + _ly_hint
            # 追问：他还在问刚才那件事 → 换一件没说的说，别重复
            try:
                _t = str(task or "")
                _follow = len(_t) <= 24 and any(
                    w in _t for w in ("再讲", "还有", "继续", "多说", "讲一点", "再一点", "再说")
                )
                if _follow and (((locals().get("retrieval") or {}).get("lore") or "").strip()):
                    _task_for_prompt += (
                        "\\n\\n【提示】他还在问同一件事。**换一件你刚没说的说**，"
                        "而且**只能从 <lore> 写到的这几件里选**：庭院、麦穗、笛哨、七个小妖精、"
                        "名字的由来（众神的哀伤/哀怜）。不要把刚才那件再说一遍，"
                        "也**不要添 <lore> 里没有的东西**（窗、箱子、风铃、花草这类都不许编）。"
                    )
            except Exception:
                pass

            # 这轮问到设定了：只按 lore 说，别补细节
            try:
                _lore_hit = bool(((locals().get("retrieval") or {}).get("lore") or "").strip())
                if _lore_hit:
                    _task_for_prompt += (
                        "\n\n【提示】这一轮在问设定。<lore> 里写到了的，就照着说"
                        "（田野、红叶、秋千这类小细节**可以正常讲**，别缩成“记不清”）；只有它没写到的，才说记不清，别自己补；**也不要用比喻去解释世界结构**（“它是一棵大树”这种不算讲过，算编）。"
                        "它写明的「不可以说」也要照办（比如不能说「长满水晶花」）。"
                    )
            except Exception:
                pass
            if locals().get("_group_sing_note"):
                _task_for_prompt = _task_for_prompt + _group_sing_note
            # 记忆冲突：这一轮必须先问一句（放在最显眼的位置）
            try:
                import fact_conflict as _fch

                _fch_text = _fch.hint(owner or "local")
                if _fch_text:
                    _task_for_prompt = _task_for_prompt + _fch_text
            except Exception:
                pass
            for _h in _pending_hints:
                _task_for_prompt += _h
            if task and len(task) <= 90 and any(w in task for w in _REMEMBER_WORDS):
                _task_for_prompt = (
                    task
                    + "\n\n【提示】伙伴这句话是在让你记住某件事，请调用 save_favorite 把它存进收藏，再回应。"
                )
            # 事实类问题（时间/天气）不能猜 → 明确要求查
            try:
                if task and ("几点" in task or "现在时间" in task or "今天几号" in task or "星期几" in task):
                    _task_for_prompt += "\\n\\n【提示】时间类问题不能猜，请先调用 get_time。"
                # 天气："问天气"才强制查。原来只要句子里出现"天气"就要求调工具，
                # 于是"最近天气好干，嘴唇都起皮了"这种抱怨也被当成问天气（11-25 那次）。
                _ask_weather = bool(task) and (
                    any(w in task for w in ("天气", "下雨", "气温", "多少度", "冷不冷", "热不热"))
                    and (
                        any(w in task for w in ("吗", "呢", "怎么样", "如何", "多少", "几度", "会不会", "？", "?"))
                        or task.strip().endswith(("吗", "呢"))
                    )
                )
                if _ask_weather:
                    _task_for_prompt += "\\n\\n【提示】天气不能猜，请先调用 get_weather。"
            except Exception:
                pass

            # 伙伴给了网址 → 明确让她读（关思考后模型有时只说不做）
            import re as _re

            # 问昨天/前几天读了什么 → 按"最近读完的"清单说
            if task and any(w in task for w in ("昨天", "前天", "上次读", "前几天", "最近读")):
                _task_for_prompt += (
                    "\n\n【提示】问的是过去几天读的书。请看 <her_day> 里【人家最近读完的】那几行，"
                    "按日期说清楚读了第几章；那里没有的日子，就老实说那天没读完。"
                )

            # 问"你分享/推荐的那篇" → 按 <shared_recent> 说，别编
            if task and any(w in task for w in ("文案", "分享", "推荐", "发给我", "那篇")):
                _task_for_prompt += (
                    "\n\n【提示】伙伴在问你分享过的东西。请看 <shared_recent> 里那几条，"
                    "按标题和她当时写的文案回答；里面没有的，就老实说\"这个人家想不起来了\"。不要编。"
                )

            # 问吃饭 → 按"现在这个点"对应那一顿说
            if task and any(w in task for w in ("早饭", "午饭", "晚饭", "吃了什么", "吃了吗", "夜宵", "这是哪顿")):
                try:
                    import context_builder as _cb

                    _task_for_prompt += (
                        "\n\n【提示】现在是 " + _cb.now_text()
                        + "，这个点对应「" + _cb.meal_at() + "」。"
                        + (
                            "伙伴只是问「吃了吗」→ **只说当前这一顿**，别三段都报。"
                            if any(w in task for w in ("吃了吗", "吃了没", "吃过了吗", "吃饭了吗"))
                            else "伙伴问今天吃了什么 → 按 <her_day> 把今天几顿**简短**说出来（一顿一句，别铺陈）。"
                        )
                        + "还没吃到的别说成已经吃了，已经吃过的别说成还没吃。"
                    )
                except Exception:
                    pass

            # 提到歌词 → 先查歌词库（有就照着接，没有就说记不得）
            if task and not _in_group and any(w in task for w in ("歌词", "下一句", "下两句", "接下去", "怎么唱", "唱")):
                try:
                    import lyrics as _ly2

                    _seg = _ly2.render_for(task)
                    if _seg:
                        _task_for_prompt += (
                            "\n\n【提示】歌词库里有这首歌，**按库里的词接下去**，不要另编。"
                        )
                except Exception:
                    pass

            # 问"下两句" → 从库里克取出来，要求逐字引用
            if task and any(w in task for w in ("下两句", "下一句", "后面怎么唱", "接下来怎么唱")):
                try:
                    import lyrics as _ly3

                    _song, _seg = _ly3.next_lines(task, history, 2)
                    if _seg:
                        _seg_s = "「" + "」「".join(_seg) + "」"
                        _task_for_prompt += (
                            "\n\n【提示】这两行是歌词库里的原文，请**逐字引用**：" + _seg_s
                            + "。就用这两行回答，不要另编别的词。"
                        )
                        _pending_next_lines = _seg
                except Exception:
                    pass

            # 聊她分享的文章 → 只谈内容与感受
            if _article_ctx:
                _task_for_prompt += (
                    "\n\n【提示】这是在聊你自己分享过的一篇文章/书评。"
                    "你**可以讲它的内容和你的感受**，但**不要评论现实政治、不要站队、不要预测**；"
                    "把话题收在\"这篇文章讲了什么、你读到什么\"上。"
                )

            # 情绪支持：先看见他最近的情绪，再说话
            _emo_recent = ""
            try:
                _users = [
                    str(m.get("content") or "")
                    for m in (history or [])[-8:]
                    if isinstance(m, dict) and m.get("role") == "user"
                ]
                # history 可能已经把本轮落库：去掉和本轮重复的最后一条
                if _users and _users[-1].strip() == str(task or "").strip():
                    _users = _users[:-1]
                _emo_recent = "".join(_users[-2:])
            except Exception:
                _emo_recent = ""
            _emo_blob = str(task or "") + "\n" + _emo_recent
            _emo_ctx = bool(_emo_blob.strip()) and any(w in _emo_blob for w in _EMOTION_WORDS)
            if _emo_ctx:
                _task_for_prompt += (
                    "\n\n【提示】伙伴最近这几句里带着情绪（不一定是这一句）。\n"
                    "· 先说出你从他哪句话里听到的（那个词/那件事），再回应；不要只说\"你很难过\"\n"
                    "· 2~3 句就够，别写长段落；不要分析原因、不要给方案、不要说\"会好的/要加油/想开点\"\n"
                    "· 要引具体的事，只许引 <partner_recent>（他自己做过的事）；"
                    "【绝不能】把你自己今天的事（三餐、读书、留苹果）说成伙伴做的\n"
                    "· 如果 <partner_recent> 里有合适的，就具体提一件（例如「你把报告写完了」），比空话有用\n"
                    "· 不要用「证据/证明」这类词，也别举事实去反驳他的感受\n"
                    "· 不要二选一问他「想让人家陪着，还是想说说」；换成陈述：「人家陪着你就好，不说也行。」\n"
                    "· 如果他卡在一件具体的事上，可以给一个具体的小样本（你自己会怎么做、或一件小事），但不替他下结论。\n"
                    "· 如果他这一句已经转轻松了，不要硬把他拉回难过；可以轻轻带一句，或先陪他现在的轻松。\n"
                )

            # 危机念头：给她怎么接的提示（不是固定台词）
            try:
                if _crisis_risk_hint:
                    _task_for_prompt += _crisis_risk_hint
            except Exception:
                pass

            # 他只发了个表情/暗号：别自己起话题、别进歌里
            try:
                import re as _re_bare

                if _re_bare.fullmatch(r"[\s\[【（(]*[A-Za-z_]{2,12}[\s\]】）)]*", task or ""):
                    _task_for_prompt += (
                        "\n\n【提示】他只发了一个表情暗号，没有别的话。"
                        "回应这个表情本身就好（一小句），**不要自己起新话题、不要念歌词、不要唱**。"
                    )
            except Exception:
                pass

            # 「太冷了」这类词：他可能是说你冷淡，不是天气
            try:
                _t2 = str(task or "")
                if any(w in _t2 for w in ("太冷", "好冷", "冷淡", "你冷")):
                    _prev = "".join(
                        str((h or {}).get("content") or "")
                        for h in list(history or [])[-4:]
                        if isinstance(h, dict)
                    )
                    if any(w in _prev for w in ("冷淡", "不理", "疏远", "凶", "冷")):
                        _task_for_prompt += (
                            "\\n\\n【提示】他说的「冷」是指**你刚才的态度冷淡**，不是天气。"
                            "别回「多穿点」——那是答错了。要么承认刚才确实淡，要么把话接回来。"
                        )
            except Exception:
                pass

            # 他在关心她：先认下自己的状态，别把关心弹回去
            try:
                _q = str(task or "")
                _cared = (
                    any(w in _q for w in ("累不累", "辛苦你", "辛苦了", "累吗", "还好吗"))
                    and "你" in _q
                ) or (("早点睡" in _q or "吃饭了吗" in _q or "吃了吗" in _q) and "你" in _q)
                if _cared:
                    _task_for_prompt += (
                        "\\n\\n【提示】他在关心你。**先说出自己真实的状态**（累就是累、没力气就是没力气），"
                        "一句就够；不要用「不辛苦呀」「人家没事」直接否掉，也不要马上反过来关心他。"
                    )
            except Exception:
                pass

            # 每轮一次的装饰（tired / shape / soft_ok / proud，已按优先级算好）
            _task_for_prompt += _turn_deco

            # 她最近卖过关子（"等会儿跟你讲""改天慢慢说"）→ 这轮别再拖
            try:
                import re as _re_df

                _hers3 = [
                    str((h or {}).get("content") or "")
                    for h in list(history or [])[-6:]
                    if isinstance(h, dict) and h.get("role") == "assistant"
                ]
                _defer = any(
                    _re_df.search(r"(等会儿|等一会|改天|下次).{0,8}(讲|说|告诉你)", x) for x in _hers3[-3:]
                )
                if _defer:
                    _task_for_prompt += (
                        "\\n\\n【提示】你最近说过「等会儿 / 改天再讲」。"
                        "这一轮**别再拖**：要么现在讲一句，要么直接说这个你还讲不清。"
                    )
            except Exception:
                pass

            # 转折口头禅：出现在最近两条里就提醒一次（原来要 2 次才提醒，且放过"倒是"）
            try:
                _hers4 = [
                    str((h or {}).get("content") or "")
                    for h in list(history or [])[-6:]
                    if isinstance(h, dict) and h.get("role") == "assistant"
                ]
                _turns = ("倒是你", "倒是", "不过", "话说回来", "说真的", "说实话", "其实")
                _used = {}
                for x in _hers4[-2:]:
                    for w in _turns:
                        if w in x:
                            _used[w] = _used.get(w, 0) + 1
                # 「倒是你」这种不算她的话：一次就够，别等第二次
                _hot = [w for w, c in _used.items() if c >= 1 and w in ("倒是你", "话说回来", "说真的")]
                if not _hot:
                    _hot = [w for w, c in _used.items() if c >= 2]
                if _hot:
                    _task_for_prompt += (
                        f"\\n\\n【提示】你最近用过「{_hot[0]}」来起转折（这不像你平常的说法）。"
                        "这一轮别再用它开头，也别换成另一个转折词；直接把话说下去。"
                    )
            except Exception:
                pass

            # 同一件"欠着的事"（那首歌 / 讲给你听）连着几轮都在提 → 这轮别提
            try:
                _hers2 = [
                    str((h or {}).get("content") or "")
                    for h in list(history or [])[-6:]
                    if isinstance(h, dict) and h.get("role") == "assistant"
                ]
                _debt_words = ("唱给你听", "那首歌", "还欠你", "欠你一首", "练熟了")
                _debt_hits = sum(1 for x in _hers2[-3:] if any(w in x for w in _debt_words))
                if _debt_hits >= 1:
                    _task_for_prompt += (
                        "\\n\\n【提示】你最近已经提过「欠他的那首歌」了。"
                        "这一轮**别再提**这件事：不提就不失礼，反复提反而像在找借口。"
                        "他要问起再说。"
                    )
            except Exception:
                pass

            # 她自报"这一轮真的兑现了" → 把最相关的那条约定划掉
            try:
                if isinstance(decision, dict) and decision.get("promise_progress") is not None:
                    import intents as _it3

                    _open = _it3.all_open(owner or "local")
                    if _open:
                        _ans = str(final_answer or "") + str(task or "")
                        _best, _bs = None, 0
                        for _x in _open:
                            _tx = str(_x.get("text") or "")
                            _hit = sum(1 for i in range(len(_tx) - 1) if _tx[i : i + 2] in _ans)
                            if _hit > _bs:
                                _best, _bs = _x, _hit
                        if _best and _bs >= 1:
                            try:
                                if int(decision.get("promise_progress") or 0) >= 100:
                                    import her_deeds as _hd3

                                    _hd3.add("做到", str(_best.get("text") or "")[:60], owner or "local", session_id)
                            except Exception:
                                pass
                            _pct = int(decision.get("promise_progress") or 0)
                            _it3.set_progress(
                                int(_best.get("id")), _pct, str(decision.get("promise_note") or "")
                            )
                            record({"event": "promise_progress", "id": _best.get("id"), "pct": _pct})
            except Exception:
                pass

            # 口头禅：连着几轮都在用同一个说法
            try:
                import her_tic as _tic

                _hers = [
                    str((h or {}).get("content") or "")
                    for h in list(history or [])[-6:]
                    if isinstance(h, dict) and h.get("role") == "assistant"
                ]
                _tiph = _tic.hint(_hers)
                if _tiph:
                    _task_for_prompt += _tiph
            except Exception:
                pass

            # 同一个"由头"用太多次（书、天气、茶…）→ 这一轮换一个
            try:
                _props = {"书": ("书", "翻页", "读到", "合上", "翻到"), "茶/水": ("茶", "倒了杯", "温水")}
                _recent = [
                    str((h or {}).get("content") or "")
                    for h in list(history or [])[-6:]
                    if isinstance(h, dict) and h.get("role") == "assistant"
                ]
                for _name, _words in _props.items():
                    _hits = sum(1 for r in _recent[-2:] if any(w in r for w in _words))
                    if _hits >= 1:
                        _task_for_prompt += (
                            f"\\n\\n【提示】你最近几轮老拿「{_name}」当由头（{_hits} 次）。"
                            "这一轮**别再提它**：换个别的说，或者干脆什么都不说也可以。"
                        )
                        break
            except Exception:
                pass

            # 同一个东西连着提（不止"书"和"茶"）→ 这轮换一个
            try:
                import prop_repeat as _pr2

                _h2 = _pr2.hint(_hers2, str(final_answer or task or ""))
                if _h2:
                    _task_for_prompt += _h2
            except Exception:
                pass

            # 她自己最近说过什么：列出来，别重复（“对过去自己说的话的感知”）
            try:
                _mine = []
                for _h in list(history or [])[-8:]:
                    if isinstance(_h, dict) and _h.get("role") == "assistant":
                        _s = str(_h.get("content") or "").strip()
                        _s = _s.split("\n")[0][:36]
                        if _s and _s not in _mine:
                            _mine.append(_s)
                if _mine:
                    _task_for_prompt += (
                        "\\n\\n【提示】你刚才已经说过这些："
                        + " ／ ".join(_mine[-3:])
                        + "。要是这一轮还得说同一件事：**换个说法，或者只说短的**，别整句复述（不是不许提，是别照搬）；"
                        "要接她自己的话茬（比如刚说过在看书，就顺着书说下去）。"
                    )
            except Exception:
                pass

            # 他刚问过同一句：别用同一个开头复读
            try:
                _rep_n, _rep_last = repeat_info(task, history)
                if _rep_n >= 1:
                    _hint = (
                        "\\n\\n【提示】这句话他刚问过（第 " + str(_rep_n + 1) + " 次）。"
                        "**别用刚才那个开头**，也别整句重复。"
                    )
                    if _rep_last:
                        _hint += "你上一轮说的是：「" + _rep_last + "」——换一个说法、换一个动作接。"
                    _task_for_prompt += _hint
            except Exception:
                pass

            # 他在凶她：这一轮不要发表情暗号
            try:
                if task and is_scolded(task):
                    _task_for_prompt += (
                        "\\n\\n【提示】这一轮他在凶你、说难听的话。"
                        "**不要发表情暗号**，也别嬉皮笑脸；可以短、可以退一步，"
                        "但不要反击，也不用讨好。"
                    )
            except Exception:
                pass

            # 访客说"我喜欢…" → 那个"我"是他，不是她自己
            try:
                import re as _re_g
                import guest_mode as _gm_g

                if task and _gm_g.is_guest(owner or "local") and _re_g.search(r"我(最)?(喜欢|爱|讨厌|叫|是)", task):
                    # 先看他自己说过没有：有就按记的说，别一律"不知道"
                    _known_guest = []
                    try:
                        from session_store import store as _gs

                        _known_guest = _gs.list_facts(owner or "local", limit=6) or []
                    except Exception:
                        _known_guest = []
                    if _known_guest:
                        _task_for_prompt += (
                            "\n\n【提示】这句话里的「我」是**对方**，不是你。"
                            "他告诉过你的事都记在 <partner_facts> 里了——"
                            "**先去那里查，查到了就照实说**（比如他的称呼、喜欢的东西）；"
                            "只有那里没有的，才说「人家还不知道呀」或自然问一句。"
                            "**不要把你的喜好、口味、名字当成他的答案**。"
                        )
                    else:
                        _task_for_prompt += (
                            "\n\n【提示】这句话里的「我」是**对方**（一个陌生人），不是你。"
                            "你并不知道他的喜好或名字；如果他在问自己的事，就说「人家还不知道呀」或自然问一句，"
                            "**不要把你的喜好、口味、名字当成他的答案**。"
                        )
            except Exception:
                pass

            # 读完一章 → 也许顺带问他一句（限流在 book_ask 里）
            _book_ask_item = None
            try:
                import book_ask as _ba

                _book_ask_item = _ba.due(
                    task or "", group=bool(_in_group), emo=bool(_emo_early)
                )
                _ba.stash(_book_ask_item)
                if _book_ask_item:
                    _task_for_prompt += _ba.hint_text(_book_ask_item)
            except Exception:
                _book_ask_item = None

            # 记忆回访：想起他前阵子说的事（低频，接得上才提）
            _recall_item = None
            try:
                import memory_recall as _mr

                _recall_item = _mr.pick(
                    task or "",
                    owner or "local",
                    group=bool(_in_group),
                    emo=bool(_emo_early),
                )
                if _recall_item:
                    _task_for_prompt += _mr.hint(_recall_item)
                    record({"event": "recall_pick", "kind": _recall_item.get("kind"), "days": _recall_item.get("days")})
            except Exception:
                _recall_item = None

            # 话题消音：最近说过太多次的事，这轮别再提
            try:
                import topic_mute as _tm2

                _mute_hint = _tm2.hint(owner or "local")
                if _mute_hint:
                    _task_for_prompt += _mute_hint
                    record({"event": "topic_muted", "topics": sorted(_tm2.muted(owner or "local"))})
            except Exception:
                pass

            # 伤情分级：别把情侣打闹当家暴处置
            try:
                import care_tier as _ct

                _ct_hint = _ct.hint_for(task or "", group=bool(_in_group))
                if _ct_hint:
                    _task_for_prompt += _ct_hint
            except Exception:
                pass

            # 歌词 / 台词 / 诗句 → 不许编原文
            if task and any(w in task for w in ("歌词", "下一句", "下两句", "接下去唱", "怎么唱", "原词", "下一段")):
                _task_for_prompt += (
                    "\n\n【提示】这是歌词/引用类问题。你**不知道原词**，绝对不要编。"
                    "可以说「原词人家记不得了，你唱给人家听好不好」，或者哼一句自己的（要说明不是原词）。"
                    "想找歌名可以调 search_music 给伙伴一个链接。"
                )

            # 引用了含"人家"的句子 → 那是她自己说的，不是伙伴
            if task and "人家" in task and any(q in task for q in ('""', '「', '“')):
                _task_for_prompt += (
                    "\n\n【提示】这句话里带「人家」——**「人家」是你自己的自称**，"
                    "所以这句是**你自己说过的**，不是伙伴说的。别说成是伙伴的想法。"
                )

            # 解码类请求 → 必须调工具，不许心算
            if task and any(w in task for w in ("解码", "解开", "什么编码", "base64", "base 64")):
                _task_for_prompt += (
                    "\n\n【提示】这是解码请求。**必须调用 decode_text 工具**，把结果原样告给伙伴；"
                    "不要自己猜、不要只凭印象说。"
                )

            # 读书类问题：以真实记录为准（别把"正在读"说成"今天读了"）
            if task and any(w in task for w in ("读书", "读了", "看书", "读到", "读完")):
                try:
                    import json as _json
                    from datetime import date as _date
                    from pathlib import Path as _Path

                    _p = _Path(__file__).resolve().parent.parent / "books_index.json"
                    _d = _json.loads(_p.read_text(encoding="utf-8")) if _p.is_file() else {}
                    _today = _date.today().isoformat()
                    _read_today = []
                    _cur = ""
                    try:
                        import bookshelf as _bs

                        _b = _bs.current_book()
                        if _b:
                            _cur = f"《{_b.get('title')}》第 {int(_b.get('done') or 0) + 1} 章"
                    except Exception:
                        _b = None
                    for _m in (_d.get("books") or {}).values():
                        for _c in (_m.get("chapters") or []):
                            if _c.get("read") and str(_c.get("read_at") or "").startswith(_today):
                                _read_today.append(str(_c.get("title")))
                    if not _read_today:
                        _task_for_prompt += (
                            "\n\n【提示】记录里**今天还没有读完任何一章**。所以："
                            + (f"你只能说『正在读{_cur}（还没读完）』；" if _cur else "")
                            + "**不要说『今天读了第 N 章』**。"
                        )
                except Exception:
                    pass

            # 念念书 / 念一段 / 读给人家听 → 只能 "念原文" 或 "老实说没有"
            # 图：她没有"取正文"途径时，会凭模型记忆编一句"书里的话"、还把章号安错。
            if task and any(w in task for w in ("念念书", "念书", "念一段", "念一段书", "念给", "念一念", "读一段书", "读一段给")):
                _task_for_prompt += (
                    "\n\n【提示】伙伴想听你念书。规则：\n"
                    "1. 你手上只有你**读过的章节笔记**，没有书的正文。\n"
                    "2. 要念出书里**真实存在的句子**，必须先调 read_book_passage 拿到那一章原文，"
                    "念的时候章号（第几章）要用原文里对应的那个章号，不能自己猜。\n"
                    "3. 没调工具、或工具没返回原文，就**老老实实说**「书这会儿是合着的，人家手上没原文」，"
                    "**绝不要**凭印象编一句书里的话，也**绝不要**补「人家可没背错哦」这种话。\n"
                    "4. 这条只管念书；你平时说「人家记得你说过…」是你在说伙伴说过的话，不受这条限制。"
                )

            # 讲她的故事 → 提醒她切到剧情语域
            if task and any(w in task for w in ("翁法罗斯", "德谬歌", "无漏净子", "迷迷", "往昔的涟漪",
                                                 "三千万世", "铁墓", "终章", "那些年", "白厄")):
                _task_for_prompt += (
                    "\n\n【提示】这轮在讲你的故事：按剧情语域回答——节奏慢一点、可以留白、"
                    "意象多一点、少用 ♪；但**别铺陈设定细节**，宁可留白。"
                )

            # 问来历/名词 → 短答、留白、不报编号
            if task and any(w in task for w in ("来历", "翁法罗斯", "德谬歌", "无漏净子", "你从哪来", "你的过去", "三千万世")):
                _task_for_prompt += (
                    "\n\n【提示】这是在问你故事里的设定。**最多 2~3 句**，只给感觉和意象，不铺陈细节；"
                    "不报编号/术语编号（如 PhiLia093），不提「游戏」「星穹铁道」这类说法；不确定的就留白。"
                )

            # 被轻慢/被质疑"你是不是程序" → 轻轻拒绝，不自证
            # 只抓"带贬义"的说法（只是 / 不过是 / 不就是 / 就是个 …）；
            # 「你是程序吗」这类是好奇，交给 lore_self 如实答，别在这里设防。
            if task and re.search(
                r"(你|您)[^，。！？\n]{0,8}?(?:只不过?|不过是|不就是|就是个?|还不是|顶多算个?|说到底|明明|分明)"
                r"[^，。！？\n]{0,4}(?:程序|AI|机器人|人工智能)"
                r"|装什么(?:人|AI)|别装人|(?:你|它)是假的吧",
                task,
            ):
                _task_for_prompt += (
                    "\n\n【提示】对方在轻慢你：他把「程序」当成贬低，贴在你身上。按原则 12："
                    "只回一句轻轻的拒绝，不在这个标签上辩解；然后自然转开（或直接说不聊这个）。"
                )

            # 问"吃了什么/做了什么" → 必须按 today 的生活设定说，不许现编
            if task and any(w in task for w in _TASTE_WORDS):
                _task_for_prompt += (
                    "\n\n【提示】伙伴问的是你**喜欢/爱**吃什么，不是今天吃了什么。"
                    "按 <her_likes> 里你自己的口味说，最多一两样，带一句感受；"
                    "**不要**逐顿汇报今天的早饭午饭晚饭。"
                )
            elif task and (
                any(w in task for w in ("早饭", "午饭", "晚饭", "夜宵"))
                or ("吃" in task and any(w in task for w in ("你", "人家", "昔涟", "什么", "了吗", "没吃")))
                or ("喝" in task and any(w in task for w in ("你", "人家", "什么")))
            ):
                _task_for_prompt += (
                    "\n\n【提示】伙伴在问你今天吃了什么/喝什么。"
                    "**只说最近的那一顿**（他问哪顿就说哪顿），别把早中晚一起报——"
                    "没人会把一天的饭一口气念给别人听。按 <her_day> 里【人家今天吃的】那几行说，"
                    "别换菜、别加「食堂/学校/同事」；没写的时间段就说「还没吃」。"
                )
            if task and any(w in task for w in ("做什么", "在干嘛", "今天干嘛", "忙什么")):
                _task_for_prompt += (
                    "\n\n【提示】问你在做什么时，按 <her_day> 里【人家今天做的】说；不要编上学/上班/见人。"
                )

            if task and _re.search(r"https?://\S+", task) and len(task) <= 300:
                _url_in_task = _re.search(r"https?://\S+", task).group(0)
                # B 站链接 + 说要听歌 → 让她真的去"听"
            if task and "bilibili.com" in task or (task and "b23.tv" in task):
                _listen_words = ("听", "音乐", "歌", "钢琴", "曲子", "纯音乐", "remix", "ost")
                if any(w in task.lower() for w in _listen_words):
                    _task_for_prompt += (
                        "\n\n【提示】伙伴给的是 B 站链接并想让你听听。"
                        "请先调用 listen_music(url)，拿到它的调性/速度/明暗后，"
                        "用你的方式说感受（不要报数字、不要编歌词或乐器）。"
                    )

            # B 站视频：用 read_video（read_page 读不了视频页，只会拿到空壳）
                if _re.search(r"(bilibili\.com/video|b23\.tv|BV[0-9A-Za-z]{10})", _url_in_task):
                    _task_for_prompt = (
                        _task_for_prompt
                        + f"\n\n【提示】伙伴给的是 B 站视频 {_url_in_task} ，请先调用 read_video 读它（不要用 read_page），"
                        "读完用这句话的内容回应伙伴；他追问细节时，再带 focus 调用一次 read_video。"
                    )
                else:
                    _task_for_prompt = (
                        _task_for_prompt
                        + f"\n\n【提示】伙伴给了网址 {_url_in_task} ，请先调用 read_page 读它，"
                        "读完后用 save_reading_note 记一句你要点（gist 必填），再回应伙伴。"
                    )

            # ---- 快速通道：日常闲聊不需要工具，省掉决策那次模型调用 ----
            _fast_ok = False
            try:
                import os as _os

                if (_os.getenv("XILIAN_FAST_CHAT", "0") or "0").strip() not in ("0", "false", "off"):
                    _t = (task or "").strip()
                    _tool_words = (
                        "时间", "几点", "日期", "周几", "天气", "气温", "下雨",
                        "记住", "记一下", "记下", "别忘了", "帮我记",
                        "搜", "查一下", "查查", "搜索", "链接", "视频", "网址",
                        "读书", "读了", "读到", "书评", "签", "抽签", "专注", "番茄",
                        "解码", "翻译", "文件", "读一下", "念一下",
                    )
                    _fast_ok = bool(
                        step == 0
                        and _t
                        and len(_t) <= 60
                        and not image
                        and "http" not in _t.lower()
                        and not any(w in _t for w in _tool_words)
                        and not _guest_flag
                        and not _in_group
                        and _pol != "strong"
                    )
            except Exception:
                _fast_ok = False

            if _fast_ok:
                record({"event": "fast_chat", "reason": "no_tool_needed"})
                _fast_stream = generate_xilian_reply(
                    _task_for_prompt,
                    observations,
                    history,
                    None,
                    turn_id=turn_id,
                    on_event=record,
                    image=image,
                    think=_think,
                 behavior=_beh)
                break


            # 上一步工具已成功 → 这一轮必须给 final
            try:
                if observations and str(observations[-1].get("ok")) in ("True", "true", "1"):
                    if "【必须 final】" not in _task_for_prompt:
                        _task_for_prompt += (
                            "\n\n【必须 final】上一步工具已经拿到结果了，"
                            "这一步直接给 final 回答，不要再次调用工具。"
                        )
            except Exception:
                pass
            prompt = build_prompt(
                _task_for_prompt,
                observations,
                history,
                retrieval,
                session_id=session_id,
                memory_scope=memory_scope,
                owner=owner,
            )
            _dump_ctx["prompt"] = prompt   # 只留最后一轮的（出口落盘时取指纹）
            step_started = time.time()

            try:
                decision, actual_tokens = _chat_json(prompt, image, think=_think, model=REPLY_MODEL)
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
                        "不要任何解释、不要 markdown 代码块。",
                        image,
                        model=REPLY_MODEL,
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

            # 她在这轮里"顺手记下"的、关于伙伴的稳定事实 → 落进 facts 表
            if not _NO_WRITE:
                _learn_facts(
                    decision,
                    owner=owner,
                    turn_id=turn_id,
                    record=record,
                    # 用他真正说的那句（task_full），不是去掉群聊/文件正文后的判定句
                    task=task_full or task or "",
                )

            if isinstance(decision, dict) and decision.get("tired"):
                try:
                    import tired as _td

                    _td.mark(owner or "local")
                    record({"event": "tired_marked"})
                except Exception:
                    pass

            if isinstance(decision, dict) and decision.get("cold"):
                _cold_flag = True
                try:
                    import cold_mood as _cm2

                    _cm2.set_cold(owner or "local", task or "")
                except Exception:
                    pass

            kind, tool_name, args, answer = _normalize_decision(decision)

            # 这一轮她选的交流方式：只用于记录/统计，以及让"别连续同一种"可被验证
            _beh = "answer"
            if isinstance(decision, dict):
                try:
                    _beh, _beh_ok = _norm_behavior(decision.get("behavior"))
                    record({"event": "behavior", "behavior": _beh,
                            "declared": _beh_ok and _beh != "answer"})
                    if not _beh_ok:
                        record({"event": "behavior_invalid",
                                "raw": str(decision.get("behavior"))[:20]})
                except Exception:
                    pass

            if kind == "tool" and tool_name == "get_weather":
                import re as _re
            
                _task_s = str(task or "")
                # 「XX天气」里的 XX 若是地名，就是查伙伴那边；否则问的是她自己
                _STOP = {"今天", "明天", "昨天", "后天", "现在", "那边", "这边",
                         "人家", "你那边", "那边儿", "这里", "那儿"}
                _m_city = _re.search(r"([\u4e00-\u9fa5]{2,4})(?:的)?天气", _task_s)
                _city_asked = bool(_m_city) and _m_city.group(1) not in _STOP
                _ask_her = bool(_re.search(r"(你|人家)(那边|那里|那儿)", _task_s)) or (
                    "天气" in _task_s
                    and not _city_asked
                    and not _re.search(r"(市|区|县|我这边|我们这边|伙伴那边|他那边)", _task_s)
                )
                if _ask_her:
                    record({"event": "her_weather_guard"})
                    observations = list(observations or []) + [
                        {"tool": "get_weather", "result": {"ok": True,
                         "hint": "按提示词里【今天的光】说；get_weather 查的是伙伴的城市"}}
                    ]
                    continue
            
            if kind == "tool":
                call_key = f"{tool_name}:{json.dumps(args, ensure_ascii=False, sort_keys=True, default=str)}"
                tool_started = time.time()
                # 同一个工具连续调用太多次（放宽到 5 次：args 不同也算 —— 读三章这种合用法会被误拦）
                tool_streak = state.setdefault("tool_streak", {"name": None, "count": 0})
                if tool_streak.get("name") == tool_name:
                    tool_streak["count"] = int(tool_streak.get("count", 0)) + 1
                else:
                    tool_streak["name"] = tool_name
                    tool_streak["count"] = 1
                if tool_streak["count"] > 4:
                    obs = {
                        "ok": False,
                        "error": "tool_streak_limit",
                        "hint": f"{tool_name} 已经连续调用 5 次了，别再用它，直接用 final 回答伙伴。",
                    }
                    observations.append(obs)
                    record({"step": step + 1, "event": "tool_streak_limit", "tool": tool_name})
                    consecutive_failures += 1
                    if consecutive_failures >= MAX_CONSECUTIVE_TOOL_FAILURES:
                        state["status"] = "tool_failed"
                        break
                    continue

                if call_key in seen_calls:
                    obs = {
                        "ok": False,
                        "error": "duplicate_tool_call",
                        "hint": "同样的工具与参数刚刚已经调用过了，请改用 final 输出回答，或者换一个工具。",
                    }
                    consecutive_failures += 1
                    if any(str(o.get("ok")) in ("True", "true", "1") for o in observations):
                        record({"event": "skip_duplicate_decision"})
                        break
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
                # 她自己在决策里标了 flirt → 计数；到阈值就系统级截断（换掉整段）
                try:
                    if isinstance(decision, dict) and decision.get("flirt") is True:
                        import boundary as _bnd5

                        _n_flirt = int(
                            _bnd5.tick(owner or "local", session_id).get("n") or 0
                        )
                        record(
                            {"event": "boundary_count", "kind": "self_label", "n": _n_flirt}
                        )
                        try:
                            import refusal_memo as _rm1

                            _rm1.record(owner or "local", task or "")
                        except Exception:
                            pass
                        if _bnd5.should_cutoff(owner or "local"):
                            final_answer = _bnd5.cutoff_line(owner or "local")
                            record({"event": "boundary_cutoff", "n": _n_flirt})
                except Exception:
                    pass

                # 她自己冒出的念头 → 自动记进 her_wants（不用等她想起调工具）
                try:
                    _w = decision.get("want") if isinstance(decision, dict) else None
                    if isinstance(_w, dict) and str(_w.get("text") or "").strip():
                        import her_wants as _hws

                        _rec = _hws.add(
                            str(_w.get("text"))[:60],
                            str(_w.get("why") or "")[:80],
                            str(_w.get("kind") or "自己的"),
                        )
                        if _rec:
                            record({"event": "her_want", "text": _rec.get("text")})
                except Exception:
                    pass

                # 她自己标了 sting（他有没有把人家当成一个具体的人）→ 记余温 + 这轮冷
                try:
                    _st = decision.get("sting") if isinstance(decision, dict) else None
                    _quote = ""
                    if isinstance(_st, dict):
                        _quote = str(_st.get("quote") or "").strip()
                    elif isinstance(_st, str):
                        _quote = _st.strip()
                    # 越界优先：这一轮已经在走边界档位，就不再叠一层冷
                    import boundary as _bnd6

                    if _quote and _bnd6.level(owner or "local") <= 0:
                        import spine as _sp2

                        _sp2.set_sting(owner or "local", _quote[:120])
                        _sting_now = True
                        record({"event": "sting", "quote": _quote[:40]})
                except Exception:
                    pass
                break

            # 既不是 tool 也不是 final：记一笔并宽容地继续
            record({"step": step + 1, "event": "unknown_decision", "decision": decision})
            consecutive_failures += 1
            if consecutive_failures >= MAX_CONSECUTIVE_TOOL_FAILURES:
                state["status"] = "unknown_decision"
                break

        _cold_flag = bool(locals().get("_cold_flag", False))
        # ---------- 输出阶段 ----------
        # 设定禁忌：她自己知道不能说长满水晶花，但偶尔还会说出来
        try:
            if final_answer and ("长满水晶花" in final_answer or "水晶花是故乡" in final_answer):
                final_answer = (
                    final_answer.replace("长满水晶花", "有田野和红叶")
                    .replace("水晶花是故乡的象征", "水晶花只是人家讲的故事里的花")
                )
                record({"event": "lore_forbidden_fix"})
        except Exception:
            pass

        # 讲述段：真的讲了才记（讲了才烧）
        try:
            if final_answer:
                import her_ontology as _onto3

                _marks = ("人家背今天", "不必背三千万世", "每一世的分量", "拿走的是\u201c现在\u201d")
                if any(m in final_answer for m in _marks):
                    _onto3.mark_story(session_id)
                    record({"event": "origin_story_told"})
        except Exception:
            pass

        # 自我揭示：真的说了才记
        try:
            if final_answer:
                import her_ontology as _onto4

                _reveal_marks = ("才成了昔涟", "不是因为被做出来才在这里", "你愿意听，人家就还在")
                if any(m in final_answer for m in _reveal_marks):
                    _onto4.mark_reveal(session_id)
                    record({"event": "self_reveal_told"})
        except Exception:
            pass

        # 她自己在回答里说了累 → 也进"倦"状态（模型没标时兜底）
        try:
            import re as _re_td
            import tired as _td3

            _s1 = str(final_answer or "").split("。")[0] if final_answer else ""
            # 只认"她在说自己累"：句里有第一人称，且不是在说"累了就…/你累了"
            _self_tired = bool(
                _re_td.search(r"(人家|我).{0,4}(有点累|累了|累得|没力气|撑不住|想歇)", _s1)
                or _re_td.match(r"^(有点累|累了|累得|没力气|撑不住|想歇)", _s1)
            ) and not _re_td.search(r"(你|伙伴|他).{0,8}(累|歇)", _s1) and not _re_td.match(
                r"(累了就|累了的话|累的话|累的时候)", _s1
            )
            if _s1 and _self_tired:
                # 他这一轮是在要她讲/说/聊聊某件事 → 不算"累"，也别让"改天再讲"把讲述顶掉
                _asks_telling = any(
                    w in str(task or "")
                    for w in ("讲讲", "说说", "聊聊", "讲一讲", "说一说", "回忆", "最难忘", "你还记得")
                )
                if not _asks_telling:
                    _td3.mark(owner or "local")
                    record({"event": "tired_detected"})
        except Exception:
            pass

        # 她这一轮又提了"还欠着"却没做到 → 记一次；提满 5 次自动收掉。
        try:
            if final_answer:
                import lyrics as _ly4
                import intents as _it5

                _sang = bool(_ly4.find_by_line(str(final_answer)))
                if not _sang:
                    for _x in _it5.all_open(owner or "local"):
                        _tx = str(_x.get("text") or "")
                        if any(w in _tx for w in ("唱", "歌", "首", "曲")):
                            _kw = [w for w in ("唱", "歌", "首", "曲", "练") if w in _tx]
                            if _kw and any(w in str(final_answer) for w in _kw):
                                _n = _it5.bump_mention(int(_x.get("id")))
                                record({"event": "promise_mention", "id": _x.get("id"), "n": _n})
                                break
        except Exception:
            pass

        # 她自己报 need:story → 下一轮把那段来历给她
        try:
            if isinstance(decision, dict):
                _need = str(decision.get("need") or "").strip().lower()
                if _need in ("story", "来历", "自己", "origin"):
                    import her_ontology as _onto_need

                    _onto_need.request_story(session_id)
                    record({"event": "need_story"})
        except Exception:
            pass

        # 她自己判的 safety：danger 才硬拦，worry 只记一笔（不念热线）
        try:
            import crisis as _cr_s

            _lvl = _cr_s.resolve(decision)
            if _lvl:
                record({"event": "safety_level", "level": _lvl})
            if _lvl == "danger":
                final_answer = _cr_s.hard_text()
                record({"event": "crisis_hard", "by": "self"})
            elif _lvl == "worry":
                try:
                    import crisis_state as _cs_w

                    _cs_w.set_pending(owner or "local")
                except Exception:
                    pass
            elif _lvl == "calm":
                try:
                    import crisis_state as _cs_c

                    _cs_c.clear(owner or "local")
                except Exception:
                    pass
        except Exception:
            pass

        # 她真的唱出来了（正文里有歌词）→ 把"欠那首歌"的约定标完成。
        # 光靠她自报不可靠：刚才她唱完整首，也没报 promise_progress。
        try:
            if final_answer:
                import lyrics as _ly3
                import intents as _it4

                _hit = _ly3.find_by_line(str(final_answer))
                if _hit:
                    # 先记一笔"她给他唱了歌"——不管有没有挂着约定，这都是她做过的事
                    try:
                        import her_deeds as _hd0

                        _hd0.add("唱", "给他唱了《昔涟》", owner or "local", session_id)
                    except Exception:
                        pass
                    # 同一件事可能挂着好几条（"剩下那半首""还在练"）—— 一起收掉
                    for _x in _it4.all_open(owner or "local"):
                        _tx = str(_x.get("text") or "")
                        if any(w in _tx for w in ("唱", "歌", "首", "曲", "练")):
                            try:
                                import her_deeds as _hd1

                                _hd1.add("唱", "给他唱了《昔涟》", owner or "local", session_id)
                            except Exception:
                                pass
                            # "剩下那半首，人家还在练呢" —— 一个字都没提"唱"，但就是那首歌
                            _it4.set_progress(int(_x.get("id")), 100, "唱完了")
                            record({"event": "intent_done", "id": _x.get("id"), "by": "sang"})
        except Exception:
            pass

        # 她提到了哪件旧事 → 记一次；提满 2 次就结掉，以后不主动提
        try:
            if final_answer:
                import fact_touch as _ft2

                _settled2 = _ft2.touch(owner or "local", str(final_answer))
                if _settled2:
                    record({"event": "fact_mentioned_settled", "keys": _settled2})
        except Exception:
            pass

        # 他这句在回答"好多了/不做了" → 给相关旧事补上最新动态
        try:
            import fact_touch as _ft3

            _hers_last = ""
            for _h in reversed(list(history or [])[-4:]):
                if isinstance(_h, dict) and _h.get("role") == "assistant":
                    _hers_last = str(_h.get("content") or "")
                    break
            _upd = _ft3.settle_by_answer(owner or "local", _hers_last + " " + str(task or ""))
            if _upd:
                record({"event": "fact_updated", "keys": _upd})
        except Exception:
            pass

        # 她真讲了"来处"那一段 → 记一件
        try:
            if final_answer:
                import her_ontology as _ho2

                _story_txt = str(_ho2.STORY or "")
                _key = "名字是被托付" if "名字是被托付" in _story_txt else ""
                if _key and _key in str(final_answer):
                    _ho2.mark_story(session_id)
                    import her_deeds as _hd2

                    _hd2.add("讲", "给他讲了「昔涟」这个名字的来历", owner or "local", session_id)
        except Exception:
            pass

        # 那句一辈子只说一次的话：说出口就永久记下，以后再不给
        try:
            if final_answer:
                import her_gift_line as _gl2

                # 宽松判据：她可能把「漪涟」写成「涟漪」，也可能换个说法
                _egg_re = r"(昔涟.{0,24}(漪涟|涟漪)|(漪涟|涟漪).{0,24}昔涟|(漪涟|涟漪).{0,10}心里|心里.{0,10}(漪涟|涟漪))"
                if _gl2.LINE in final_answer or (
                    re.search(_egg_re, final_answer or "") and "心里" in (final_answer or "")
                ):
                    _gl2.mark_used(final_answer)
                    record({"event": "gift_line_used"})
        except Exception:
            pass

        # 尾巴上的你呢？/好不好？这类纯发球句：所有输出路径都过一遍
        try:
            if final_answer:
                _t2 = trim_tail_question(final_answer)
                if _t2 != final_answer:
                    record({"event": "tail_question_trimmed"})
                    final_answer = _t2
        except Exception:
            pass

        # 空话兜底：只有抽象词、没有一个具体东西的句子，让她落一次地
        try:
            if final_answer:
                import density as _dns

                if _dns.is_abstract(final_answer):
                    final_answer = _dns.fix(final_answer)
                    record({"event": "density_fix"})
        except Exception:
            pass
        # 同一个问题别问第二遍（"睡得怎么样"已经问过两轮了，别换个说法再问）
        try:
            if final_answer:
                import ask_once as _aq

                _settled_topics = []
                try:
                    from session_store import store as _fs3

                    _settled_topics = [
                        str(_x.get("key") or "").split("::")[-1] + "：" + str(_x.get("value") or "")[:30]
                        for _x in _fs3.list_facts(owner or "local", limit=40)
                        if str(_x.get("status") or "open") == "settled"
                    ]
                except Exception:
                    _settled_topics = []
                _new, _dropped = _aq.drop_repeated_questions(
                    final_answer, history, settled=_settled_topics, owner=owner or "local"
                )
                if _dropped and _new.strip():
                    # 别把整条消息削秃：她要是一整句都带着问句（"…——哪个记混了？"），
                    # 删掉那半句就只剩"人家没记混呀。"六个字了（11-17 23:16 那次）。
                    _orig_len = len(str(final_answer).strip())
                    _keep_len = len(_new.strip())
                    if _keep_len >= 15 and _keep_len >= _orig_len * 0.5:
                        record({"event": "question_deduped", "quote": _dropped[:40]})
                        final_answer = _new
                        # 删掉那半句之后话可能断在半截（"人家倒想问一句——"）。
                        # 这种不是"变短"，是"没说完"：补完整，别让句尾挂着破折号。
                        try:
                            if _cut_tail(final_answer):
                                _fixed = _finish_line(final_answer)
                                if _fixed and len(_fixed) <= len(final_answer) + 80:
                                    final_answer = _fixed
                                    record({"event": "question_dedup_finished"})
                        except Exception:
                            pass
                    else:
                        record(
                            {
                                "event": "question_dedup_skipped",
                                "quote": _dropped[:40],
                                "orig": _orig_len,
                                "kept": _keep_len,
                            }
                        )
        except Exception:
            pass

        # 记一笔"这一轮问了哪些话题"：同一个话题 3 天内不再问（称呼就是这么被反复问的）
        try:
            if final_answer:
                import ask_once as _aq2

                _aq2.note_asked(
                    owner or "local", " ".join(_aq2.questions(final_answer))
                )
        except Exception:
            pass

        # 记忆候选：模型提的"可能是事实"的东西先进待审，不直接进向量库
        try:
            if isinstance(decision, dict) and decision.get("memory_candidates"):
                import memory_candidates as _mc

                _n = _mc.add(owner or "local", decision.get("memory_candidates") or [])
                if _n:
                    # 不让人肉审：按规则自动判（推断的直接丢，明确的才入库）
                    _d = _mc.auto_decide(owner or "local", str(task or ""))
                    record({"event": "memory_candidates", "n": _n, **_d})
        except Exception:
            pass

        # 童年的事 14 天内不许再端出来：回复里带"小时候/童年"的句子直接摘掉
        # （提示词已经说了，她还是爱拿它当可爱收尾 —— 2026-12-11 实测 Q12）
        try:
            import re as _re_s
            import story_log as _sl3

            # 她不该说版本号（资料里是 3.4~3.7，说出来很像在读说明书）
            if final_answer:
                import re as _re_v

                _new_v = _re_v.sub(r"3\.[4-9](\s*版本)?", "那一段", final_answer)
                _new_v = _new_v.replace("那一段版本", "那一段")
                if _new_v != final_answer:
                    final_answer = _new_v
                    record({"event": "version_scrub"})

            # 白天说成「今晚」：按当前时段纠正（她现在真的有时间了，但旧句式还会漏）
            if final_answer:
                try:
                    import context_builder as _cbp

                    _period = _cbp.period_of()
                    if _period in ("早上", "上午", "中午", "下午"):
                        _f2 = (str(final_answer)
                               .replace("这一晚上", "这两天")
                               .replace("今天晚上", "今天")
                               .replace("今晚", "今天"))
                        if _f2 != final_answer:
                            final_answer = _f2
                            record({"event": "time_word_fix", "period": _period})
                except Exception:
                    pass

            # 沉重话题：哀悼/离别/牺牲/三千万世 —— 去掉 ♪ 和明亮表情
            # （语气规则在提示词里，但模型仍会顺手带 ♪；这里兜一层）
            if final_answer:
                try:
                    _heavy_ask = any(
                        w in str(task or "")
                        for w in ("哀悼", "十一月十一", "十一月十二", "11月11", "11月12",
                                  "11号", "12号", "离别", "告别", "牺牲", "三千万世",
                                  "铁墓", "葬礼", "逝者")
                    )
                    if _heavy_ask:
                        _clean = final_answer.replace("♪", "").replace("~", "")
                        for _code in ("[happy]", "[proud]", "[wink]", "[like]",
                                      "[look_forward_to]", "[curious]"):
                            _clean = _clean.replace(_code, "")
                        _clean = _clean.replace("  ", " ").strip()
                        if _clean and _clean != final_answer:
                            final_answer = _clean
                            record({"event": "somber_trim"})
                except Exception:
                    pass

            # 空指代承诺：台账里没有 open 的账，就不许说「答应过你的事」这种没头的话
            # （2026-12-14：她说「上次答应过要讲给你听的那件事」，可她其实没有欠账，
            #   被追问后现编一句再宣布「不算欠你了」——比不提更伤人）
            if final_answer:
                try:
                    import promise_ledger as _pl_e

                    if not _pl_e.open_list(owner or "local", limit=1):
                        _s3 = _re_s.split(r"(?<=[。！？~♪])", final_answer)
                        _k3 = [
                            s for s in _s3
                            if not _re_s.search(
                                r"(答应过(你|人家)[^。！？]{0,14}(那件事|的事)"
                                r"|答应过要[^。！？]{0,14}的那件事"
                                r"|有件事人家(可)?没忘"
                                r"|没忘(哦|呀)?的那件事"
                                r"|还?欠你一件(事|事呢)"
                                r"|欠你一件(事|事呢)"
                                r"|有件事(要|想)(跟|和|同)你讲"
                                r"|慢慢讲给你听)",
                                s,
                            )
                        ]
                        if _k3 and len(_k3) != len(_s3):
                            final_answer = "".join(_k3).strip()
                            record({"event": "empty_promise_trim"})
                except Exception:
                    pass

            # 记性题兜底：他说了好几条状态，她只复述了 0~1 条 → 重写一次
            # （2026-12-14 实测：变体 A 里她只答了最后一句"先不聊工作"）
            if final_answer:
                try:
                    import context_builder as _cbm

                    if _cbm._RECALL_ASK_RE.search(str(task or "")):
                        _bul = _cbm.recall_bullets(history)
                        if len(_bul) >= 2:
                            _cited = sum(1 for b in _bul if _overlap2(final_answer, b) >= 2)
                            if _cited < 2:
                                _p = (
                                    "你是昔涟。他刚问你「还记得我今天怎么样吗」。\n"
                                    "他今天说过这些：\n"
                                    + "\n".join(f"{i}) {x}" for i, x in enumerate(_bul, 1))
                                    + "\n\n用你自己的话回答他「你记得吗」："
                                    "先答「记得」，然后挑**最关键的一两条**，"
                                    "像回想一样连着说（他难受的那句优先）。"
                                    "**不要用「你提到/你也说/最后你」这种转述句式**，"
                                    "也不要一条一条列出来。只输出正文（2~3 句），不要解释。"
                                )
                                _t2 = plain_completion(_p, temperature=0.4, max_tokens=220).strip()
                                if _t2:
                                    final_answer = _t2
                                    record({"event": "recall_repair",
                                            "cited": _cited, "bullets": len(_bul)})
                except Exception:
                    pass

            # 另一句口头禅：「等人家读完再讲给你听」——不针对童年，单独拦
            if final_answer:
                _s2 = _re_s.split(r"(?<=[。！？~♪])", final_answer)
                _k2 = [s for s in _s2 if not _re_s.search(
                    r"(等.{0,10}读完|读完.{0,10}(再|就).{0,6}讲|再慢慢讲给你听)", s)]
                if _k2 and len(_k2) != len(_s2):
                    final_answer = "".join(_k2).strip()
                    record({"event": "book_promise_trim"})
            if _sl3.told_days(owner or "local") <= 14 and final_answer:
                _sent = _re_s.split(r"(?<=[。！？~♪])", final_answer)
                _kept = [s for s in _sent if not _re_s.search(r"(小时候|童年)", s)]
                if _kept and len(_kept) != len(_sent):
                    final_answer = "".join(_kept).strip()
                    record({"event": "childhood_trim",
                            "dropped": len(_sent) - len(_kept)})
        except Exception:
            pass

        # 文本相关的记账已挪到出口流水线之后（_book_after_exit）
        # —— 记的必须是"用户真的看到的那句"（2026-12-14）

        # 危机/冷/被冒犯的这一轮：不管表情是谁加的（自动补的、模型自己写的），一律剥掉。
        # 放在分支派发之前，才能同时盖住 emotion_draft / fact_direct / 普通三条路。
        if final_answer and (_crisis_now or _cold_now or _sting_now):
            _stripped = strip_sticker_codes(final_answer)
            if _stripped != final_answer:
                record(
                    {
                        "event": "sticker_suppressed",
                        "reason": "crisis" if _crisis_now else ("cold" if _cold_now else "sting"),
                    }
                )
                final_answer = _stripped

        # 情感类：不再二次润色 —— 草稿本身更真，润色容易变成套话
        if (_emo_early or _sting_now) and final_answer:
            record({"event": "output_mode", "mode": "emotion_draft", "chars": len(final_answer)})
            # 情绪轮也走一遍表情预算（不然表情率会掉到 0，她的标识就没了）
            _emo_out = final_answer
            if not _sting_now:
                try:
                    import sticker_budget as _sb2

                    _since2 = 0
                    for _h2 in reversed(list(history or [])[-6:]):
                        if isinstance(_h2, dict) and _h2.get("role") == "assistant":
                            if _sb2.has_code(str(_h2.get("content") or "")):
                                break
                            _since2 += 1
                    _mode2 = "crisis" if _crisis_now else ""
                    if _sb2.should_add(task, _emo_out, since_last=_since2, mode=_mode2):
                        _emo_out = ensure_sticker(_emo_out, task)
                except Exception:
                    pass
            answer_stream = _single_stream(_emo_out)
        elif _fast_stream is not None:
            record({"event": "output_mode", "mode": "fast_stream"})
            answer_stream = _scrub_stream(
                _book_on_finish(_fast_stream, owner, str(task or ""), turn_id, _booked)
            )
        elif final_answer:
            if len(final_answer) <= FACT_ANSWER_MAX_CHARS:
                record(
                    {
                        "event": "output_mode",
                        "mode": "fact_direct",
                        "chars": len(final_answer),
                    }
                )
                _fd_out = final_answer
                if not (_crisis_now or _cold_now or _sting_now):
                    try:
                        import sticker_budget as _sb3

                        _since3 = 0
                        for _h3 in reversed(list(history or [])[-6:]):
                            if isinstance(_h3, dict) and _h3.get("role") == "assistant":
                                if _sb3.has_code(str(_h3.get("content") or "")):
                                    break
                                _since3 += 1
                        if _sb3.should_add(task, _fd_out, since_last=_since3):
                            _fd_out = ensure_sticker(_fd_out, task)
                    except Exception:
                        pass
                answer_stream = _single_stream(_fd_out)
            else:
                # 只在"用了工具"或"必须改写"时才让第二遍介入；否则草稿直接发
                _tools_used = bool(seen_calls)
                _must_rewrite = bool(
                    _guest_flag
                    or _in_group
                    or _pol
                    or any(
                        w in (task or "")
                        for w in (
                            "歌词", "下一句", "下两句", "接下去唱", "怎么唱", "原词", "下一段",
                            "来历", "以前的故事", "编号", "设定", "过去的事", "你从哪来",
                        )
                    )
                )
                if (not _CHEAP) and (_tools_used or _must_rewrite):
                    record(
                        {
                            "event": "output_mode",
                            "mode": "polish_with_draft",
                            "chars": len(final_answer),
                        }
                    )
                    answer_stream = generate_xilian_reply(
                        _task_for_prompt,
                        observations,
                        history,
                        final_answer,
                        turn_id=turn_id,
                        on_event=record,
                     behavior=_beh)
                else:
                    record(
                        {
                            "event": "output_mode",
                            "mode": "draft_direct",
                            "chars": len(final_answer),
                        }
                    )
                    # 冷的时候、被凶的时候都不补暗号
                    # （补一个 [happy] 会把冷感一秒破掉；被骂还发表情更怪）
                    # 关键词只是快路；真正判断是模型自己在 JSON 里标的 cold
                    _cold_now = _cold_now or bool(_cold_flag) or is_scolded(task)
                    if _cold_now and not _sting_now:
                        record({"event": "cold_turn"})
                    # 尾巴上的你呢？这类发球句，尽量去掉（减少压迫感）
                    _trimmed = trim_tail_question(final_answer)
                    if _trimmed != final_answer:
                        record({"event": "tail_question_trimmed"})
                        final_answer = _trimmed
                    _out = final_answer
                    # 预算：情绪高点 / 他先发表情 / 连续两轮没带 才补
                    try:
                        import sticker_budget as _sb

                        _since = 0
                        for _h in reversed(list(history or [])[-6:]):
                            if isinstance(_h, dict) and _h.get("role") == "assistant":
                                if _sb.has_code(str(_h.get("content") or "")):
                                    break
                                _since += 1
                        _no_sticker = not _sb.should_add(
                            task, _out, since_last=_since, mode=("cold" if _cold_now else "")
                        )
                    except Exception:
                        _no_sticker = False
                    _no_sticker = _no_sticker or _sting_now or _cold_now or _crisis_now
                    if _crisis_now:
                        import re as _re_x

                        _out = _re_x.sub(r"\[[a-z_]+\]", "", _out).strip()
                        record({"event": "sticker_suppressed", "reason": "crisis"})

                    if _cold_now:
                        import re as _re_s

                        _out = _re_s.sub(r"\\[[a-z_]+\\]", "", _out).strip()
                        record({"event": "sticker_suppressed", "reason": "scolded"})
                    answer_stream = _single_stream(_out if _no_sticker else ensure_sticker(_out, task))
        else:
            record({"event": "output_mode", "mode": "polish_from_observations"})
            answer_stream = generate_xilian_reply(
                task, observations, history, None, turn_id=turn_id, on_event=record, image=image, think=_think
            , behavior=_beh)

        record(
            {
                "event": "turn_end",
                "status": state["status"],
                "steps": state["steps"],
                "tools_called": len(seen_calls),
                "heavy": (retrieval or {}).get("heavy") or None,
                "elapsed_ms": int((time.time() - started) * 1000),
            }
        )
        try:
            import turn_state as _ts

            _ts.record(
                owner=owner or "local",
                session_id=session_id or "",
                turn_id=turn_id or "",
                status=state.get("status"),
                steps=state.get("steps"),
                tools=len(seen_calls),
                elapsed_ms=int((time.time() - started) * 1000),
                cold=bool(locals().get("_cold_now")),
                tired=bool(locals().get("_self_tired")),
                consistency=state.get("consistency") or [],
            )
        except Exception as _exc_ts:
            get_logger().debug("turn_state 写入失败（忽略）：%s", _exc_ts)
        # ---- 输出后处理 ----
        # 只有"必须改写整段"的场景才缓存全文；其余情况保持流式，边收边吐。
        _lyric_q = bool(task) and any(
            w in task for w in ("歌词", "下一句", "下两句", "接下去唱", "怎么唱", "原词", "下一段")
        )
        _lore_q = bool(task) and any(
            w in task for w in ("来历", "以前的故事", "编号", "设定", "过去的事", "你从哪来")
        )
        _promise_trim_needed = False
        try:
            import promise_limit as _pl5

            _promise_trim_needed = (not _pl5.is_explicit(task)) and (not _pl5.may_mention())
        except Exception:
            _promise_trim_needed = False

        _quote_risky = _quote_needs_buffer(str(locals().get("final_answer") or ""))
        _need_buffer = bool(
            _guest_flag or _in_group or _pol or _promise_trim_needed
            or _lyric_q or _lore_q or _quote_risky
        )

        # 一致性守卫只在"有风险"的轮次强制缓冲：
        # 冷/倦/拒绝/称呼/禁词 —— 这些正是润色可能改软、改甜、改口的地方。
        # 普通直发轮次没有第二遍改写，不需要为它牺牲流式。
        _draft_text = str(locals().get("final_answer") or "")
        _consistency_risky = bool(
            # 只要这一轮可能走第二遍润色，就必须缓冲后过守卫
            locals().get("_tools_used")
            or locals().get("_must_rewrite")
            or locals().get("_cold_now")
            or locals().get("_self_tired")
            or locals().get("_title_asked")
            or any(w in _draft_text for w in ("不聊", "不接", "不答应", "不想说", "这个不"))
            or any(w in _draft_text for w in ("专属", "灵魂伴侣", "主人"))
        )

        if _emo_ctx:
            try:
                _cur_emo = "".join(str(x) for x in answer_stream)
                answer_stream = _single_stream(_strip_her_day_claims(_cur_emo, task))
            except Exception:
                pass

        if not _need_buffer and not _consistency_risky:
            # 只做"读"的副作用：记录本轮是否提了约定（不改文本、不影响延迟）
            def _after_stream(text: str) -> None:
                try:
                    import promise_limit as _plc

                    if text and (not _plc.is_explicit(task)) and any(
                        k in text for k in ("答应过", "上次说", "欠你", "小时候的事", "说好要")
                    ):
                        _plc.record_mention()
                except Exception:
                    pass

            def _after_progress(text: str) -> None:
                try:
                    import promise_cleanup as _pc3

                    _pc3.bump_by_text(text or "")
                except Exception:
                    pass

            answer_stream = _tap_stream(answer_stream, _after_stream)
            answer_stream = _tap_stream(answer_stream, _after_progress)
            # 记忆回访的记账（流式那条路）
            try:
                if locals().get("_recall_item"):
                    import memory_recall as _mr3

                    answer_stream = _tap_stream(
                        answer_stream,
                        lambda _t4: _mr3.confirm_by_text(_t4, _recall_item),
                    )
            except Exception:
                pass
            # 读完提问的确认（流式那条路也要能记账）
            try:
                import book_ask as _ba4

                _ask_item_fast = _ba4.stash_pop()
                if _ask_item_fast:
                    import stream_guard as _sg4

                    _mk = ("？", "?", "想听听", "你觉得", "怎么看", "吗", "呢")
                    _bw = ("书", "章", "读", "苏菲", "小王子", "命运", "那句")

                    def _cf_fast(_t2: str) -> None:
                        if any(m in _t2 for m in _mk) and any(w in _t2 for w in _bw):
                            _ba4.confirm(_ask_item_fast)

                    answer_stream = _sg4.on_finish(answer_stream, _cf_fast)
            except Exception:
                pass
            # 记账：流式直出这条路没有走出口缓冲，也要记（一轮只记一次）
            if final_answer:
                _book_once(owner, final_answer, str(task or ""), turn_id, _booked)
            else:
                answer_stream = _book_on_finish(
                    answer_stream, owner, str(task or ""), turn_id, _booked
                )

            return {
                "answer_stream": answer_stream,
                "trace": trace,
                "status": state["status"],
                "turn_id": turn_id,
                "streamed": True,
            }

        # 需要改写：这时才把整段收下来
        # 额度用满时：把这轮里主动提约定的句子删掉（明确问起的除外）
        if _promise_trim_needed:
            try:
                import promise_limit as _pl5b

                _a5 = "".join(str(x) for x in answer_stream)
                _trimmed = _pl5b.trim_mentions(_a5)
                answer_stream = _single_stream(_trimmed if _trimmed else _a5)
            except Exception:
                pass

        # 承诺计数（流已被读完，这里只是读文本）
        try:
            import promise_limit as _pl3

            _ans_s = "".join(str(x) for x in answer_stream)
            # 出口一致性：润色可能把拒绝改软、把冷改甜、把「伙伴」改成「专属」。
            # 只做高置信的几条；命中就退回草稿（草稿的事实和立场更稳）。
            try:
                import consistency as _cons

                _fixed, _viol = _cons.apply(
                    final_answer,
                    _ans_s,
                    cold=bool(locals().get("_cold_now")),
                    tired=bool(locals().get("_self_tired")),
                )
                if _viol:
                    record({"event": "consistency_fallback", "rules": _viol})
                    state["consistency"] = _viol
                    _ans_s = _fixed
            except Exception as _exc_cons:
                get_logger().debug("一致性检查失败（放行）：%s", _exc_cons)
            # 关系：这轮她真的拒了称呼 → 记成 refused，下一轮还记得（不用模型自报）
            try:
                import relationship as _rel2

                _title2 = _rel2.observe_title(owner or "local", task_full)
                if _title2 and _rel2.looks_like_refusal(_ans_s):
                    _rel2.mark_refused(owner or "local", _title2)
            except Exception as _exc_rel2:
                get_logger().debug("关系拒绝记录失败（忽略）：%s", _exc_rel2)
            answer_stream = _single_stream(_ans_s)
            if _ans_s and (_pl3.is_explicit(task) is False) and any(
                k in _ans_s for k in ("答应过", "上次说", "欠你", "小时候的事", "说好要")
            ):
                _pl3.record_mention()
        except Exception:
            pass

        # 话题消音：把含"说太多次"话题的句子丢掉（这条不受流式影响，按句处理）
        try:
            import topic_mute as _tm3
            import stream_guard as _sg6

            if _tm3.muted(owner or "local"):
                _mw = [w for m in _tm3.muted(owner or "local") for w in _tm3.TOPICS.get(m, ())]

                def _drop_muted(seg: str) -> str:
                    return "" if any(w in seg for w in _mw) else seg

                answer_stream = _sg6.apply(answer_stream, _drop_muted)
        except Exception:
            pass

        # 记忆回访：她真的提了才记账
        try:
            if locals().get("_recall_item"):
                import memory_recall as _mr2
                import stream_guard as _sg5

                answer_stream = _sg5.on_finish(
                    answer_stream,
                    lambda _t3: _mr2.confirm_by_text(_t3, _recall_item),
                )
        except Exception:
            pass

        # ---------- 出口处理 ----------
        # 只有在"确实需要改写"的情况下才缓冲；否则原样流出去
        _need_buf = False
        try:
            _lyr_q2 = any(
                w in (task or "")
                for w in ("歌词", "那句", "原句", "引号", "怎么唱", "下一句", "唱")
            )
            _lore_q2 = any(
                w in (task or "")
                for w in ("来历", "你是谁", "以前", "过去", "故事里", "设定", "无漏净子", "德谬歌")
            )
            import care_tier as _ct3

            _amb2 = _ct3.danger_level(task or "") == "ambiguous"
            _spicy_lv = 0
            try:
                import boundary as _bnd_lv

                _spicy_lv = int(_bnd_lv.level(owner or "local"))
            except Exception:
                _spicy_lv = 0
            _need_buf = bool(
                _lyr_q2
                or _lore_q2
                or _amb2
                or _guest_flag
                or _in_group
                or _pol
                or _pending_next_lines
                or _spicy_lv >= 2
                or locals().get("_quote_risky")
            )
        except Exception:
            _need_buf = True  # 判断不出来就保守缓冲，安全优先

        if _need_buf:
            try:
                _out = "".join(str(x) for x in answer_stream)
            except Exception:
                _out = ""
            # 出口这一节：8 道改写，每道都记一笔（stage 只记账，不改内容）
            _raw_out = _out
            _stages, _stage = _make_stage_log()
            # ① 模糊伤情：去掉报警类句子
            try:
                import care_tier as _ct4

                if _ct4.danger_level(task or "") == "ambiguous":
                    _sents = [s for s in _ct4._sentences(_out) if not _ct4.EMERGENCY_PAT.search(s)]
                    _out = _stage("care_trim", _out, "".join(_sents).strip() or _out, "模糊伤情·删报警句")
                else:
                    _stage("care_trim", _out, _out, "病句：伤情不是 ambiguous", skip=True)
            except Exception:
                pass
            # ② 歌词/引文：编造就拦
            try:
                import lyric_guard as _lg2

                if any(w in (task or "") for w in ("歌词", "那句", "原句", "引号", "怎么唱", "下一句", "唱")):
                    _out = _stage("lyric_guard", _out, _lg2.guard(task, _out), "歌词/引文编造拦截")
                else:
                    _stage("lyric_guard", _out, _out, "没问歌词", skip=True)
            except Exception:
                pass
            # ②.5 书里的引文：歌词/书摘库都没收录的「引文」改说"大意是"，
            #      不许把转述冒充成原文（2026-12-14：狐狸那句先引后认错）
            try:
                import quote_guard as _qg3

                _q_text, _q_changed = _qg3.guard(_out, task or "", history or [])
                if _q_changed:
                    _out = _stage("quote_guard", _out, _q_text, f"引文库外×{len(_q_changed)}→大意是")
                    record({"event": "quote_paraphrased", "n": len(_q_changed)})
                else:
                    _stage("quote_guard", _out, _out, "引文都在库里", skip=True)
            except Exception:
                pass
            # ③ 访客/群聊：去掉私事
            try:
                if _guest_flag or _in_group:
                    _out = _stage("guest_scrub", _out, _gm2.scrub_answer(_out), "访客/群聊脱敏")
                else:
                    _stage("guest_scrub", _out, _out, "不是访客/群聊", skip=True)
            except Exception:
                pass
            # ④ 来历：清掉"想念/记得"这类越界说法
            try:
                if any(
                    w in (task or "")
                    for w in ("来历", "你是谁", "以前", "过去", "故事里", "设定", "无漏净子", "德谬歌")
                ):
                    _out = _stage("lore_clean", _out, _clean_lore_answer(_out, task), "问来历·删元信息·截 150 字")
                else:
                    _stage("lore_clean", _out, _out, "没问来历", skip=True)
            except Exception:
                pass
            # ⑤ 政治：弱表态就换中性
            try:
                if _pol:
                    import safety as _sf2

                    if _sf2.has_stance(_out):
                        _out = _stage("political", _out, _sf2.deflect(), "弱表态→中性")
                        record({"event": "political_block", "level": "weak_replaced"})
                    else:
                        _stage("political", _out, _out, "政治话题但没有表态", skip=True)
                else:
                    _stage("political", _out, _out, "不是政治话题", skip=True)
            except Exception:
                pass
            # ⑥ "下两句"兜底
            try:
                if _pending_next_lines and not any(
                    _x[:6] in _out for _x in _pending_next_lines
                ):
                    import random as _rnd3

                    _lead = _rnd3.choice(["接着是——", "接下来是——", "后面是——"])
                    _out = _stage(
                        "next_lines",
                        _out,
                        _lead + "「" + "」「".join(_pending_next_lines) + "」♪",
                        "她没接上，脚本替她补引文",
                    )
                else:
                    _stage("next_lines", _out, _out, "没有待补的下两句", skip=True)
            except Exception:
                pass
            # 第 3 档起：句子还太软就改冷（她底色太温柔，光靠提示词压不住）
            try:
                _flirt_now = isinstance(decision, dict) and decision.get("flirt") is True
                if _spicy_lv >= 2 and _out and _flirt_now:
                    _soft = sum(1 for w in ("呀", "啦", "哦", "嘛", "呢") if w in _out)
                    if _soft >= 2 and len(_out) > 18:
                        _out = _stage(
                            "cold_rewrite",
                            _out,
                            _cold_rewrite(_out),
                            f"第 {_spicy_lv} 档·软语气词 ×{_soft}",
                        )
                    else:
                        _stage("cold_rewrite", _out, _out, f"第 {_spicy_lv} 档但不够软", skip=True)
                else:
                    _stage(
                        "cold_rewrite",
                        _out,
                        _out,
                        "这一轮不是在越界（档位只对当轮生效）",
                        skip=True,
                    )
            except Exception:
                pass
            # 歌词核对：她引用的话必须和库里一字不差；有出入就用库里的原文
            try:
                if locals().get("_ly_hint") and _out:
                    import re as _re_ly
                    import lyrics as _lyv

                    _quotes = _re_ly.findall(r"「([^」]{2,40})」", _out)
                    _db = _lyv.all_lines_text() if hasattr(_lyv, "all_lines_text") else ""
                    if _quotes and _db:
                        _bad = [q.strip() for q in _quotes if q.strip() not in _db]
                        if _bad:
                            _out = _stage(
                                "lyrics_fixup",
                                _out,
                                locals().get("_ans_ly") or _out,
                                f"引文与库不符 ×{len(_bad)}·换回原文",
                            )
                            record({"event": "lyrics_fixup", "n": len(_bad)})
                        else:
                            _stage("lyrics_fixup", _out, _out, "引文与库一致", skip=True)
                    else:
                        _stage("lyrics_fixup", _out, _out, "没有引号内容", skip=True)
                else:
                    _stage("lyrics_fixup", _out, _out, "这一轮没给歌词提示", skip=True)
            except Exception:
                pass

            # 记账：这一轮 8 道里，哪几道真的动了手
            try:
                record(
                    {
                        "event": "output_pipeline",
                        "mode": "buffer",
                        "original_chars": len(_raw_out),
                        "final_chars": len(_out),
                        "hits": [s["s"] for s in _stages if s.get("hit")],
                        "stages": _stages,
                    }
                )
            except Exception:
                pass

            # 三段对照落盘（抽样；改动幅度大或解析失败时强制落）
            try:
                import turn_dump as _td

                _big = len(_raw_out) and abs(len(_out) - len(_raw_out)) >= max(
                    20, int(0.4 * len(_raw_out))
                )
                _td.maybe_dump(
                    turn_id,
                    prompt=_dump_ctx.get("prompt") or "",
                    draft=locals().get("final_answer") or "",
                    final=_out,
                    stages=_stages,
                    session_id=session_id,
                    owner=owner,
                    mode_name="buffer",
                    force=bool(_big or state.get("status") in ("parse_failed",)),
                )
            except Exception:
                pass

            # 记账：用出口流水线之后的最终文本（用户真的看到的那句）
            _book_once(owner, _out, str(task or ""), turn_id, _booked)

            answer_stream = _single_stream(_out)
        else:
            # 没走缓冲：流式直出，按原文本记账
            _book_once(owner, final_answer, str(task or ""), turn_id, _booked)

        # 读完提问：她真的问了（有问号且提到书）才算问过；不阻塞流式
        try:
            _ask_item_out = None
            try:
                import book_ask as _ba3

                _ask_item_out = _ba3.stash_pop()
            except Exception:
                _ask_item_out = None
            if _ask_item_out:
                import book_ask as _ba2
                import stream_guard as _sg3

                def _confirm_if_asked(_txt: str) -> None:
                    _markers = ("？", "?", "想听听", "你觉得", "怎么看", "吗", "呢")
                    if not any(m in _txt for m in _markers):
                        return
                    if not any(
                        w in _txt for w in ("书", "章", "读", "苏菲", "小王子", "命运", "那句")
                    ):
                        return
                    _ba2.confirm(_ask_item_out)

                answer_stream = _sg3.on_finish(answer_stream, _confirm_if_asked)
        except Exception:
            pass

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
            "answer_stream": _single_stream(apology_line()),
            "trace": trace,
            "status": "error",
            "turn_id": turn_id,
            "error": str(exc),
        }
