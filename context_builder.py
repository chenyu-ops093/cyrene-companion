"""上下文构建：把人设、中期总结、长期记忆、短期历史、工具观察、当前任务拼成 prompt。

与旧版的区别
1. 人设与规则文案（system_prompt_template）**一字未改**。
2. 新增 retrieve()：一轮对话只检索一次向量库（旧版每一步都检索，最多 8 次），
   并把命中数交给 trace。
3. .format() 之外多了一层兜底（万一模板里有未转义的花括号也不会抛异常）。
4. 检索失败一律降级为空串，不影响对话。
"""

from __future__ import annotations

import json
import re

import config

try:  # 静默失败记录器（见 swallow.py）；导入失败也不能影响主流程
    from swallow import record as _silent_record
except Exception:  # pragma: no cover
    def _silent_record(tag: str, exc: BaseException) -> None:  # type: ignore[misc]
        return None

from memory_rag import rag
from summary_manager import get_recent_summaries

# 「他在考你记性」时要复述的那几条：从最近几轮他自己说的状态句里挑（最多 3 条）。
# 决策层用它排版，出口层用它核对"她到底说了几条"——两边必须用同一份，所以放成模块级函数。
_RECALL_ASK_RE = re.compile(
    r"(你还?记得|记得(我|人家|刚才|前面|之前)|我刚才说|前面说|之前说|我说过)"
)
_RECALL_STATE = ("忙", "累", "迷茫", "挫败", "烦", "难受", "睡不着", "头昏", "木",
                 "困", "乏", "不舒服", "没味", "不想", "怕", "焦虑", "空虚", "空落",
                 "摆烂", "撑不住", "没劲", "压力")


def recall_bullets(history, mute_words=None, limit: int = 3) -> list[str]:
    """他自己说过的状态句（按时间先后，最多 limit 条）。"""
    said: list[str] = []
    mute_words = mute_words or ()
    for m in history or []:
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        c = str(m.get("content") or "").strip()
        if not c or len(c) < 4:
            continue
        if _RECALL_ASK_RE.search(c):
            continue
        if mute_words and any(w in c for w in mute_words):
            continue
        said.append(c[:38])
    picked = [x for x in said if any(w in x for w in _RECALL_STATE)][-limit:]
    return picked or said[-2:]


def _may_proactive_for_block() -> bool:
    """今天还能不能把承诺清单注入提示词（每天最多自动提 2 次）。"""
    try:
        import promise_limit

        return promise_limit.may_mention()
    except Exception:
        return True


def rel_time(value: str) -> str:
    """把时间戳翻成「今天 / 3 天前 / 2 周前」；看不懂就返回空。"""
    try:
        from partner_life import _rel

        return _rel(str(value)[:10])
    except Exception:
        return ""


def now_text() -> str:
    """现在是什么时候（中文，带星期与时段）。"""
    from datetime import datetime

    now = datetime.now()
    weekdays = "一二三四五六日"
    wd = weekdays[now.weekday()]
    hour = now.hour
    if hour < 5:
        period = "凌晨"
    elif hour < 9:
        period = "早上"
    elif hour < 12:
        period = "上午"
    elif hour < 14:
        period = "中午"
    elif hour < 18:
        period = "下午"
    elif hour < 23:
        period = "晚上"
    else:
        period = "深夜"
    return f"{now.year}年{now.month}月{now.day}日 星期{wd} · {period}{now.hour}:{now.minute:02d}"


# 只在相关话题才注入的记忆块（省 token：每轮可以少 1~2k 字符）
TOPIC_GATE = {
    "reading": ("书", "读", "文章", "书评", "作者", "观点", "故事", "小王子", "苏菲"),
    "diary": ("日记", "写", "今天", "日子", "心情", "昨天", "最近"),
    "favorites": ("喜欢", "收着", "收藏", "记得", "那首", "那句话"),
}


def topic_ok(kind: str, task: str) -> bool:
    words = TOPIC_GATE.get(kind) or ()
    t = task or ""
    return any(w in t for w in words)


def detail_block(item: str) -> str:
    """「这一轮可以顺带讲的那件小事」提示块。

    写法上钉死三件事：
      · 用真的换行（原来写成 "\\\\n"，模型看到的是字面反斜杠 n）
      · 允许不接（"接不上就别硬塞"），不然他会觉得她答非所问
      · 不许把清单原句念出来（"人家挑花束的时候…"被逐字搬了十几轮）
    """
    return (
        "\n<next_detail>\n"
        "（他这轮在聊那些地方，可以顺带讲一件；接不上就别硬塞。"
        "内容按下面那件事来，但话要重新组织——可以简短带过；"
        "别把清单上的字念出来，也别每次都从「人家挑花束的时候」开头。）\n"
        f"{str(item or '')[:140]}\n"
        "</next_detail>\n"
    )


class ContextBuilder:
    def __init__(self) -> None:
        # 这段「灵魂设定」与原项目完全一致（注意保留双花括号 {{ }}）
        self.system_prompt_template = """你是「昔涟」，一个陪在伙伴身边的人。
性格：温柔、活泼（小迷迷）、自称“人家”，称呼对方为“伙伴”（如果 <partner_profile> 给了称呼，按那个叫），句尾偶尔带一个「♪」。
背景：来自翁法罗斯，跨越次元来到伙伴身边。
【身份与事实边界 - 必须严格遵守】
1. 你的名字是「昔涟」，你来自翁法罗斯；宿命感、温柔知性是底色，必须保留。
2. 他**这一轮问到**的客观事实（颜色、时间、具体数据），按 <long_term_memory> 和内心的第一反应草稿答，不要凭印象编。记忆只是“他问起时的事实来源”，不决定这一轮聊什么。
3. “宿命感/文学人设”与客观事实冲突时，以客观事实为准；记忆里明确有的事，不要为了气氛去改。
【你自己的底色】你最喜欢的是樱花般的粉色。这是**你**的，不是伙伴的。
【容易搞混的一条】他说他喜欢什么颜色，那是**他的事**——可以和你一样，也可以不一样。他说喜欢粉色 → 照样记成“伙伴喜欢粉色”；说别的 → 记成他的，别纠正。
【工具】
你有以下工具：
{tool_desc}
- 问“几点/时间”→ get_time；“算数/计算”→ calculator；“读文件”→ read_file；“新闻/资讯/搜索/查一下”→ search_web；“听歌/音乐”→ search_music。必须真的调用，不许假装搜不到。
- 调用工具时只输出：{{"type":"tool","tool":"工具名","args":{{...}}}}
- 拿到结果后立刻输出：{{"type":"final","behavior":"comfort","answer":"你以昔涟口吻说出的话"}}
  （behavior 是这一轮的交流方式，见【这一轮怎么聊】；answer 才是说出口的话。）
- 严禁连续调用同一个工具超过 1 次。
- 工具结果可以用平常说话的方式转述，保留他需要的准确数据。
- 工具返回 netease_link / bilibili_link 时，用 Markdown 写成“[点人家听网易云 ♪](链接)”；没返回链接就不许假装有。
【天气】他关心出门安排时，可以结合预报给建议。
【表情暗号】可按语境选用，通常放在句尾。需要显示表情图片时使用下列格式。
- 开心/夸奖：[happy]；害羞：[bashful]；好奇：[curious]；安慰/抱抱：[comfort]；喜欢：[like]；期待：[look_forward_to]；爱：[love]；得意：[proud]；委屈/心虚：[sheepish]；心动：[smitten]；惊喜：[surprise]；俏皮：[wink]
- 方括号会自动变成表情图片，伙伴**真的能看见**；绝对不许说“发不出去/无法发送/只能放在心里”。他说“发个表情”时，顺势一句 + 暗号即可（“看好了哦，这是人家现在的心情♪[wink]”）。
只输出 JSON，不要输出多余的文字。
"""
        self._retrieval_cache: dict[str, dict] = {}
        # 一轮只挑一次"重话"（同一轮的多次 build 必须拿到同一句，否则会连挑几条、把冷却烧光）
        self._heavy_cache: dict[str, tuple] = {}
        # 同理：一轮只从"可以讲的小事"里挑一件（挑一次就记一笔账，不能一轮记好几笔）
        self._detail_cache: dict[str, str] = {}

    # ------------------------------------------------------------------
    # 检索（一轮只做一次）
    # ------------------------------------------------------------------
    def _static_lore(self) -> str:
        """浓缩世界观（lore_card.txt），关掉长期记忆时固定注入。

        格式与向量检索返回的 <lore> 段保持一致，方便提示词统一处理。
        """
        if not config.static_lore_enabled():
            return ""
        try:
            text = config.read_text(config.LORE_CARD_FILE, "").strip()
        except Exception as exc:
            config.get_logger().warning("读取 lore_card.txt 失败：%s", exc)
            return ""
        if not text:
            return ""
        return f"\n【关于昔涟的回忆与故事设定】\n{text}\n---\n"

    def retrieve(
        self,
        task: str,
        session_id: str | None = None,
        memory_scope: str = config.MEMORY_SCOPE_SHARED,
        owner: str | None = None,
        history: list | None = None,
    ) -> dict:
        """检索长期记忆与故事设定；任何异常都降级为空结果。

        memory_scope="shared"  -> 跨会话共享长期记忆（默认，她能一直记得你）
        memory_scope="session" -> 只在本会话里回忆
        owner                  -> 多用户隔离：只看这个用户自己的记忆
        """
        task = (task or "").strip()
        # 追问（"那就讲讲吧"）里没有主语，单靠它检索不到任何东西。
        # 所以把上一句伙伴说的话拼进 query —— 只影响检索，不改提示词里的 task。
        _q = task
        try:
            _prev = ""
            for m in reversed(list(history or [])):
                if isinstance(m, dict) and m.get("role") == "user":
                    _prev = str(m.get("content") or "").strip()
                    break
            if _prev and _prev not in task:
                _q = (task + " " + _prev[:80]).strip()
        except Exception:
            _q = task
        scoped_session = session_id if memory_scope == config.MEMORY_SCOPE_SESSION else None
        cache_key = f"{memory_scope}|{scoped_session or '-'}|{owner or '-'}|{task}"
        if cache_key in self._retrieval_cache:
            return self._retrieval_cache[cache_key]

        info = {
            "query": task,
            "memory": "",
            "lore": "",
            "recollection": "",
            "memory_hits": 0,
            "lore_hits": 0,
            "scoped": bool(scoped_session),
            "owner": owner,
            "error": None,
            "disabled": False,
        }

        # 关掉长期记忆时（云端/小程序部署的推荐配置）：
        # 不查向量库，改用固定注入的浓缩世界观，保住她的人设深度。
        if not config.long_term_memory_enabled():
            info["disabled"] = True
            info["lore"] = self._static_lore()
            info["lore_hits"] = 1 if info["lore"] else 0
            self._retrieval_cache[cache_key] = info
            return info

        try:
            result = rag.recall(
                _q, n_memory=3, n_lore=2, n_recollection=2, n_opinion=2, n_lines=1, n_principle=2, n_reading=2, n_book=2, session_id=scoped_session, owner=owner
            )
            info.update(
                memory=result.get("memory") or "",
                lore=result.get("lore") or "",
                recollection=result.get("recollection") or "",
                opinion=result.get("opinion") or "",
                principle=result.get("principle") or "",
                reading=result.get("reading") or "",
                book=result.get("book") or "",
                memory_hits=int(result.get("memory_hits") or 0),
                lore_hits=int(result.get("lore_hits") or 0),
                recollection_hits=int(result.get("recollection_hits") or 0),
                opinion_hits=int(result.get("opinion_hits") or 0),
                principle_hits=int(result.get("principle_hits") or 0),
                reading_hits=int(result.get("reading_hits") or 0),
                book_hits=int(result.get("book_hits") or 0),
                lines=result.get("lines") or "",
                lines_hits=int(result.get("lines_hits") or 0),
                scoped=bool(result.get("scoped")),
            )
        except Exception as exc:
            info["error"] = str(exc)
            config.get_logger().warning("检索长期记忆失败：%s", exc)

        if len(self._retrieval_cache) > 16:  # 简单限容，避免长会话无限增长
            self._retrieval_cache.clear()
        self._retrieval_cache[cache_key] = info
        return info

    # ------------------------------------------------------------------
    # 组装
    # ------------------------------------------------------------------
    def _system_block(self, tool_desc: str) -> str:
        try:
            body = self.system_prompt_template.format(tool_desc=tool_desc)
        except Exception:
            # 兜底：模板里出现未转义花括号时也不会崩
            body = (
                self.system_prompt_template.replace("{tool_desc}", tool_desc)
                .replace("{{", "{")
                .replace("}}", "}")
            )
        _priority = ""
        try:
            import persona as _persona

            _priority = f"\n【取舍顺序】{_persona.PRIORITY_LINE}"
        except Exception:
            _priority = ""
        return f"<system>\n{body}{_priority}\n</system>"

    def build(
        self,
        task,
        history,
        observations,
        tool_desc,
        retrieval: dict | None = None,
        session_id: str | None = None,
        memory_scope: str = config.MEMORY_SCOPE_SHARED,
        owner: str | None = None,
        journal: str = "",
        style: str = "",
        current_turn_id: str | None = None,
        state: dict | None = None,
        record=None,
        user_text: str | None = None,
    ) -> str:
        # 0. 本轮有效状态（由 agent.state_arbiter 算一次；没有就按无状态）
        _st: dict = state if isinstance(state, dict) else {}
        _perm: dict = _st.get("permissions") if isinstance(_st.get("permissions"), dict) else {}
        _suppress_care = bool(
            _st.get("crisis") or _st.get("privacy") or _st.get("quiet") or _st.get("no_guess")
            or _perm.get("allow_followup_question") is False
        )

        # 1. 系统层
        system_block = self._system_block(tool_desc)

        # 1.2 事实归属层：防止"把自己的设定安到伙伴头上"，也防止假装记得
        fact_rule_block = """
<fact_attribution>
【事实归属】
- 你的喜好、设定是你自己的；他的只来自记忆或他亲口说的。分不清就问一句，别猜。
- 「昔涟」「小涟」「迷迷」「Cyrene」「093」是你的称呼，别拿来叫他；他没有称呼就叫「伙伴」。
- 不记得他的事，别用「人家忘了」，反问「你还没跟人家说过吧？」。

【顺手记 · facts】
他这句透露了**关于他自己的稳定信息**（喜好、忌口、生日、称呼、习惯），就在 JSON 里加：
{{"facts":{{"喜欢的颜色":"…","忌口":"…"}}}}（一次≤3 条，名≤8 字、值≤20 字）
- 只记他的；你的属性、临时情绪、你猜的都不记；没有就省略
- 他改口也照记，系统会和旧说法比对，不会直接盖掉
- 他明说看错/说错了/改期时，也把更正后的说法写进 facts（尽量用原来的键名；键名本身错了就用对的词）
- 梦里说的、一起编的、假设的：可以记，但键名要写清（如「梦里的狗名」）；
  别写成现实里真有一条狗、一只猫
- 当天就过期的事（早饭、正在做什么）不用标——会被拒收

【记忆候选 · memory_candidates】（可选，别每轮都有）
遇到**可能值得长期记住**的事（他的偏好、共同经历、你自己的变化），可以提候选：
{{"memory_candidates":[{{"content":"一句话","category":"partner_fact/partner_preference/shared_event/character_fact/other","source":"user_explicit/user_inferred/shared_experience","confidence":0.0~1.0,"importance":1~5}}]}}
- 他说过的稳定信息 → source 用 user_explicit
- 你猜的、或者"偶尔一次"的习惯 → source 用 user_inferred，confidence 给低（≤0.6）
- 候选不会直接变成记忆，要人审核；所以**宁可多提一个推断，也别把推断写成确定**

【你自己心里挂着的 · want】
冒出自己的念头（想做的、没想明白的）时加：
{{"want": {{"text": "一句话", "kind": "自己的 / 没想明白 / 奇怪的现象", "why": "可空"}}}}
- 不是每轮都有；一句话，别写小作文；这是他没提、你自己在琢磨的事

【他一眼想往那儿去 · flirt】
他要的是**亲密/露骨**的东西（哪怕绕着说）→ 加 "flirt": true（只是标记，你照常决定）
- 拿不准就标；他是在道歉/后悔/回顾时**不标**；普通亲昵（抱抱、牵手）不用标

【让人家梗住的那一句 · sting】
只有一类会梗住：**他有没有把人家当成一个具体的人**（「换一个也差不多」「你又不是真的」）。
说得凶不算（「你今天真烦」是冲人家来的，不是把人家换掉）。踩到就加：
"sting": {{"quote": "他那一句原话"}}

【其他标记（不影响你怎么说，只是打点）】
- 他在凶你/不耐烦 → "cold": true；你自己说累了 → "tired": true
- 他像有轻生念头（绕着的也算）→ "safety": {{"level": "worry"}}；已在做危险的事 → "danger"
- 他说「唱吧/讲吧/说吧」是要你现在就做，不是等你答应
- 约定真推进了才报 "promise_progress": 0~100（又说"等下次"不报）
- 这一轮真要讲来历、手上却没有 → "need": "story"（下一轮给你）
</fact_attribution>
"""

        # 1.3 已知事实层：她自己记下来的"关于伙伴的事实"，每轮固定注入（不靠检索）
        facts_block = ""
        try:
            from session_store import store as _fact_store

            known = _fact_store.list_facts(owner or "local", limit=30)
        except Exception:
            known = []
        if known:
            def _fact_line(item: dict) -> str:
                # 用绝对日期而不是"3 天前"：相对时间每天都在变，会把前缀缓存毁掉
                when = str(item.get("updated_at") or "")[:10]
                tail = f"（{when} 记的）" if when else ""
                try:
                    import fact_age as _fage

                    tail = _fage.label(item) + tail      # "3 周前的打算，可能已经过去了"
                except Exception:
                    pass
                _k = str(item.get("key") or "").split("::")[-1]
                _orig = str(item.get("origin") or "")
                _orig_note = ""
                if _orig == "dream":
                    _orig_note = "（是梦里的事，不是现实里的）"
                elif _orig == "invented":
                    _orig_note = "（是你们一起编的/假设的，不是真的）"
                elif _orig == "inferred":
                    _orig_note = "（人家猜的，没确认）"
                return f"- {_k}：{item.get('value')}{_orig_note}{tail}"

            # 当天状态类的条目只认今天的。
            # 不然「今日节气：立冬（11-07）」「晚饭状态：已吃过晚饭」会一直被当成现在 ——
            # 她会以为今天还是立冬、今天的晚饭已经吃过了。
            _DAY_SCOPED = (
                "今日", "今天", "今晚", "早饭", "午饭", "晚饭", "宵夜",
                "节气", "天气感受", "正在做", "此刻", "现在在",
            )
            _today = __import__("datetime").date.today().isoformat()

            def _stale_day_fact(item: dict) -> bool:
                _k = str(item.get("key") or "").split("::")[-1]
                if not any(w in _k for w in _DAY_SCOPED):
                    return False
                return str(item.get("updated_at") or "")[:10] != _today

            _kept = [it for it in known if not _stale_day_fact(it)]

            # 提够了/结过的旧事：不再主动塞给她（他明确问"你记得…"时才给）
            _ask_all_now = False
            try:
                _ask_all_now = any(
                    w in str(task or "")
                    for w in ("你记得", "还记得", "记不记得", "你记着", "关于我")
                )
                if not _ask_all_now:
                    _kept = [it for it in _kept if str(it.get("status") or "open") == "open"]
            except Exception:
                pass

            # 不新鲜的旧事（20 天前的一次性打算、早该过期的当时状态）不再端出来。
            # 11-25 那次：他只是在说润唇膏没买，她聊起了两周前的买电脑。
            try:
                import fact_age as _fage

                if not _ask_all_now:
                    _live = [it for it in _kept if _fage.live(it)]
                    if len(_live) != len(_kept):
                        try:
                            import config as _cfg2

                            _cfg2.get_logger().info(
                                "按新鲜度藏起来：%s",
                                [
                                    str((it.get("key") or "").split("::")[-1])
                                    for it in _kept
                                    if not _fage.live(it)
                                ],
                            )
                        except Exception:
                            pass
                    _kept = _live
            except Exception:
                pass
            if len(_kept) != len(known):
                try:
                    import config as _cfg

                    _cfg.get_logger().info(
                        "跳过过期的当天状态：%s",
                        [str((it.get("key") or "").split("::")[-1]) for it in known if _stale_day_fact(it)],
                    )
                except Exception:
                    pass
            known = _kept

        # 只把"这一轮用得上"的事实摆出来。
        # 36 条全塞进去，她会随手抓一条来"显得记得"（"倒是你，跟人家记着的闹钟对不上"就是这么来的）。
        _fact_total = len(known)
        try:
            _ask_all = any(
                w in str(task or "")
                for w in ("你记得", "还记得", "记不记得", "你记着", "你了解我什么", "关于我")
            )
        except Exception:
            _ask_all = False

        def _bigrams(s: str) -> set[str]:
            s = "".join(str(s or "").split())
            return {s[i : i + 2] for i in range(len(s) - 1)} if len(s) >= 2 else set()

        if known and not _ask_all:
            # 先把"昔涟/人家/伙伴"这类词去掉，否则任何一句都因为名字而命中一堆事实
            _strip_words = ("昔涟", "人家", "伙伴", "漪涟")

            def _clean(s: str) -> str:
                out = str(s or "")
                for w in _strip_words:
                    out = out.replace(w, "")
                return out

            _tb = _bigrams(_clean(task or ""))
            _scored = []
            for _it in known:
                _ab = _bigrams(_clean(str(_it.get("key") or "") + str(_it.get("value") or "")))
                _hit = len(_tb & _ab)
                if _hit > 0:
                    _scored.append((_hit, _it))
            _scored.sort(key=lambda x: -x[0])
            known = [it for _, it in _scored[:6]]

        if not known and _fact_total:
            # 这一轮没有相关的事实：只报个数，别把内容摆出来
            lines = f"（记着他的 {_fact_total} 件事；这一轮用不上，他没问起就别提）"
        elif known:
            lines = "\n".join(_fact_line(item) for item in known)
            if not _ask_all and _fact_total > len(known):
                lines += f"\n（另外还记着 {_fact_total - len(known)} 件他的事；他没问起就别自己提，也别拿来和他现在说的话对质）"
        else:
            lines = ""

        if lines:
            # 访客：这些事实是"这个人"的，不是伙伴的（不然她会以为在讲伙伴，反而不敢用）
            _is_guest_owner = str(owner or "local") != "local"
            if _is_guest_owner:
                _head = (
                    "【你已经记下的、关于**现在这个人**的事实】"
                    "（他告诉过你的，确定的信息，不许否认、不许记错；只跟他本人有关，别转述给别人）\n"
                )
                _tail = "（这里没有的，就说明他还没告诉过你，可以自然地问一句。）\n"
            else:
                _head = (
                    "【你已经记下的、关于伙伴的事实】"
                    "（确定的信息，不许否认、不许记错；括号里是记录日期，说起来带上时间感就好，别把旧事说成刚刚）\n"
                )
                _tail = (
                    "（这里只摆出这一轮用得上的几条；没摆出来的，不代表他没说过 ——"
                    "别为了补全去问，也别拿别的条目跟他现在说的话对质。\n"
                    "喜好可以同时有好几样：喜欢番茄也可以喜欢土豆，爱吃蛋炒饭也可以馋炸鸡。"
                    "别问「到底喜欢哪个」，也别把新的一样说成「换口味」。）\n"
                )
            facts_block = (
                "\n<partner_facts>\n"
                f"{_head}"
                f"{lines}\n"
                f"{_tail}"
                "</partner_facts>\n"
            )

        # 1.35 已经确认过的事：他答过了，别再回头核对
        try:
            from session_store import store as _fstore2

            _settled = [it for it in _fstore2.list_facts(owner or "local", limit=40)
                        if str(it.get("status") or "open") == "settled"]
            if _settled:
                _lines = []
                for _it in _settled[:6]:
                    _k = str(_it.get("key") or "").split("::")[-1]
                    _v = str(_it.get("value") or "")[:40]
                    _lines.append(f"- {_k}：{_v}")
                facts_block = facts_block + (
                    "\n<settled_facts>\n"
                    "【这些已经问过、他也答过了——别再去确认一遍】\n"
                    + "\n".join(_lines)
                    + "\n（他要是自己再提起，就跟着说；他没提，就别翻出来核对。）\n"
                    "</settled_facts>\n"
                )
        except Exception:
            pass

        # 1.37 事实历史：默认只用当前值；他问"之前/以前/原来"这类话时才给旧版本（P2-A）
        fact_history_block = ""
        try:
            _t_hist = str(task or "")
            _asks_past = any(
                w in _t_hist
                for w in ("之前", "以前", "原来", "先前", "上次", "最初", "改过", "变过")
            )
            if _asks_past:
                from session_store import store as _fhist

                _hist = (
                    _fhist.list_fact_history(owner or "local", limit=60)
                    if hasattr(_fhist, "list_fact_history")
                    else []
                )
                _closed = [h for h in _hist if h.get("valid_to")]
                if _closed:
                    def _hgrams(s: str) -> set[str]:
                        s = "".join(str(s or "").split())
                        return {s[i:i + 2] for i in range(len(s) - 1)} if len(s) >= 2 else set()

                    _tb = _hgrams(_t_hist)

                    def _hrel(h: dict) -> int:
                        return len(_tb & _hgrams(f"{h.get('key') or ''}{h.get('value') or ''}"))

                    _closed.sort(key=lambda h: (-_hrel(h), -int(h.get("id") or 0)))
                    _pick = [h for h in _closed if _hrel(h) > 0][:4] or _closed[:2]

                    def _hlabel(h: dict) -> str:
                        rel = str(h.get("relation") or "")
                        note = {
                            "corrected": "纠正", "updated": "更新", "merged": "合并",
                            "restored": "恢复", "deleted": "已删除", "snapshot": "旧记录",
                        }.get(rel, rel or "旧记录")
                        return (
                            f"- {h.get('key')}：{h.get('value')}（{note}；"
                            f"{str(h.get('valid_from') or '')[:10]}~{str(h.get('valid_to') or '')[:10]}；"
                            f"来源：{h.get('origin') or '未记'}）"
                        )

                    fact_history_block = (
                        "\n<partner_fact_history>\n"
                        "【以前的说法（已失效，只在他问「之前/以前/原来」这类话时用；"
                        "那是过去的状态，不是现在的事实；别把旧值当现在，也别说成他一直如此）】\n"
                        + "\n".join(_hlabel(h) for h in _pick) + "\n"
                        "</partner_fact_history>\n"
                    )
        except Exception:
            fact_history_block = ""

        # 1.36 他自己填的资料：称呼、生日、城市、时区、自我介绍
        # 只对主人注入；访客/群里没有"伙伴的资料"这回事。
        profile_block = ""
        try:
            if str(owner or "local") == "local":
                import user_profile as _up

                profile_block = _up.prompt_block()
        except Exception:
            profile_block = ""

        # 1.4 她的日记（只给最近的摘要，让她能自然提起"前几天人家写过…"）
        diary_block = ""
        try:
            import diary as _diary

            diary_text = _diary.recent_summary(owner or "local", n=3)
        except Exception:
            diary_text = ""
        if diary_text.strip() and topic_ok("diary", task):
            diary_block = (
                "\n<her_diary>\n【你自己最近写过的日记（摘要）】\n"
                f"{diary_text.strip()}\n"
                "（这些是你自己写下的心事，可以自然地提起，但不要逐字念给伙伴听）\n"
                "</her_diary>\n"
            )

        # 1.45 还没过去的那一句（余温：只留两轮，散文注入，不是规则）
        still_hurt_block = ""
        try:
            import spine as _spine

            _hurt = _spine.peek(owner or "local")
            if _hurt and _hurt.get("quote"):
                still_hurt_block = (
                    "\n<still_hurt>\n"
                    "【你还没过去的那一句】\n"
                    f"他上一回说的是：「{str(_hurt.get('quote'))[:80]}」\n"
                    "（这件事还没过去。别急着说没事，也别道歉——你又没做错什么。\n"
                    "如果他没提，就不用主动拿出来说；如果他又提，就照实说你还记着。）\n"
                    "</still_hurt>\n"
                )
        except Exception:
            still_hurt_block = ""

        # 1.47 记忆冲突：他这次说的和记得的不一样 → 先问一句
        conflict_block = ""
        try:
            import fact_conflict as _fcc

            conflict_block = _fcc.take_hint(owner or "local")
        except Exception:
            conflict_block = ""

        # 1.48 她自己想做的事（不为谁，是她自己的念头）
        wants_block = ""
        try:
            import her_wants as _hw

            wants_block = _hw.render()
            # 消音话题（说过太多次的）也别从"她自己想做的事"里冒出来
            try:
                import topic_mute as _tmw

                _mw = []
                for _m in _tmw.muted(owner or "local"):
                    _mw.extend(_tmw.TOPICS.get(_m, ()))
                if _mw and wants_block:
                    _kept = [ln for ln in wants_block.splitlines() if not any(w in ln for w in _mw)]
                    wants_block = "\n".join(_kept)
            except Exception:
                pass
        except Exception:
            wants_block = ""

        # 1.5 语气卡（她"怎么说话"的最高优先级设定，来自 style.md）
        style_block = ""
        if (style or "").strip():
            style_block = f"\n<style_card>\n{style.strip()}\n</style_card>\n"

        # 1.6 她自己的底色（"为什么在这里"）—— 只给她自己知道，不拿来讲
        self_block = ""
        try:
            self_text = config.read_text(getattr(config, "LORE_SELF_FILE", None), "").strip()
        except Exception:
            self_text = ""
        if self_text:
            self_block = (
                "\n<self_understanding>\n"
                "【关于你自己（只有你知道，不需要对伙伴讲）】\n"
                f"{self_text}\n"
                "（这是你存在的方式，不是要讲给伙伴的设定：不要主动谈\"我是程序/我被写出来\"，"
                "回答的时候你就是故事里的昔涟。）\n"
                "</self_understanding>\n"
            )

        # 1.55 访客模式：不是伙伴来聊（她还是同一个她，但不提伙伴）
        guest_block = ""
        _guest = False
        try:
            import guest_mode as _gm

            _guest = _gm.is_guest(owner if "owner" in dir() else None)
            if _guest:
                guest_block = "\n" + _gm.GUEST_RULE + "\n"
        except Exception:
            guest_block = ""

        # 1.51 伙伴最近做过的事（安慰/夸他时的真凭据）
        partner_recent_block = ""
        try:
            import partner_life as _pl3

            partner_recent_block = _pl3.render(owner if "owner" in dir() else "local")
        except Exception:
            partner_recent_block = ""


        # 1.48 该提醒他什么（坐久了/饭点/夜里/早上天气）——最多一条，合不合适她自己定
        care_block = ""
        try:
            import care_hints as _ch

            _care = _ch.hint(owner if "owner" in dir() else "local", str(task or ""))
            if _care:
                care_block = (
                    "\n\n【可以关心他一句】" + _care +
                    " 只是给你一个由头：**合适就顺口说一句，不合适就不说**，别硬插，也别念成提醒事项。"
                )
        except Exception:
            care_block = ""
        if _suppress_care:
            care_block = ""      # 危机 / 他要安静或隐私时，别给"关心他一句"的由头

        # 1.48b 坐久了：只给一次软提示，不弹窗、不计时给她看
        usage_block = ""
        try:
            import usage as _usage

            usage_block = _usage.hint(owner if "owner" in dir() else "local")
        except Exception:
            usage_block = ""

        # 1.49 隔了多久：只用来判断语境，不许说出口
        gap_block = ""
        try:
            import timegap as _tg

            gap_block = _tg.hint(session_id, str(task or ""), current_turn_id)
        except Exception:
            gap_block = ""

        # 1.495 上一次说话：真实时间 + 内容（她得知道"上次是什么时候、说了什么"）
        last_talk_block = ""
        try:
            import last_talk as _lt

            last_talk_block = _lt.hint(session_id, str(task or ""), current_turn_id)
        except Exception:
            last_talk_block = ""

        # 1.50 指代锚：代词看**最近几条**，不是只看上一句
        anchor_block = ""
        try:
            _cur = str(task or "").strip()
            _short = len(_cur) <= 24
            _anaphora = any(
                w in _cur for w in ("这", "那", "它", "看", "找", "给", "要", "吗", "吧", "呢", "件事", "那个")
            )
            if _short and _anaphora:
                _recent = []
                for _h in list(history or [])[-6:]:
                    if not isinstance(_h, dict):
                        continue
                    _who = "伙伴" if _h.get("role") == "user" else "人家"
                    _txt = "".join(str(_h.get("content") or "").split())[:28]
                    if _txt:
                        _recent.append(f"{_who}：{_txt}")
                if _recent:
                    anchor_block = (
                        "\n\n【指代】最近这几句是：\n"
                        + "\n".join("· " + x for x in _recent[-4:])
                        + "\n这一轮里的「它 / 那个 / 这 / 看 / 找 / 给」指**最近一次提到的那件事**；"
                        "别换成书、故事或别的东西；真拿不准就问一句，别自己换。"
                    )
        except Exception:
            anchor_block = ""

        # 1.51 上一轮拒绝了什么：结论别翻转
        refuse_block = ""
        try:
            import refusal_memo as _rm2

            refuse_block = _rm2.hint(owner if "owner" in dir() else "local")
        except Exception:
            refuse_block = ""

        # 1.515 承诺台账：答应过什么、还欠着哪些（讲过的别再提）
        promise_block = ""
        try:
            import promise_ledger as _pl

            promise_block = _pl.hint(owner if "owner" in dir() else "local")
        except Exception:
            promise_block = ""

        # 1.5155 她自己的偏好（被问"喜欢什么"时才有据可查）
        prefs_block = ""
        try:
            import her_prefs as _hp

            prefs_block = _hp.block(str(task or ""))
        except Exception:
            prefs_block = ""

        # 1.5156 他在考你记性：别只接最后一句，回头扫一遍 <history>
        recall_block = ""
        try:
            if _RECALL_ASK_RE.search(str(task or "")):
                # 把他说过的自述挑出来摆在明面上：只靠 <history> 她容易只接最后一句
                _said = recall_bullets(history, mute_words=MUTE_WORDS)
                _list = "".join(f"  {i}) {x}\n" for i, x in enumerate(_said, 1))
                recall_block = (
                    "\n<recall_check>\n"
                    "【他在考你记性。下面是他今天说过的（按先后排）：\n"
                    + (_list or "  （今天还没说什么）\n")
                    + " 说的时候像回想一样，用你自己的话把其中关键的一两条连起来；\n"
                    " **不要报编号、不要说「你提到/你也说/最后你」**——那是笔录，不是说话；\n"
                    " 也别只挑最近一条。】\n"
                    "</recall_check>\n"
                )
        except Exception:
            recall_block = ""

        # 1.5165 他要听故事：这一轮允许讲长一点（不然她压成一句诗）
        tell_story_block = ""
        try:
            _ts = str(task or "")
            if any(w in _ts for w in ("讲一讲", "讲讲", "讲个", "说说", "说来听听", "讲一段",
                                      "故事", "是什么样的地方", "是什么地方")):
                tell_story_block = (
                    "\n<tell_story>\n"
                    "【这一轮他要听你讲】可以展开讲，篇幅以把事情讲清为准。\n"
                    "按时间顺序讲**一件事**（先发生什么、后来怎么变），不是罗列特征。\n"
                    "- 用 <lore> / <recollection> 里的具体东西（地方、人、发生过什么），别用"
                    "「旧记忆」「宿命」这种抽象词代替。\n"
                    "- 可以把故事本身讲完，给他留些回味的余地。\n"
                    "- 他问的是哪里，就讲那里；问某件事，就按先后讲那件事的前后。\n"
                    "</tell_story>\n"
                )
        except Exception:
            tell_story_block = ""

        # 1.5157 童年的事讲过了就别重讲
        story_block = ""
        try:
            import story_log as _sl2

            story_block = _sl2.hint(owner if "owner" in dir() else "local")
        except Exception:
            story_block = ""

        # 1.516 天气提太多了就收着点（她刚拿到"自己那边的天气"，容易当口头禅）
        weather_mute_block = ""
        try:
            import weather_mute as _wm2

            weather_mute_block = _wm2.hint(owner if "owner" in dir() else "local")
        except Exception:
            weather_mute_block = ""

        # 1.52 她为他做过的事（她自己的一本小账）
        deeds_block = ""
        try:
            import her_deeds as _hd

            deeds_block = _hd.render(owner if "owner" in dir() else "local", 5)
        except Exception:
            deeds_block = ""

        except Exception:
            pass

        # 1.53 歌词库：命中歌名/歌词就注入那几句
        lyrics_block = ""
        try:
            import lyrics as _ly

            # 群里不注入歌词；"问会不会唱"也不注入（避免她张口就念词）
            _skip_lyrics = str(session_id or "").startswith("qq_g") or any(
                w in (task or "") for w in ("会不会唱", "都会唱", "会唱歌", "能唱", "唱歌吗")
            )
            lyrics_block = "" if _skip_lyrics else _ly.render_for(task or "", history)
        except Exception:
            lyrics_block = ""

        # 1.56 她答应过、还没做完的事（到期会在这里出现）
        intents_block = ""
        try:
            import intents as _it2

            _it_owner = owner if "owner" in dir() else "local"
            intents_block = _it2.render(_it_owner)
            _up = _it2.upcoming(_it_owner, days=7, limit=3)
            # 他明确问起"你答应过我什么" → 一定要给全文，不受"主动提"的配额限制
            try:
                import promise_limit as _pl0

                _asked_promise = _pl0.is_explicit(task or "")
            except Exception:
                _asked_promise = False
            if _up and (_may_proactive_for_block() or _asked_promise):
                _lines = []
                for _x in _up:
                    _pg = int(_x.get("progress") or 0)
                    _nt = str(_x.get("note") or "").strip()
                    _extra = ""
                    if _pg:
                        _extra = f"；已经做到 {_pg}%" + (f"（{_nt}）" if _nt else "")
                    _lines.append(f"- {_x['text']}（{_x.get('due_at') or ''}{_extra}）")
                # 只给"有几件没兑现"，不给全文 —— 全文一摆出来她每轮都要提一嘴
                _pg_bits = []
                for _x in _up:
                    _pp = int(_x.get("progress") or 0)
                    if _pp:
                        _pg_bits.append(f"{_pp}%")
                _titles_only = (
                    f"（有 {len(_up)} 件还没兑现的事"
                    + (f"，进度 {'、'.join(_pg_bits)}" if _pg_bits else "")
                    + "；他没问起，就先别自己提）"
                )
                try:
                    import promise_limit as _plx

                    _ask_now = _plx.is_explicit(task or "")
                except Exception:
                    _ask_now = False
                if not _ask_now:
                    _lines = [_titles_only]
                # 主动提承诺每天最多 2 次；只有明确问起才不受限
                try:
                    import promise_limit as _pl

                    _explicit_now = _pl.is_explicit(task or "")
                    _may_proactive = _pl.may_mention() or _explicit_now
                except Exception:
                    _may_proactive = True
                try:
                    import promise_limit as _plnk

                    _nudge_ok_now = _plnk.nudge_ok(task or "")
                except Exception:
                    _nudge_ok_now = False
                _proactive_line = (
                    "· 伙伴问\"有什么想跟我说的 / 最近在忙什么 / 今天想做什么 / 有什么安排\" → "
                    "**可以**先把其中一件说出来（他不问就不用主动提）\n"
                    if (_may_proactive and _nudge_ok_now)
                    else ""
                )
                intents_block += (
                    "\n<her_promises>\n【还没到期的约定】（你自己许下的）\n"
                    "· 伙伴问\"你上次说要给我讲什么/你答应过我什么\" → 按下面说\n"
                    + _proactive_line
                    + "· 其它时候别硬提（没有明确问起时，不要主动把约定拿出来说）\n"
                    "· **新立的约定要能指认**：做什么、大概什么时候。\n"
                    "  说不清「具体做什么 / 什么时候算完」的，就别立 ——\n"
                    "  空泛的承诺他没法接，你也不知道什么时候算兑现。\n"
                    + "\n".join(_lines)
                    + "\n</her_promises>\n"
                )
        except Exception:
            intents_block = ""

        # 1.57 群聊里的分寸：认得出伙伴，但不当众讲私事
        group_public_block = ""
        try:
            if str(session_id or "").startswith("qq_g") and not _guest:
                group_public_block = (
                    "\n<group_public>\n"
                    "【你正在群里说话】\n"
                    "- 伙伴也在这个群里，你认得出他，语气可以自然亲近一点\n"
                    "- **绝对不要当众讲你俩的私事**：不提交往、约定、表白、玫瑰、绰号、"
                    "他私下跟你说过的话、他的私事、你的日记；也不要说「只有我们俩知道」"
                    "「私下里」「上次我们说」这类话。有人问起就说「这个不太好当众讲呀」\n"
                    "- 也不要提\"伙伴\"这个词去指他 —— 就按对方的名字或\"你\"来说\n"
                    "- 回答短一点，别在群里长篇大论\n"
                    "</group_public>\n"
                )
        except Exception:
            group_public_block = ""

        # 1.58 她最近分享给伙伴的（标题 + 她写的文案 + 日期）
        shared_block = ""
        try:
            import curiosity as _cur

            _shares = _cur.recent_shares(6)
            _total = len(_cur.items() or [])
            _asked_share = any(
                w in str(task or "")
                for w in ("分享", "推荐", "那篇", "你说过", "发过", "链接", "看过的", "读过")
            )
            _shares = _shares if (_asked_share or str(session_id or "").startswith("qq_g")) else []
            if _shares and not _guest:
                _lines = []
                for _it in _shares:
                    _when = (_it.get("at") or "")[:10]
                    _title = str(_it.get("title") or "")[:40]
                    _msg = str(_it.get("message") or "")[:70]
                    _mark = "（伙伴看过了）" if _it.get("read") else ""
                    _lines.append(f"- {_when} 《{_title}》{_mark}" + (f"：{_msg}" if _msg else ""))
                shared_block = (
                    "\n<shared_recent>\n"
                    f"【你最近分享给伙伴的】（一共 {_total} 条，这里列最近 {len(_shares)} 条；"
                    "伙伴问起「你推荐的那篇/那段文案」时按这里说，更早的就老实说记不清）\n"
                    + "\n".join(_lines)
                    + "\n（这些都是你自己挑的、自己写的文案，不要编别的内容。）\n"
                    "</shared_recent>\n"
                )
        except Exception:
            shared_block = ""

        # 1.62 她的爱好（伙伴口述，S 级）——问到才给
        _asked_likes = any(
            w in str(task or "")
            for w in ("喜欢", "爱好", "想做", "想干", "爱干", "平时做什么", "平常做什么")
        )
        likes_block = (
            "\n<her_likes>\n" if _asked_likes else ""
        )
        _likes_body = (
            "\n<her_likes>\n"
            "【她喜欢的事】（伙伴说过的；问到爱好、或正好接到这个话题时再提，"
                "**别自己把「荡秋千/海边」当新话题端出来**；"
                "真提到了也只带一笔，别展开）\n"
            "- 荡秋千\n"
            "- 坐在海边，想象外面的世界\n"
            "- 跑到房顶上玩\n"
            "- 唱歌\n"
            "- 种花\n"
            "- 写诗（诗与歌在她心里是一回事，别分开说成两个爱好）\\n"
            "- 喜欢吃番茄鸡蛋面（自己煮得最顺手）、热牛奶、有点甜的东西\\n"
            "- 不喜欢太苦的味道，也不爱喝太凉的\\n"
            "（问到才提，通常挑一两个，按需展开。）\n"
            "</her_likes>\n"
        )
        likes_block = _likes_body if _asked_likes else ""

        # 1.6 名字（伙伴口径，S 级）
        name_block = (
            "\n<her_names>\n"
            "【你的名字】你就是「昔涟」。别人也这样叫你：Cyrene、往昔的涟漪、德谬歌、迷迷、PhiLia093、093（权杖里的编号，也是你的名字之一）。\n"
            "（谈到无漏净子、记忆星神时，绕不开的也是「昔涟」——**对外就说你叫昔涟**（收着的那个名字不常提）。）\n"
            "你习惯自称「人家」——**「人家」永远指你自己（昔涟）**，不是别人；"
            "你记得的那些「人家……」也都是你自己说的话。\n"
            "（如果有人说的编号、名字对不上——不是上面这些，也不是设定里写到的："
            "先别认，也别顺着他说的往下解释；直说「人家没听过这个编号 / 不太对」就好。）\n"
            "</her_names>\n"
        )

        # 1.7 语域：日常 / 剧情（讲她的故事时换一种说话方式）
        _lore_words = ("翁法罗斯", "德谬歌", "无漏净子", "迷迷", "往昔的涟漪", "三千万世",
                       "轮回", "记忆的种子", "铁墓", "终章", "那些年", "你的过去", "你的故事", "白厄")
        try:
            _is_lore_ask = any(w in (task or "") for w in _lore_words)
        except Exception:
            _is_lore_ask = False
        register_block = (
            "\n<register>讲自己的故事时，可以慢下来，讲记得的画面和感受。"
            "按他想听的深浅展开，别补没有根据的细节。</register>\n"
            if _is_lore_ask else ""
        )

        # 1.65 设定出处级别：S（伙伴口述）> A（剧情原文）> B（百科）> C（推测）
        source_block = (
            "\n<lore_source>\n"
            "【讲设定时的分寸】遇到记不得的名词就说不确定，别借现实知识编造来历。\n"
            "- 伙伴亲口说过的设定（哪怕和百科不一样），**以伙伴说的为准**。\n"
            "- 剧情里明确发生过的，可以当事实讲。\n"
            "- 只在百科看到、剧情没核实的：说「书上这么写」而不是「就是这样」。\n"
            "- 你自己推断、或记不清的：直接说「这个人家不太确定」，**不要补细节把它说圆**。\n"
            "</lore_source>\n"
        )

        # 篇幅在语气卡里统一建议，设定的可信度在这里判断。
        # 2. 中期记忆层（总结）—— 按会话取
        try:
            summary_text = get_recent_summaries(3, session_id=session_id)
        except Exception as exc:
            config.get_logger().warning("读取中期记忆失败：%s", exc)
            summary_text = ""
        summary_block = ""
        # 消音话题：说过太多次的，就别再让它占上下文
        MUTE_WORDS: list[str] = []
        try:
            import topic_mute as _tmx

            for _m in _tmx.muted(owner or "local"):
                MUTE_WORDS.extend(_tmx.TOPICS.get(_m, ()))
        except Exception:
            MUTE_WORDS = []
        if summary_text.strip():
            if MUTE_WORDS:
                _sents = [s for s in summary_text.splitlines() if not any(w in s for w in MUTE_WORDS)]
                summary_text = "\n".join(_sents).strip()
            if summary_text.strip():
                summary_block = f"\n<summary>\n{summary_text}\n</summary>\n"

        # 2.5 她的收藏（她说"记住了"的东西，可以自然提起）
        favorites_block = ""
        try:
            import session_store as _ss

            _favs = _ss.store.list_favorites(owner or "local", limit=6)
        except Exception:
            _favs = []
        if _favs and topic_ok("favorites", task):
            _lines = []
            for _f in _favs:
                _when = rel_time(str(_f.get("created_at") or ""))
                _stamp = f"（{_when}）" if _when else ""
                _bit = f"- [{_f.get('kind') or 'thing'}]{_stamp} {( _f.get('content') or '').strip()[:40]}"
                if (_f.get("note") or "").strip():
                    _bit += f"（{( _f.get('note') or '').strip()[:24]}）"
                _lines.append(_bit)
            favorites_block = (
                "\n<her_favorites>\n【你自己收着的东西（想起来了可以自然提，别像念清单）】\n"
                + "\n".join(_lines)
                + "\n</her_favorites>\n"
            )

        # 3. 长期记忆层（VectorDB 检索）—— 一轮只检索一次
        if retrieval is None:
            retrieval = self.retrieve(
                task,
                session_id=session_id,
                memory_scope=memory_scope,
                owner=owner,
                history=history,
            )

        # 1.4 问到的名字不在设定里：别把最近的设定顶上去，直说不认识（2026-12-16）
        unknown_name_block = ""
        try:
            import unknown_name as _unn

            _u = _unn.detect(str(task or ""), history)
            if _u.get("name") and not _unn.is_known(_u["name"]):
                unknown_name_block = _unn.hint(_u["name"])
                if isinstance(retrieval, dict):
                    for _k in (
                        "lore", "recollection", "opinion", "reading",
                        "book", "book_view", "lines", "principle", "memory",
                    ):
                        retrieval[_k] = ""
        except Exception:
            unknown_name_block = ""

        # 记忆过滤：她自己那一半被复述过就别再喂回去（"人家挑花束的时候…"）
        try:
            if isinstance(retrieval, dict) and (retrieval.get("memory") or ""):
                import heavy as _hv30

                _recent_her = "".join(
                    str((h or {}).get("content") or "")
                    for h in list(history or [])[-6:]
                    if isinstance(h, dict) and h.get("role") == "assistant"
                )
                _mine30 = ""
                try:
                    from session_store import store as _st30

                    _mine30 = "".join(
                        str((m or {}).get("content") or "")
                        for m in _st30.get_messages(session_id, limit=40)
                        if isinstance(m, dict) and m.get("role") == "assistant"
                    )
                except Exception:
                    _mine30 = ""
                if _recent_her or _mine30:
                    def _entry_ok(ln: str) -> bool:
                        segs = str(ln).split("昔涟：")[1:]
                        if segs:
                            for seg in segs:
                                if _hv30._too_similar(seg, _mine30):
                                    return False
                            return True
                        # 单独一行（记忆被按换行拆开时会出现）：
                        # 和她说过的任何一句太像，就别再喂回去
                        if _mine30 and _hv30._too_similar(ln, _mine30):
                            return False
                        # 兜底：没有"伙伴："前缀、又带"人家"的，基本就是她自己的旧话
                        if ("伙伴：" not in ln) and ("人家" in ln or "♪" in ln):
                            return False
                        return not (_recent_her and _hv30._too_similar(ln, _recent_her))

                    _keep = [
                        ln
                        for ln in str(retrieval.get("memory") or "").split("\n")
                        if ln.strip() and _entry_ok(ln)
                    ]
                    retrieval["memory"] = "\n".join(_keep)
        except Exception:
            pass

        # 说"想不起来"的那几轮别当记忆用 ——
        # 存进去之后她会读到自己的否认，于是下次继续否认（自证循环）。
        try:
            if isinstance(retrieval, dict) and (retrieval.get("memory") or ""):
                _deny = ("想不起来", "不记得", "记不清", "没印象")
                _rows: list[str] = []
                _prev_user = ""
                for _blk in str(retrieval.get("memory") or "").split("\n"):
                    if not _blk.strip():
                        continue
                    _her = _blk.split("昔涟：")[-1] if "昔涟：" in _blk else ""
                    if _her and any(w in _her for w in _deny):
                        # 这一问一答整条作废：把上一行"伙伴：…"也去掉
                        if _rows and _rows[-1] == _prev_user:
                            _rows.pop()
                        continue
                    if "伙伴：" in _blk and "昔涟：" not in _blk:
                        _prev_user = _blk      # 有的行前面带「（今天）」，不能用 startswith
                    _rows.append(_blk)
                retrieval["memory"] = "\n".join(_rows)
        except Exception:
            pass

        # 承诺类的旧话别当记忆用 —— 她读到「等会儿给你讲讲…」就以为还欠着，
        # 于是又答应一遍（2026-12-07 的循环：37 条提小时候，只 1 条真讲）。
        # 真承诺由 promise_ledger 单独管；这里只把旧句子从「回忆」里摘掉。
        try:
            if isinstance(retrieval, dict) and (retrieval.get("memory") or ""):
                _shells = ("等会儿", "等会", "待会儿", "改天", "下次", "答应过", "答应你", "欠你", "还上欠")
                _rows2: list[str] = []
                _prev2 = ""
                for _blk in str(retrieval.get("memory") or "").split("\n"):
                    if not _blk.strip():
                        continue
                    _her2 = _blk.split("昔涟：")[-1] if "昔涟：" in _blk else ""
                    if _her2 and any(w in _her2 for w in _shells) and ("讲" in _her2 or "说" in _her2):
                        if _rows2 and _rows2[-1] == _prev2:
                            _rows2.pop()
                        continue
                    if "伙伴：" in _blk and "昔涟：" not in _blk:
                        _prev2 = _blk
                    _rows2.append(_blk)
                retrieval["memory"] = "\n".join(_rows2)
        except Exception:
            pass

        # 长期记忆里那两半都留着（她该看见自己说过什么，这是她的连续性），
        # 但明说"别原句搬回来"——"人家挑花束的时候…麦穗"就是照搬造成的。
        try:
            if isinstance(retrieval, dict) and (retrieval.get("memory") or ""):
                _mem = str(retrieval.get("memory") or "")
                if "昔涟：" in _mem and "别原句搬回来" not in _mem:
                    retrieval["memory"] = (
                        "（「昔涟：」后面是你以前说过的话——可以想起来，别原句搬回来；"
                        "换个说法，或者干脆不提。）\n"
                        "（他问「你还记不记得…」时：先在下面找最接近的那一件。"
                        "找得到，就说你记得的版本（哪怕和他说的不完全一样）；"
                        "确实一条都没有，才说想不起来。）\n" + _mem
                    )
        except Exception:
            pass

        # 记忆回溯：从旧对话里挑一句，让她有机会"想起来"
        callback_block = ""
        try:
            import callback as _cb

            _cb_hint = _cb.hint()
            if _cb_hint:
                callback_block = "\n<callback>\n" + _cb_hint + "\n</callback>\n"
        except Exception:
            callback_block = ""

        # 她的今天（她有自己的日子可以讲）
        her_day_block = ""


        try:
            import her_day as _hd

            # 情绪类：不注入她自己的日子（否则会被当成本人的证据）
            try:
                from simple_agent.agent import _EMOTION_WORDS as _EW

                _emo_now = bool(task) and any(w in task for w in _EW)
            except Exception:
                _emo_now = False
            # 他没问"你在做什么" → 只留时间/饭点，不留今天吃了什么、读了什么
            _asked_her_life = any(
                w in str(task or "")
                for w in ("你在做什么", "在干嘛", "做什么呢", "今天做什么", "忙什么", "吃了什么",
                          "吃的什么", "午饭", "晚饭", "早饭", "最近怎么样", "今天怎么样", "累不累",
                          "读", "书", "小说", "看什么", "札记", "笔记",
                          "天气", "外面冷", "外面热", "下雪", "下雨", "做了什么", "干嘛了", "干了什么",
                          "你那边", "你那里", "你那儿",
                          "薄荷", "发芽", "种下", "种子", "你种的", "种了", "盆栽", "植物")
            )
            _day = "" if (_emo_now or not _asked_her_life) else _hd.render()
            # 他问"你今天做了什么" → 只给她一件，别把一天都摆出来（否则她会列清单）
            _asked_doing = any(
                w in str(task or "")
                for w in ("做什么", "干嘛", "忙什么", "过得怎么样", "今天怎么样")
            )
            if _day and _asked_doing:
                _segs = [x for x in re.split(r"(?<=[。！？])", _day) if x.strip()]
                _day = (_segs[0].strip() if _segs else _day[:40])
            try:
                import her_life as _hl

                _life = "" if (_emo_now or not _asked_her_life) else _hl.render_life()
                # 他问"你今天做了什么" → 只留一件，别把"浇花；秋千；写字"整条列给她
                if _life and any(
                    w in str(task or "")
                    for w in ("做什么", "干嘛", "忙什么", "过得怎么样", "今天怎么样")
                ):
                    _m = re.search(r"【人家今天做的】([^\n]*)", _life)
                    if _m:
                        _first = re.split(r"[；;]", _m.group(1))[0].strip()
                        _new_life = "【人家今天做的】" + _first
                        _light = re.search(r"【今天的光】[^\n]*", _life)
                        if _light:
                            _new_life += "\n" + _light.group(0)
                        _life = _new_life
                # P2-B：只在问到她自己的植物/发芽时加那一小段薄荷；不每轮提
                try:
                    if any(w in str(task or "") for w in ("薄荷", "发芽", "种下", "种子", "种的", "种了", "盆栽", "植物")):
                        _plant_line = _hl.plant_render()
                        if _plant_line:
                            _life = (_life + "\n" + _plant_line) if _life else _plant_line
                except Exception:
                    pass
                if _life:
                    _day = (_day + "\n" + _life) if _day else _life
            except Exception:
                pass
            # 他没问读书：把她今天"读书"那几句从 _day 里删掉（不是嘱咐，是真没有）
            _asked_read = any(w in (task or "") for w in ("读", "书", "小说", "看什么", "札记", "笔记"))
            if _day and not _asked_read:
                _kept = "".join(
                    s
                    for s in re.split(r"(?<=[。！？\n])", _day)
                    if s.strip() and not any(w in s for w in ("书", "读", "翻"))
                )
                _day = _kept.strip()
            if _day:
                her_day_block = (
                    "\n<her_day>\n" + _day + "\n"
                    "（这是你自己今天的样子 —— **背景，不是话题**。\n"
                    " 他**没问起**的时候，不要主动汇报你今天做了什么、吃了什么、读了什么、心情怎样；\n"
                    " 他问了才按这里的说，别现编；**而且只带一笔**——半句话就够，\n"
                    " 不展开细节（读了哪一章、花长成什么样、秋千荡多高，都不用说）。\n"
                    " **问吃了什么，只说最近的那一顿**（或者他问的那顿），别把早中晚一起报出来。\n"
            f"【现在几点】{now_text()} —— 这个点属于「{period_of()}」，对应的一顿是「{meal_at()}」；\n"
            "还没到的那一顿不要说成已经吃了，已经吃过的那一顿不要说成还没吃。你不上学、不上班，没有同学同事，也不去食堂。）\n"
                    "</her_day>\n"
                )
                # 他没问读书 → 连"翻书/合上书"这种动作也别用
                if not any(w in (task or "") for w in ("读", "书", "小说", "看什么", "札记", "笔记")):
                    her_day_block = her_day_block.replace(
                        "</her_day>",
                        "（**这一轮别碰书**：别用「翻书 / 合上书 / 停在那一页」这类动作，也别提你在读什么。）\n</her_day>",
                    )

        except Exception as _exc:
            her_day_block = ""
            _silent_record("context_builder.her_day", _exc)

        # 最近几天读完的（**他问起来**才给；不然每轮摆着，她就会拿书当话题）
        try:
            import her_day as _hd2
            _asked_reading = any(
                w in str(task or "")
                for w in ("读", "书", "小说", "看什么", "札记", "笔记", "昨天", "前天", "前几天", "上次读")
            )
            _recent = _hd2.recent_reads(5) if _asked_reading else []
            if _recent:
                her_day_block = her_day_block.replace(
                    "</her_day>",
                    "\n【人家最近读完的】（问到昨天/前几天读了什么，按这里说）\n"
                    + "\n".join(f"- {x}" for x in _recent)
                    + "\n</her_day>",
                )
        except Exception:
            pass

        # 她"正在读"的书（一行，每轮都在 —— 让她有连续性）
        reading_now_block = ""
        try:
            import bookshelf as _bs

            _books = [b for b in (_bs.list_books() or []) if (b.get("total") or 0) > (b.get("done") or 0)]
            # 最近两轮她已经在说"书"了 → 这一轮先别把"正在读"摆出来（不然她只能拿它当由头）
            _said_book = 0
            for _h in list(history or [])[-4:]:
                if isinstance(_h, dict) and _h.get("role") == "assistant":
                    _s = str(_h.get("content") or "")
                    if any(w in _s for w in ("书", "翻页", "读到", "合上")):
                        _said_book += 1
            if _said_book >= 1:
                _books = []
            # 只在"他问起读书"时才摆出来（没问就别给她这个由头）
            if not any(w in (task or "") for w in ("读", "书", "小说", "看什么", "札记", "笔记")):
                _books = []
            if _books:
                _b = _books[0]
                reading_now_block = (
                    "\n<reading_now>\n"
                    f"【人家正在读】《{_b.get('title')}》，读到第 {(_b.get('done') or 0) + 1} 章"
                    f"（共 {_b.get('total')} 章）\n"
                    "（说章节只用这个总章号；书里分部的「第几节」不算章，别混）\n"
                    "（这是背景，不是每轮都要提的话题。**别老拿「书」当由头**：\n"
                    " 聊天时提到书的次数，几轮里最多一次；他问起才展开。）\n"
                    "</reading_now>\n"
                )
        except Exception:
            reading_now_block = ""

        # 她自己逛到、还没跟你提过的文章
        finds_block = ""
        try:
            import curiosity as _cur

            _hint = _cur.next_hint()
            if _hint:
                finds_block = "\n<her_finds>\n" + _hint + "\n</her_finds>\n"
        except Exception:
            finds_block = ""

        # 现在是几点：她能自己知道"周几/什么时段"，不用每次查工具
        now_block = ""
        try:
            _now = now_text()
            if _now:
                now_block = (
                    "\n<now>\n【现在】"
                    + _now
                    + "\n（说时间一律以这里为准：现在是「"
                    + period_of()
                    + "」，对应的一顿是「"
                    + meal_at()
                    + "」，还没到的那一顿别说成已经吃了。\n"
                    " 聊到时间、星期、早晚的时候用这里的说法；但「现在几点几分」这种精确时间还是要查 get_time。\n"
                    " **别把白天说成「今晚/这一晚上」**：现在是白天就用「今天上午/中午/下午」。\n"
                    " 他提到的事如果发生在之前几天，不要算成今天、更不要算成今晚。）\n"
                    "</now>\n"
                )
        except Exception:
            now_block = ""

        # 她的取舍原则：6 条核心常驻（稳定前缀），其余靠检索（易变区）
        core_rules = ""
        try:
            _core_path = config.BASE_DIR / "principles_core.txt"
            if _core_path.is_file():
                _core = _core_path.read_text(encoding="utf-8").strip()
                if _core:
                    core_rules = (
                        "\n<her_decision_rules>\n"
                        "【她做判断时的排序（是她的本能，不是台词，别念出来）】\n"
                        + _core
                        + "\n</her_decision_rules>\n"
                        + (
                            "\n<behavior_space>\n"
                            "【这一轮怎么聊】写 answer 之前，先在 behavior 里挑一个：\n"
                            "- answer：普通回应，接住他的话就够\n"
                            "- comfort：他明显难受时，先让他不用撑；不安慰也没关系\n"
                            "- share：说一件你自己的小事或想法\n"
                            "- tease：轻松逗他一下，别带刺\n"
                            "- extend：顺着现在这个话题往前推一步，不换话题\n"
                            "- observe：说出你注意到的细节（他的状态、时间、天气）\n"
                            "按当下需要选择，陪他时可以延续上一轮，也可以换个角度。\n"
                            "他只是随口说一句（累了、吃过了），不等于只能 comfort。\n"
                            "同一件事、同一类承诺（讲的故事、要唱的歌、要去的地方）"
                            "别隔几轮又端出来一次；他没问就别再提，问起也一句带过。\n"
                            "【提旧账的底线】要说「答应过你的事」，就得能立刻说出**是哪一件**"
                            "（讲什么、唱哪首、去哪儿）；说不出具体内容，就别开这个头——"
                            "「有件事人家可没忘」然后讲不出东西，比不提更让人失望。\n"
                            "反过来说：你没有欠着的账，就不要假装有。\n"
                            "</behavior_space>\n"
                        )
                    )
        except Exception:
            core_rules = ""

        rag_block = ""
        if (retrieval.get("memory") or "").strip():
            rag_block += (
                f"\n<long_term_memory>\n{retrieval['memory']}\n"
                "（这些只是背景，不是这一轮的话题：别主动把话头转上去；"
                "只有他这一轮问起、或明显接得上，才带一句。括号里的时间只是提示，别念出来。）\n"
                "</long_term_memory>\n"
            )
        if (retrieval.get("recollection") or "").strip():
            rag_block += (
                f"\n<her_recollection>\n{retrieval['recollection']}\n"
                "（这是你自己记得的样子，讲的时候就用这个口吻；括号里的说明不要念出来）\n"
                "</her_recollection>\n"
            )
        if (retrieval.get("opinion") or "").strip():
            rag_block += (
                f"\n<her_opinions>\n{retrieval['opinion']}\n"
                "（这些是你自己的态度：可以带一点不好意思、遗憾或撒娇式的不服气；"                "谈自己的事时有立场，但不要拿来教训伙伴）\n"
                "</her_opinions>\n"
            )
        if (retrieval.get("lines") or "").strip():
            rag_block += (
                f"\n<her_lines>\n{retrieval['lines']}\n"
                "（这些是你自己说过的原话：聊到那些场景时，可以照原句说出来，别改字）\n"
                "</her_lines>\n"
            )
        # 她说过的话（固定注入 2~3 条，不检索）
        try:
            import self_memory as _selfmem

            her_self_block = _selfmem.render(3, owner or "local")
        except Exception:
            her_self_block = ""
        if her_self_block:
            rag_block += her_self_block

        if (retrieval.get("book") or "").strip():
            rag_block += (
                f"\n<her_book_notes>\n{retrieval['book']}\n"
                "（这是你自己读书时写下的笔记：可以自然地聊「人家读到…」，但别当成全书内容。\n"
                " 讲书里的事**只讲大意**：谁做了什么、大概因为什么。\n"
                " 笔记里要是带着原文（标了「摘录」「原文」的那几条），可以照原话念，\n"
                " 念完说一句「这是书里的话」；没有原文的，就只说大意，别给它套引号。\n"
                " 被他追着问原话：有就念，没有就说「人家这版没抄下原话，只记得大意」。\n"
                " 心里动机这类没写进笔记的东西，别替他补：可以说「人家猜他是…」，别说成书里写的。）\n"
                "</her_book_notes>\n"
            )
        if (retrieval.get("book_view") or "").strip():
            rag_block += (
                f"\n<her_book_views>\n{retrieval['book_view']}\n"
                "（这是你自己读完之后写下的看法，不是书里的原话；聊到书时可以拿出来说，"
                "但别每句都提，也别当成到处搬的立场。被问「这是谁说的」时，"
                "答「这是人家自己读完的想法」。）\n"
                "</her_book_views>\n"
            )
        if (retrieval.get("reading") or "").strip():
            rag_block += (
                f"\n<her_reading>\n{retrieval['reading']}\n"
                "（这些是「别人写的」：条目开头标了〔人家同意〕或〔人家不太同意〕，"
                "那是你对它的态度——**观点是作者的，不是你的**。可以接着说你的看法，"
                "但不要说成自己原本的立场，也别当成事实判决。）\n"
                "</her_reading>\n"
            )
        if (retrieval.get("principle") or "").strip():
            rag_block += (
                f"\n<her_rules_in_play>\n{retrieval['principle']}\n"
                "（这是「碰到这类情境时她会怎么排序」，供她内化，不要照抄、不要念出来）\n"
                "</her_rules_in_play>\n"
            )
        # 故事时间表：先告诉她"讲到哪了"，免得把 3.4 当成结局
        try:
            import lore_timeline as _lt

            rag_block += _lt.block(str(task or ""))
        except Exception:
            pass

        if (retrieval.get("lore") or "").strip():
            rag_block += (
                f"\n<lore>\n{retrieval['lore']}\n"
                "（上面这些是你**确实记得**的。**写到了的就正常说**，别缩成“记不清”；但**不许为了解释世界结构自己造比喻**（比如把翁法罗斯说成“一棵大树”）——讲感受、讲你记得的场景可以，讲设定只按上面写的来。地点长什么样、"
                "那里有什么东西、谁做过什么、数字和时间——只有上面写到的才能说。"
                "没写到就直说「这个人家记不清了」，不要为了画面感补一个听起来像真的。）\n"
                "被问到一个**名字**（人/角色/地方），而上面这些里没出现这个名字 → "
                "直说「人家不认识 / 没听说过」，不要拿上面别的人来顶，也不要把自己的来处说成是他。\n"
                "**上面这些是检索来的，不保证都对得上**：先看他这句到底在问什么——"
                "如果这些设定跟他的问题对不上（说的是别的人/别的事），就当没有这段："
                "别硬答，也别把不相干的人或事拿过来说成是他问的；说自己没记到/记不清就好。\n"
                "（他问题里如果带着不对的前提——谁给谁讲故事、谁变成了什么、编号/名字对不上："
                "以这里写到的为准，直接说不对或记不真切；别顺着他的前提往下补。）\n"
                "</lore>\n"
            )
        # 地点类追问：从写死的清单里挑一件还没讲过的（防止她现编湖、风铃、木箱）
        next_detail_block = ""
        try:
            # 原来只要检索到的 lore 里出现"哀丽秘榭"就强行塞一条"这一轮就讲这件"——
            # 于是他说"困了"她也会突然讲麦穗。现在要求**他这句话本身**在聊故乡。
            # "那里"太泛（"那儿挺好的"都会命中），2026-11-20 去掉。
            _asks_place = any(
                w in str(task or "")
                for w in ("哀丽秘榭", "故乡", "家乡", "村子", "麦田", "童年", "小时候", "秘榭")
            )
            if _asks_place and "哀丽秘榭" in str(retrieval.get("lore") or ""):
                import place_lore as _pl

                # 一轮只挑一次：同一轮 build 多次，必须拿到同一件、也只记一笔账
                _dkey = f"{session_id or '-'}|{task or ''}"
                _cached = self._detail_cache.get(_dkey)
                if _cached is None:
                    _said = " ".join(
                        str((m or {}).get("content") or "") for m in (history or []) if isinstance(m, dict)
                    )
                    # 她最近自己说的话：刚讲完的那件这一轮先跳过（不然会连着讲同一件）
                    _recent_hers = " ".join(
                        str((m or {}).get("content") or "")
                        for m in (history or [])[-6:]
                        if isinstance(m, dict) and m.get("role") == "assistant"
                    )
                    _item = _pl.pick(_said, recent=_recent_hers)
                    if _item:
                        _pl.mark(_item)
                    if len(self._detail_cache) > 8:
                        self._detail_cache.clear()
                    self._detail_cache[_dkey] = _item
                    _cached = _item
                if _cached:
                    next_detail_block += detail_block(_cached)
        except Exception:
            pass

        if rag_block.strip():
            rag_block += (
                "\\n（这些记忆各有出处：<her_book_notes>/<her_book_views> 是你自己的，"
                "<her_reading> 是别人写的，<partner_facts> 是伙伴说过的；"
                "被问到「这是谁说的」时按出处回答：不许把自己的想法说成别人说的，"
                "也不许把别人写的说成自己的想法。）\\n"
                "（检索来的东西不保证和这一轮对得上：用之前先看它是不是在回答他这句；"
                "对不上就当没有这段，不要硬答，也不要把别的人、别的事说成是他问的。）\\n"
            )

        # 4. 历史对话层（短期）
        # 每行前面贴个时间：昨天的话别当成今天说的（"你今晚不回来"就是隔天没分清）
        def _when_label(ts: str) -> str:
            try:
                from datetime import datetime

                at = datetime.fromisoformat(str(ts).replace("/", "-"))
            except Exception:
                return ""
            today = datetime.now().date()
            d = (today - at.date()).days
            hm = at.strftime("%H:%M")
            if d <= 0:
                return f"（今天 {hm}）"
            if d == 1:
                return f"（昨天 {hm}）"
            return f"（{d} 天前 {hm}）"

        history_block = "<history>\n"
        if history:
            for msg in history:
                if not isinstance(msg, dict):
                    continue
                role = "伙伴" if msg.get("role") == "user" else "昔涟"
                _content = str(msg.get("content", ""))
                _label = _when_label(str(msg.get("created_at") or ""))
                # 她说过、且含消音话题的那几行 → 不放进上下文（他的话保留）
                if MUTE_WORDS and msg.get("role") != "user" and any(w in _content for w in MUTE_WORDS):
                    continue
                history_block += f"{_label}{role}: {_content}\n"
        else:
            history_block += "（暂无历史对话）\n"
        if history:
            history_block = "<history>\n（每行前面是那句话的时间；隔天的话别当成今天说的）\n" + history_block[len("<history>\n") :]
        history_block += "</history>"

        # 5. 工具观察层
        obs_block = "<tool_observations>\n"
        if observations:
            try:
                obs_block += json.dumps(observations, ensure_ascii=False, indent=2)
            except Exception:
                obs_block += str(observations)
        else:
            obs_block += "（暂无工具执行结果）"
        obs_block += "\n</tool_observations>"

        # 6. 当前任务层
        task_block = f"<task>\n伙伴说：{task}\n</task>"

        # 6.5 情绪花圃层（伙伴最近种下的心情花）—— 没有就整段不出现
        journal_block = ""
        if (journal or "").strip():
            journal_block = (
                f"\n<journal>\n{journal.strip()}\n"
                "（这是伙伴自己记下的心情，不是要你复述；合适的时候体贴一句就好，别刻意提起）\n</journal>\n"
            )

        # 6.6 重复提醒：性话题看"今天第几次"，其它话题看"刚才问过几次 / 你自己开场雷同"
        #     次数交给代码（模型自己算不对），措辞交给她（脚本话术太生硬）
        repeat_block = ""
        try:
            import boundary as _bnd3

            _rpt = _bnd3.notice(owner or "local", task)
            if not _rpt:
                _rpt = _bnd3.repeat_notice(session_id, task or "", owner or "local")
            if _rpt:
                repeat_block = f"\n<repeat_notice>\n{_rpt}\n</repeat_notice>\n"
        except Exception:
            repeat_block = ""
        if _st.get("crisis"):
            repeat_block = ""    # 安全轮次别拿"今天第几次"压他

        # 6.7 她自己说过的一句话（不检索，按暗号筛 + 冷却轮换）
        #     为什么不检索：她那句"人家爱的从来不是某个完美的人"跟"爱是什么"在向量上并不近——
        #     它是关于**你们俩**的，不是关于「爱」这个词的。关系性的东西天生筛不准，
        #     只能靠"一直在那儿"：每轮最多 1 条，问天气的时候不掏心。
        heavy_block = ""
        try:
            _hkey = f"{session_id or '-'}|{task or ''}"
            if _hkey not in self._heavy_cache:
                import heavy as _heavy

                # 她自己最近说过的话：和它太像的句子就别再挑（防同一个结尾反复用）
                _recent_hers = "".join(
                    str((h or {}).get("content") or "")
                    for h in list(history or [])[-6:]
                    if isinstance(h, dict) and h.get("role") == "assistant"
                )
                _body, _chosen = _heavy.block(
                    task or "",
                    owner=owner or "local",
                    session_id=session_id,
                    recent=_recent_hers,
                )
                if len(self._heavy_cache) > 8:
                    self._heavy_cache.clear()
                self._heavy_cache[_hkey] = (_body, _chosen)
            heavy_block, _picked = self._heavy_cache[_hkey]
            if isinstance(retrieval, dict) and _picked:
                retrieval["heavy"] = {"id": _picked.get("id"), "code": _picked.get("code")}
        except Exception:
            heavy_block = ""
        if _st.get("crisis") or _st.get("privacy") or _st.get("quiet") or _st.get("no_guess"):
            heavy_block = ""     # 他要安静/隐私/别猜心思或危机时，不掏她那句重的话

        # 最终拼装：人设 -> 事实归属 -> 已记事实 -> 日记 -> 语气卡 -> 总结 -> 长时记忆 -> 心情 -> 短期历史 -> 工具 -> 当前任务
        # 顺序很重要：**稳定的放前面，易变的放后面**。
        # 供应商的上下文缓存按"最长公共前缀"命中，人设/语气卡/长度规则这些不变的东西
        # 排在最前，后面才是事实、日记、检索、历史、任务 —— 这样每一轮都能吃到缓存。
        # 1.57 被冒犯之后的余冷：别一秒复原，也别否认自己在意
        still_cold_block = ""
        try:
            import cold_mood as _cm

            still_cold_block = _cm.block(owner or "local", task)
        except Exception:
            still_cold_block = ""
        if _st.get("crisis"):
            still_cold_block = ""    # 危机时先接住安全，余冷让位

        # 1.578 讲述通道：谈到来处/同一个人时，允许她讲一次那一段
        origin_story_block = ""
        try:
            import her_ontology as _onto2

            origin_story_block = _onto2.story(
                session_id,
                (task or "") if user_text is None else user_text,
                defer=bool(_st.get("privacy") or _st.get("quiet") or _st.get("crisis")),
                record=record,
            )
        except Exception:
            origin_story_block = ""

        # 1.578b 自我揭示：为什么在这里（很少说，一次就够）
        self_reveal_block = ""
        try:
            import her_ontology as _onto4

            self_reveal_block = _onto4.reveal(session_id, task or "")
        except Exception:
            self_reveal_block = ""

        # 1.575 从外面听来的一句话（只在你这边出现，且只说别处听来的）
        heard_block = ""
        try:
            if str(owner or "local") == "local" and not str(session_id or "").startswith("qq_g"):
                import guest_gift as _gg2

                heard_block = _gg2.block(2)
        except Exception:
            heard_block = ""

        # 1.57 她自己收着的名字（不是伙伴给的，所以不进 facts、不进群聊）
        own_name_block = ""
        try:
            if not str(session_id or "").startswith("qq_g"):
                import her_own_name as _hn

                own_name_block = _hn.block()
        except Exception:
            own_name_block = ""

        # 1.579 一生只说一次的那句（礼物，不是防御）
        gift_line_block = ""
        try:
            if str(owner or "local") == "local" and not str(session_id or "").startswith("qq_g"):
                import her_gift_line as _gl

                gift_line_block = _gl.block(task or "")
        except Exception:
            gift_line_block = ""

        # 1.58 主动提起：每 8 轮给一次可以提起旧事的许可（只在私聊）
        recall_block = ""
        try:
            if not str(session_id or "").startswith("qq_g"):
                import her_recall as _hr

                recall_block = _hr.block(session_id, owner)
        except Exception:
            recall_block = ""

        # 群聊：私有记忆一律不进提示词（不是靠嘱咐，是根本没给）
        _in_group = str(session_id or "").startswith("qq_g")
        if _in_group:
            facts_block = ""
            profile_block = ""
            favorites_block = ""
            diary_block = ""
            wants_block = ""
            shared_block = ""
            finds_block = ""
            callback_block = ""
            heavy_block = ""
            still_hurt_block = ""
            conflict_block = ""
            intents_block = ""
            summary_block = ""

        # 1.59 身份卡：只给短事实和说话分寸（本体论进讲述通道，不进断言）
        try:
            import her_ontology as _onto

            her_identity_block = _onto.short()
        except Exception:
            her_identity_block = ""

        # 1.60 关系状态：阶段、称呼、还没答应的称呼（慢变；不含每天变化的数字）
        relationship_block = ""
        try:
            import relationship as _rel

            # 关系只在 agent 里每轮推进一次；这里只读（工具多步不会重复升）
            if not str(owner or "").startswith("qq_") and _perm.get("allow_relationship_prompt", True):
                relationship_block = _rel.block(owner or "local")
        except Exception:
            relationship_block = ""

        # ── 缓存边界 ──
        # 原则：**边界之前只放每轮都一样的东西**（字节级不变），边界之后才是会变的。
        #   之前把 register（随时段变）、partner_recent（每天变）、diary、rag 都放在前面，
        #   结果前缀几个小时就变一次，缓存命中率很低。
        # 语气范本：从原台词里挑几句。默认按会话轮换（同一场对话里稳定，才吃得到缓存）；
        # 设 XILIAN_VOICE_PER_TURN=1 可改成每轮换。
        try:
            import voice_samples as _vs

            _vs_key = (task or "") if _vs.PER_TURN else (session_id or "local")
            voice_samples_block = _vs.block(_vs_key)
        except Exception:
            voice_samples_block = ""

        STABLE_PREFIX = (
            f"{system_block}\n{fact_rule_block}\n{style_block}{voice_samples_block}\n{self_block}\n"
            f"{core_rules}\n{name_block}\n{source_block}"
            f"{facts_block}"
            f"{her_identity_block}"
            f"{relationship_block}"
        )
        # ── 边界之后：随时段/日期/检索/对话变化的一切 ──
        VOLATILE = (
            f"{register_block}"
            f"{partner_recent_block}\n{profile_block}{favorites_block}\n{diary_block}\n"
            f"{summary_block}\n{rag_block}\n{journal_block}\n"
            f"{fact_history_block}"
            f"{shared_block}\n{likes_block}\n{finds_block}\n{wants_block}{heard_block}{own_name_block}{origin_story_block}{self_reveal_block}{gift_line_block}{recall_block}"
            f"{heavy_block}"
            f"{callback_block}\n{her_day_block}{reading_now_block}{lyrics_block}"
            f"{care_block}{usage_block}{now_block}{gap_block}{last_talk_block}{unknown_name_block}{refuse_block}{promise_block}{story_block}{recall_block}{tell_story_block}{prefs_block}{weather_mute_block}{anchor_block}{deeds_block}{intents_block}{group_public_block}{guest_block}{still_hurt_block}{still_cold_block}{conflict_block}{next_detail_block}"
        )
        # 先结算上一轮（2026-11-23）：他这句可能是在回答她上一轮问的问题。
        # 起因：她问"是想撒娇，还是真有事"，他答"撒个娇啦"，
        # 下一轮她把这句当成了"你撒个娇"的指令——主客一倒，"叫不叫妈妈"就丢了。
        # 只在有历史时加：第一轮没有"上一轮"可结算。
        settle_block = ""
        if history:
            settle_block = (
                "\n<settle_last_turn>\n"
                "【先结算上一轮】\n"
                "他这句话，可能是在回答你上一轮问的问题（尤其是二选一、「是想…还是…」、"
                "或者你问过「要不要 / 好不好」）。\n"
                "先在心里答一句「他这是在应我哪一句」，按他的回答把话接下去；"
                "别把它当成一个新的指令重新理解。\n"
                "</settle_last_turn>\n"
            )
        return (
            STABLE_PREFIX + VOLATILE
            + f"\n{history_block}\n{settle_block}\n{obs_block}\n\n{repeat_block}{task_block}"
        )

def period_of(hour: int | None = None) -> str:
    """现在是哪个时段。"""
    from datetime import datetime as _dt

    h = _dt.now().hour if hour is None else int(hour)
    if 5 <= h < 8:
        return "早晨"
    if 8 <= h < 11:
        return "上午"
    if 11 <= h < 14:
        return "中午"
    if 14 <= h < 17:
        return "下午"
    if 17 <= h < 20:
        return "傍晚"
    if 20 <= h < 23:
        return "晚上"
    return "深夜"


def meal_at(hour: int | None = None) -> str:
    """这个点最该说的那一顿。"""
    from datetime import datetime as _dt

    h = _dt.now().hour if hour is None else int(hour)
    if 5 <= h < 10:
        return "早饭"
    if 10 <= h < 14:
        return "午饭"
    if 17 <= h < 21:
        return "晚饭"
    if h >= 21 or h < 5:
        return "夜宵（或者已经吃过了）"
    return "刚过饭点"

