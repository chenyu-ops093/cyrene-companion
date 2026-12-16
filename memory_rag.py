"""长期记忆：ChromaDB 向量库。

对外接口保持原样（rag.add_memory / rag.search_memory / rag.search_lore），
新增 recall() 用于「一轮只检索一次」并返回命中统计（给 trace 用）。

相比旧版修掉的问题
1. 文档 ID 从 str(hash(...)) 换成 sha256：跨进程稳定，重启后不会重复入库。
2. 每条记忆带时间戳等 metadata，方便以后筛选/清理/展示。
3. n_results 按集合实际条数收敛，杜绝「请求条数 > 实际条数」的报错。
4. 不再强制依赖 streamlit：脚本里也能直接 import（run_eval.py 不再刷警告）。
5. 向量库/查询扩展任何一步失败都降级返回空串，绝不把对话带崩。
"""

from __future__ import annotations

import datetime
import hashlib
import os
import re
import threading
import time

import config
from text_utils import strip_thinking

# 近记忆轻微优先：只在距离接近时起作用（最多 +0.06），不会压过相关性
_RECENCY_ON = os.getenv("XILIAN_MEMORY_RECENCY", "1").strip().lower() not in (
    "0",
    "false",
    "off",
    "no",
)


def _recency_penalty(meta: dict | None) -> float:
    """越旧越大（0~0.06）；没有时间戳的老条目不加权。"""
    ts = str((meta or {}).get("ts") or "")[:10]
    try:
        day = datetime.date.fromisoformat(ts)
        months = max(0.0, (datetime.date.today() - day).days / 30.0)
        return min(0.06, 0.01 * months)
    except Exception:
        return 0.0

try:  # 云端/小程序部署可以完全不装 chromadb（XILIAN_LONG_TERM_MEMORY=0）
    import chromadb
except Exception as _chroma_error:  # pragma: no cover
    chromadb = None
    _CHROMA_IMPORT_ERROR = str(_chroma_error)

try:
    from openai import OpenAI
except Exception:  # pragma: no cover
    OpenAI = None

MEMORY_HEADER = "\n【与伙伴的记忆碎片】（括号是多久以前的事，说起来要带上时间感）\n"
LORE_HEADER = "\n【关于昔涟的回忆与故事设定】\n"
RECOLLECTION_HEADER = "\n【她自己记得的样子（第一人称，用这个口吻讲）】\n"
BOOK_VIEW_WORDS = (
    "书", "读", "章", "作者", "观点", "故事", "小说", "小王子", "苏菲",
    "情节", "结局", "角色", "主角", "书里", "这本", "那句", "讲的",
)


BOOK_VIEW_HEADER = "\\n【你自己读完之后写下的看法】（这些是你自己的判断，不是书里的原话）\\n"

OPINION_HEADER = "\n【她对某些事的态度（说自己的看法时用）】\n"
LINES_HEADER = "\n【她自己说过的原话（需要时可以照原句说）】\n"
PRINCIPLE_HEADER = "【她的判断方式（相关时参照，不是台词）】"
READING_HEADER = "【她读过的（道听途说，可以不同意，也别说成事实）】"
BOOK_HEADER = "【她读过/正在读的书（她的读书笔记）】"

_client_lock = threading.Lock()
_llm_client: OpenAI | None = None
_expand_cache: dict[str, str] = {}


def _llm() -> OpenAI | None:
    global _llm_client
    if _llm_client is None:
        with _client_lock:
            if _llm_client is None:
                key = config.api_key()
                if not key:
                    return None
                try:
                    _llm_client = OpenAI(api_key=key, base_url=config.base_url())
                except Exception as exc:
                    config.get_logger().warning("查询扩展客户端初始化失败：%s", exc)
                    return None
    return _llm_client


def _expand_query(query: str) -> str:
    """用大模型把用户的问题扩展成关键词，用于精准检索（失败就退回原句）。

    ⚠️ 性能注意：这里会**额外调用一次大模型**（2~4 秒）。日常聊天里绝大多数是短句，
    扩展关键词毫无收益，却要付这笔延迟 —— 所以短句直接原样检索。
    """
    query = (query or "").strip()
    if not query:
        return ""
    if query in _expand_cache:
        return _expand_cache[query]

    # 短句 / 非提问：不做关键词扩展（省掉一次模型调用）
    looks_like_question = any(mark in query for mark in ("?", "？", "记得", "上次", "以前", "那天", "什么时候", "为什么", "怎么"))
    if len(query) <= 28 and not looks_like_question:
        _expand_cache[query] = query if len(_expand_cache) < 256 else query
        return query

    client = _llm()
    if client is None:
        return query

    prompt = f"""请将以下用户的问题，提取出3-5个用于数据库检索的关键词，只输出关键词，用空格隔开，不要有任何多余的文字。
用户问题：{query}"""
    try:
        resp = client.chat.completions.create(
            model=config.model_name(),
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            timeout=10,
        )
        text = (resp.choices[0].message.content or "").strip()
        text = strip_thinking(text)
        text = re.sub(r"\s+", " ", text).strip()[:200] or query
    except Exception as exc:
        config.get_logger().warning("查询扩展失败，改用原句检索：%s", exc)
        text = query

    if len(_expand_cache) < 256:
        _expand_cache[query] = text
    return text


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


_ENTITY_TERMS = (
    "翁法罗斯", "德谬歌", "迷迷", "昔涟", "PhiLia093", "33550336", "爱莉希雅",
    "浮黎", "铁墓", "无漏净子", "仪式剑", "如我所书", "哀丽", "真名", "笔名",
    "善见天", "黄金裔", "火种", "白厄", "三月七", "风堇", "黑塔", "开拓者", "伙伴",
    "迷路迷境", "笛哨", "水晶花", "永劫", "轮回", "记忆星神", "命途", "岁月",
    "忘川", "欢愉", "往昔的涟漪", "摩斯", "剧透", "道别", "粉色", "可爱",
    "不喜欢", "讨厌", "害怕", "最喜欢", "来古士", "铁墓", "翁法罗斯之心", "空白", "盗火行者", "永劫回归", "仪式剑", "两半", "收梢",
)

# 太常见的二字片段：撞上了不算"相关"（否则"最近"就能捞出一堆旧账）
_LEX_STOP = frozenset(
    {
        "最近", "今天", "明天", "昨天", "现在", "感觉", "觉得", "还是", "什么",
        "可以", "真的", "就是", "这个", "那个", "我们", "你们", "伙伴", "人家",
        "时候", "一点", "有点", "好像", "但是", "因为", "所以", "如果", "已经",
        "可能", "应该", "需要", "知道", "然后", "其实", "不过", "而且", "没有",
        "还不", "不是", "一下", "这么", "那么", "怎么", "为什么", "时候",
    }
)


def _lore_self_question(query: str) -> bool:
    """这句问的是她自己吗（补了「昔涟」前缀就算）。"""
    q = (query or "").strip()
    return bool(q) and _lore_query_for(q) != q


def _lore_anchor_ok(query: str, doc: str) -> bool:
    """设定卡和原问句有没有锚：实体词命中，或至少一个双字重合。"""
    q = str(query or "")
    d = str(doc or "")
    for e in _ENTITY_TERMS:
        if e in q and e in d:
            return True
    return _lexical_overlap(q, d) >= 1


def _lore_query_for(query: str) -> str:
    """lore 检索用的 query：第二人称问句补「昔涟」帮向量命中；
    但问句点了别人的名字（"你认识流萤吗"）就不补 —— 补了之后跟自己的设定卡
    距离只有 0.82，随便一张卡都会被当成命中（2026-12-16）。
    """
    _lq = (query or "").strip()
    if not _lq:
        return _lq
    if any(w in _lq for w in ("昔涟", "迷迷", "德谬歌", "爱莉")):
        return _lq
    if not any(w in _lq for w in ("你", "人家")):
        return _lq
    try:
        import unknown_name as _un

        if _un.find_name(_lq):
            return _lq
    except Exception:
        pass
    return "昔涟 " + _lq


def _lexical_overlap(query: str, doc: str) -> int:
    """统计 query 与 doc 有多少个共同的"双字片段"（粗略的词重合度）。

    泛词（最近/今天/感觉/什么…）不算：11-25 那次就是靠一个「最近」
    把两周前的买电脑对话捞了出来，然后她顺着旧事聊电脑去了。
    """
    import re

    def norm(s: str) -> str:
        return re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", s or "").lower()

    q, d = norm(query), norm(doc)
    if len(q) < 2:
        return 0
    qgrams = {q[i:i + 2] for i in range(len(q) - 1)} - _LEX_STOP
    dgrams = {d[i:i + 2] for i in range(len(d) - 1)}
    return len(qgrams & dgrams)


def _keyword_tokens(query: str) -> list[str]:
    r"""抽出适合做字面匹配的 token：拉丁字母串（≥3）、4 位以上数字、补零编号（如 093）。

    为什么单列 0\d{2,}
        "093 倒过来是什么" 里的 093 是她的编号，向量检索抓不住（跟"旋转/真我"都不近），
        而 4 位门槛又把它漏了 —— 于是她只能按字面答"390"。补零的三位数基本都是编号，值得兜底。
    """
    import re

    tokens = re.findall(r"[A-Za-z][A-Za-z0-9_]{2,}|\d{4,}|0\d{2,}", query or "")
    # 去重保序
    seen: set[str] = set()
    out: list[str] = []
    for token in tokens:
        low = token.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(token)
    return out[:3]

# 记忆里的"她自己的话"会被当成语言范本（今天累 → 照抄上次的安慰）。
# 所以进提示词时把「昔涟：」那半截压成大意，只留事实和发生过什么。
# XILIAN_MEMORY_DIGEST=0 可以关掉。
_DIGEST_MAX = 18


def _digest_doc(doc: str) -> str:
    import os as _os

    if _os.getenv("XILIAN_MEMORY_DIGEST", "1") in ("0", "false", "no", "off"):
        return doc
    try:
        if "昔涟：" not in doc:
            return doc
        head, _, tail = doc.partition("昔涟：")
        tail = tail.strip()
        # 只压"一整句话"的情况；短句（≤18 字）不动，免得丢信息
        if len(tail) <= _DIGEST_MAX:
            return doc
        gist = tail[:_DIGEST_MAX].rstrip("，。！？… ")
        return f"{head}昔涟：（回了一句大意：{gist}…）"
    except Exception:
        return doc


class MemoryRAG:
    def __init__(self) -> None:
        self.client = None
        self.collection = None
        self.lore_collection = None
        self.recollection_collection = None
        self.opinion_collection = None
        self.lines_collection = None
        self.error: str | None = None
        self._content_cache: set[str] | None = None
        if not config.long_term_memory_enabled():
            self.error = "长期记忆已关闭（XILIAN_LONG_TERM_MEMORY=0）：只保留当前会话的短期记忆"
            config.get_logger().info(self.error)
            return
        if chromadb is None:
            self.error = f"没有安装 chromadb，长期记忆不可用：{_CHROMA_IMPORT_ERROR}"
            config.get_logger().warning(self.error)
            return
        self._init_client()

    # ---------------- 初始化 ----------------
    def _init_client(self) -> None:
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                from zh_embedding import ZhEmbeddingFunction

                _ef = ZhEmbeddingFunction()
                self.client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
                self.collection = self.client.get_or_create_collection(
                    name="xilian_memory", embedding_function=_ef
                )
                self.lore_collection = self.client.get_or_create_collection(
                    name="xilian_lore", embedding_function=_ef
                )
                self.recollection_collection = self.client.get_or_create_collection(
                    name="xilian_recollection", embedding_function=_ef
                )
                self.opinion_collection = self.client.get_or_create_collection(
                    name="xilian_opinion", embedding_function=_ef
                )
                self.lines_collection = self.client.get_or_create_collection(
                    name="xilian_lines", embedding_function=_ef
                )
                self.principle_collection = self.client.get_or_create_collection(
                    name="xilian_principle", embedding_function=_ef
                )
                self.reading_collection = self.client.get_or_create_collection(
                    name="xilian_reading", embedding_function=_ef
                )
                self.book_collection = self.client.get_or_create_collection(
                    name="xilian_book_notes", embedding_function=_ef
                )
                self.book_view_collection = self.client.get_or_create_collection(
                    name="xilian_book_view", embedding_function=_ef
                )
                self.error = None
                return
            except Exception as exc:  # 数据库被占用 / 文件损坏等情况
                last_error = exc
                time.sleep(0.4 * (attempt + 1))
        self.error = str(last_error)
        config.get_logger().warning("向量库初始化失败，长期记忆本轮不可用：%s", last_error)

    @property
    def ready(self) -> bool:
        return self.collection is not None

    # ---------------- 去重辅助 ----------------
    def _known_contents(self) -> set[str]:
        """库内已有内容的集合（旧数据的 ID 是随机 hash，只能靠内容去重）。"""
        if self._content_cache is None:
            contents: set[str] = set()
            try:
                if self.collection is not None and self.collection.count() <= 5000:
                    data = self.collection.get()
                    contents = {_normalize(d) for d in (data.get("documents") or [])}
            except Exception as exc:
                config.get_logger().warning("读取记忆内容索引失败：%s", exc)
            self._content_cache = contents
        return self._content_cache

    # ---------------- 写入 ----------------
    def add_memory(self, user_text: str, ai_text: str, session_id: str | None = None, owner: str = "local") -> bool:
        """把一轮对话存进长期记忆；成功返回 True，重复/失败返回 False。

        session_id / owner 会写进 metadata：默认检索是「跨会话共享」的，
        但需要时可以只在本会话范围内回忆（多用户隔离也靠 owner）。
        """
        if self.collection is None or not config.long_term_memory_enabled():
            return False
        try:
            user_text = (user_text or "").strip()
            ai_text = (ai_text or "").strip()
            if not user_text or not ai_text:
                return False

            now = datetime.datetime.now()
            day = now.strftime("%Y-%m-%d")
            # 情节要带「哪天」：以后检索回来，日期是事件的锚，不是写入的副产品
            content = f"[{day}] 伙伴：{user_text}\n昔涟：{ai_text}"
            doc_id = "mem_" + hashlib.sha256(content.encode("utf-8")).hexdigest()[:24]

            existing = self.collection.get(ids=[doc_id])
            if existing.get("ids"):
                return False
            if _normalize(content) in self._known_contents():
                return False

            metadata = {
                "type": "chat",
                "day": day,
                "ts": now.strftime("%Y-%m-%d %H:%M:%S"),
                "user": user_text[:200],
                "owner": owner,
                # —— 记忆质量字段（2026-12-10 加）——
                # 一轮真实对话 = 双方共同经历，可信度满、直接 active
                "category": "shared_event",
                "source": "shared_experience",
                "confidence": 1.0,
                "importance": 3,
                "status": "active",
            }
            if session_id:
                metadata["session_id"] = session_id

            self.collection.add(
                documents=[content],
                metadatas=[metadata],
                ids=[doc_id],
            )
            if self._content_cache is not None:
                self._content_cache.add(_normalize(content))
            return True
        except Exception as exc:
            config.get_logger().warning("写入长期记忆失败：%s", exc)
            return False

    # ---------------- 检索 ----------------
    def warm_up(self) -> bool:
        """预热：先把本地嵌入模型加载起来（冷启动要 2~5 秒）。

        在应用启动时后台跑一次，用户发第一句话时就不用再等这段。
        """
        try:
            if self.collection is None:
                return False
            if self.collection.count() <= 0:
                return False
            self.collection.query(query_texts=["预热"], n_results=1)
            return True
        except Exception as exc:
            config.get_logger().warning("预热检索失败（忽略）：%s", exc)
            return False

    def _query(
        self,
        collection,
        query: str,
        n_results: int,
        where: dict | None = None,
        gate: float | None = None,
        max_distance: float | None = None,
        strict: bool = True,
        lexical_gate: bool = False,
        entity_query: str | None = None,
    ) -> list[str]:
        """检索。gate/max_distance 是"别把不相关的记忆塞给她"的两道闸门。

        - gate：最好的一条距离都大于它 → 判定"这个话题没有相关记忆"，一条都不注入
        - max_distance：保留那些离问题足够近的（避免"凑数"的弱相关卡片混进来）
        距离越小越相关（chromadb 默认 L2）。

        lexical_gate：聊天记忆专用——除了距离，还要求真有几个词重合。
        人说话短，"最近钱不够"和"两星期前聊过买电脑"在向量空间里很近，
        但主题完全不同；只靠距离会把旧事当成这一轮的话题（11-25 那次）。
        """
        if collection is None or not query:
            return []
        try:
            total = collection.count()
            if total <= 0:
                return []
            n = max(1, min(int(n_results or 1), total))
            kwargs = {
                "query_texts": [query],
                "n_results": n,
                "include": ["documents", "distances", "metadatas"],
            }
            if where:
                kwargs["where"] = where
            result = collection.query(**kwargs)
            docs = (result.get("documents") or [[]])[0]
            dists = (result.get("distances") or [[]])[0]
            metas = (result.get("metadatas") or [[]])[0]

            # 记忆质量过滤：状态 / 来源 / 可信度
            #   只对**我们自己写的聊天记忆/候选**生效（type=chat / candidate）。
            #   设定卡（lore）、回忆卡（recollection）、读书卡（reading）的 source 是
            #   中文主题名或 URL，不是"来源代码"—— 2026-12-14 这里曾把它们全过滤掉，
            #   导致她讲不出翁法罗斯、读书块也是空的。
            try:
                _ALLOWED = {
                    "user_explicit", "shared_experience", "character_lore",
                    "character_experience", "external_source",
                }
                _keep = []
                for _i, _m in enumerate(metas or []):
                    _m = _m or {}
                    _typ = str(_m.get("type") or "")
                    if _typ not in ("chat", "candidate"):
                        _keep.append(_i)   # 知识卡不过质量闸门
                        continue
                    if str(_m.get("status") or "active") not in ("active", ""):
                        continue
                    _src = _m.get("source")
                    if _src and str(_src) not in _ALLOWED:
                        continue
                    try:
                        _conf = float(_m.get("confidence", 1.0))
                    except Exception:
                        _conf = 1.0
                    if _conf < 0.75:
                        continue
                    _keep.append(_i)
                if len(_keep) != len(metas or []):
                    docs = [docs[i] for i in _keep if i < len(docs)]
                    dists = [dists[i] for i in _keep if i < len(dists)]
                    metas = [metas[i] for i in _keep if i < len(metas)]
            except Exception:
                pass
            # 每条记忆带上「多久之前」，让她说旧事时有时间感
            try:
                from partner_life import _rel

                if metas and len(metas) == len(docs):
                    docs = [
                        (
                            f"（{_rel(str((m or {}).get('ts') or '')[:10])}）{d}"
                            if (m or {}).get("ts")
                            else d
                        )
                        for d, m in zip(docs, metas)
                    ]
            except Exception:
                pass
            pairs = [(d, float(dist)) for d, dist in zip(docs, dists) if d]
            # 近记忆轻微优先：两条距离只差一点点时，先给新的那条（旧事压新事是实测问题）
            if lexical_gate and _RECENCY_ON and metas and len(metas) == len(pairs):
                _ranked = sorted(
                    zip(pairs, metas),
                    key=lambda x: float(x[0][1]) + _recency_penalty(x[1]),
                )
                pairs = [p for p, _ in _ranked]

            # 三档判据：
            # 1) 距离很近（<=0.95）→ 直接收
            # 2) 问题里有"实体词"且文档里也有 → 收（专名/概念题靠这个，最准）
            # 3) 其余：要求距离 <=1.05 且至少 1 个共同双字 → 收（兜住表述不同的问法）
            # 闲聊类问题既没有实体词、距离又远 → 一条都不收
            strong = []
            if not strict:
                # 聊天记忆：按距离截断；开了 lexical_gate 时还要求真有几个词重合
                for doc_text, dist in pairs:
                    if max_distance is not None and dist > max_distance:
                        continue
                    if lexical_gate and dist > 0.95 and _lexical_overlap(query, doc_text) < 1:
                        continue
                    strong.append((doc_text, dist))
                return [d for d, _ in strong]

            _eq = query if entity_query is None else entity_query
            entities_in_query = [e for e in _ENTITY_TERMS if e in _eq]
            # 聊天记忆的"足够近"门槛要更严：0.95 太宽，会把"最近在买东西"和
            # "两周前的买电脑"放进来（实测 0.86）。真同一件事的对话通常在 0.6 上下。
            _near = 0.75 if lexical_gate else 0.95
            for doc_text, dist in pairs:
                if max_distance is not None and dist > max_distance:
                    continue
                if dist <= _near:
                    strong.append((doc_text, dist))
                    continue
                if entities_in_query and any(e in doc_text for e in entities_in_query):
                    strong.append((doc_text, dist))
                    continue
                # 3) 表述不同但共享至少一个双字片段：距离放到 1.05
                #    （capped 到调用方给的 max_distance，避免超过闸门）
                _lex_cap = 1.05 if max_distance is None else min(1.05, float(max_distance))
                _need = 2 if lexical_gate else 1
                if dist <= _lex_cap and _lexical_overlap(query, doc_text) >= _need:
                    strong.append((doc_text, dist))

            if not strong:
                # 关键词兜底：查询里带拉丁字母/长数字（如 PhiLia093、33550336）时，
                # 向量匹配常常抓不住，直接按字面包含来查
                tokens = _keyword_tokens(query)
                for token in tokens:
                    try:
                        got = collection.get(
                            where_document={"$contains": token}, include=["documents"]
                        )
                        docs_found = [d for d in (got.get("documents") or []) if d]
                        if docs_found:
                            return docs_found[:n]
                    except Exception:
                        continue
            return [d for d, _ in strong]
        except Exception as exc:
            config.get_logger().warning("检索记忆失败：%s", exc)
            return []

    @staticmethod
    def _format(header: str, docs: list[str]) -> str:
        if not docs:
            return ""
        # 只有「聊天记忆」需要压（她自己的原话最容易变成范本）；
        # lore / 台词 / 读数 这些是设定和素材，压了会丢信息。
        digest = "记忆" in header or "memory" in header.lower()
        text = header
        for doc in docs:
            text += f"{(_digest_doc(doc) if digest else doc)}\n---\n"
        return text

    def recall(
        self,
        query: str,
        n_memory: int = 3,
        n_lore: int = 3,
        n_recollection: int = 2,
        n_opinion: int = 2,
        n_lines: int = 2,
        n_principle: int = 2,
        n_reading: int = 2,
        n_book: int = 2,
        n_book_view: int = 2,
        session_id: str | None = None,
        owner: str | None = None,
    ) -> dict:
        """一轮对话只调用一次：同时检索聊天记忆与故事设定，并给出命中数。

        默认跨会话共享长期记忆（她能一直记得你）；传入 session_id 时只在本会话范围内回忆。
        传入 owner（且不是 "local"）时只检索这个用户自己的记忆 —— 多用户隔离靠它。
        """
        memory_docs: list[str] = []
        lore_docs: list[str] = []
        recollection_docs: list[str] = []
        opinion_docs: list[str] = []
        lines_docs: list[str] = []
        principle_docs: list[str] = []
        reading_docs: list[str] = []
        book_docs: list[str] = []
        book_view_docs: list[str] = []

        conditions: list[dict] = []
        if session_id:
            conditions.append({"session_id": session_id})
        # 严格按人隔离：伙伴（local）也只捞自己的，避免把别人的话记成"你俩说的"
        if owner and owner != "local":
            conditions.append({"owner": owner})
        elif owner == "local":
            conditions.append({"owner": "local"})
        if not conditions:
            where = None
        elif len(conditions) == 1:
            where = conditions[0]
        else:
            where = {"$and": conditions}

        if n_memory and n_memory > 0 and self._count(self.collection) > 0:
            # 库是空的时候直接跳过：省掉一次查询扩展的模型调用
            # STRICT_MEMORY：先严后松 —— 严的时候宁可不给，也别硬塞不相关的
            _q = _expand_query(query)
            memory_docs = self._query(
                self.collection,
                _q,
                int(n_memory or 2),
                where=where,
                max_distance=1.05,
                strict=True,
                lexical_gate=True,
            )
            if not memory_docs:
                # 严格档空手而归 → 放宽一次，只补 1 条，别塞满
                memory_docs = self._query(
                    self.collection,
                    _q,
                    1,
                    where=where,
                    max_distance=1.25,
                    strict=False,
                    lexical_gate=True,
                )
        lore_query = (query or "").strip()

        if n_lore and n_lore > 0:
            # 设定卡是第三人称写的（"昔涟是笔名…"），问句却是第二人称（"你的真名是什么"）。
            # 只差这一步，"你的真名"距离 1.09 捞不到，补上"昔涟"就到 0.67 直接命中。
            _lq = _lore_query_for(lore_query)
            lore_docs = self._query(
                self.lore_collection, _lq, n_lore, gate=None, max_distance=1.30,
                entity_query=lore_query,
            )
            # 2026-12-16 通用相关性闸：不是问她自己、又没有任何锚的卡 → 不收
            if lore_docs and _lq == lore_query:
                lore_docs = [d for d in lore_docs if _lore_anchor_ok(lore_query, d)]
            # 去重：同一段内容（或开头 20 字一样）只留一次，别让两张同源卡互相挤位置
            _seen, _uniq = set(), []
            for _d in lore_docs:
                _k = "".join(str(_d).split())[:20]
                if _k and _k not in _seen:
                    _seen.add(_k)
                    _uniq.append(_d)
            lore_docs = _uniq
        if n_recollection and n_recollection > 0:
            try:
                if self._count(self.recollection_collection) > 0:
                    recollection_docs = self._query(
                        self.recollection_collection,
                        (query or "").strip(),
                        n_recollection,
                        gate=1.00,
                        max_distance=1.20,
                    )
            except Exception:
                recollection_docs = []
        if n_opinion and n_opinion > 0:
            try:
                if self._count(self.opinion_collection) > 0:
                    opinion_docs = self._query(self.opinion_collection, (query or "").strip(), n_opinion, gate=None, max_distance=1.25)
            except Exception:
                opinion_docs = []
        if n_lines and n_lines > 0:
            try:
                if self._count(self.lines_collection) > 0:
                    lines_docs = self._query(self.lines_collection, lore_query, n_lines, gate=None, max_distance=1.20)
            except Exception:
                lines_docs = []

        # 她在读的书（读书笔记）
        if n_book and n_book > 0:
            try:
                if self._count(self.book_collection) > 0:
                    book_docs = self._query(
                        self.book_collection,
                        lore_query,
                        n_book,
                        gate=None,
                        max_distance=1.05,
                        strict=False,
                    )
            except Exception:
                book_docs = []

        # 她自己的读书结论（只有聊到书/读/观点时才捞，别的时候不打扰）
        if n_book_view and n_book_view > 0 and BOOK_VIEW_WORDS and any(
            w in (query or "") for w in BOOK_VIEW_WORDS
        ):
            try:
                if self._count(self.book_view_collection) > 0:
                    book_view_docs = self._query(
                        self.book_view_collection,
                        lore_query,
                        n_book_view,
                        gate=None,
                        max_distance=1.18,
                        strict=False,
                    )
            except Exception:
                book_view_docs = []

        # 他点名了某一本/某一篇（《…》）→ 直接按名字把她的摘录捞出来，
        # 不然向量检索会被别的书挤掉，她就会说"人家没读过这本"
        _named: list[str] = []
        try:
            import re as _re_n

            for _m in _re_n.findall(r"《([^》]{2,30})》", str(query or "")):
                _title = _m.strip()
                if not _title:
                    continue
                for _col, _field in ((getattr(self, "reading_collection", None), "title"),
                                     (getattr(self, "book_collection", None), "book")):
                    if _col is None:
                        continue
                    try:
                        got = _col.get(where={_field: _title}, include=["documents"], limit=4)
                        for _d in (got.get("documents") or []):
                            if _d and _d not in _named:
                                _named.append(str(_d))
                    except Exception:
                        continue
        except Exception:
            _named = []

        # 她读过的（网络内容只以"她的笔记"形式存在）
        if n_reading and n_reading > 0:
            try:
                if self._count(self.reading_collection) > 0:
                    # 他要是问"原话/原文"，就专门捞「原文摘录」那几条
                    _ask_quote = any(
                        w in str(query or "")
                        for w in ("原话", "原文", "怎么写的", "原句", "一字不差", "怎么说的")
                    )
                    _q = (str(query or "") + " 原文摘录") if _ask_quote else lore_query
                    reading_docs = self._query(
                        self.reading_collection,
                        _q,
                        max(int(n_reading), 4) if _ask_quote else n_reading,
                        gate=None,
                        max_distance=1.05 if not _ask_quote else 1.2,
                        strict=False,
                    )
            except Exception:
                reading_docs = []

        # 取舍原则：只在她需要判断时出现（实测：相关 0.89~0.97，无关 ≥1.08）
        if n_principle and n_principle > 0:
            try:
                if self._count(self.principle_collection) > 0:
                    principle_docs = self._query(
                        self.principle_collection,
                        lore_query,
                        n_principle,
                        gate=None,
                        max_distance=1.02,
                        strict=False,
                    )
            except Exception:
                principle_docs = []
        return {
            "memory": self._format(MEMORY_HEADER, memory_docs),
            "lore": self._format(LORE_HEADER, lore_docs),
            "recollection": self._format(RECOLLECTION_HEADER, recollection_docs),
            "recollection_hits": len(recollection_docs),
            "opinion": self._format(OPINION_HEADER, opinion_docs),
            "opinion_hits": len(opinion_docs),
            "lines": self._format(LINES_HEADER, lines_docs),
            "lines_hits": len(lines_docs),
            "principle": self._format(PRINCIPLE_HEADER, principle_docs),
            "principle_hits": len(principle_docs),
            "reading": self._format(READING_HEADER, (_named + reading_docs)[:6]),
            "reading_hits": len(reading_docs),
            "book": self._format(BOOK_HEADER, book_docs),
            "book_view": "\n".join(book_view_docs),
            "book_hits": len(book_docs),
            "memory_hits": len(memory_docs),
            "lore_hits": len(lore_docs),
            "scoped": where is not None,
        }

    def search_memory(
        self,
        query: str,
        n_results: int = 5,
        session_id: str | None = None,
        owner: str | None = None,
    ) -> str:
        """根据问题，去记忆库找相关的记忆（带智能查询扩展）。"""
        return self.recall(query, n_memory=n_results, n_lore=0, session_id=session_id, owner=owner)["memory"]

    def search_lore(self, query: str, n_results: int = 3) -> str:
        """去故事书架里翻找相关的设定。"""
        return self.recall(query, n_memory=0, n_lore=n_results)["lore"]

    # ---------------- 管理（列表 / 删除单条） ----------------
    def list_memories(self, owner: str | None = None, limit: int = 50, offset: int = 0) -> list[dict]:
        """列出记忆条目（给「记忆管理」界面用）。owner 非 local 时只看自己的。"""
        if self.collection is None or not config.long_term_memory_enabled():
            return []
        kwargs: dict = {
            "include": ["metadatas", "documents"],
            "limit": max(1, min(int(limit or 50), 200)),
            "offset": max(0, int(offset or 0)),
        }
        if owner and owner != "local":
            kwargs["where"] = {"owner": owner}
        try:
            data = self.collection.get(**kwargs)
        except Exception as exc:
            config.get_logger().warning("列出记忆失败：%s", exc)
            return []

        out = []
        for doc_id, meta, doc in zip(
            data.get("ids") or [], data.get("metadatas") or [], data.get("documents") or []
        ):
            meta = meta or {}
            out.append(
                {
                    "id": doc_id,
                    "text": doc or "",
                    "ts": meta.get("ts"),
                    "session_id": meta.get("session_id"),
                    "owner": meta.get("owner", "local"),
                    "user": meta.get("user", ""),
                }
            )
        return out

    def list_owned(self, owner: str = "local", limit: int = 50, offset: int = 0) -> list[dict]:
        """只列这个 owner 的记忆（local 也不混进群友/访客的）。管理界面用。"""
        if self.collection is None or not config.long_term_memory_enabled():
            return []
        try:
            data = self.collection.get(
                include=["metadatas", "documents"],
                where={"owner": owner or "local"},
                limit=max(1, min(int(limit or 50), 200)),
                offset=max(0, int(offset or 0)),
            )
        except Exception as exc:
            config.get_logger().warning("列出记忆失败：%s", exc)
            return []

        out = []
        for doc_id, meta, doc in zip(
            data.get("ids") or [], data.get("metadatas") or [], data.get("documents") or []
        ):
            meta = meta or {}
            out.append(
                {
                    "id": doc_id,
                    "text": doc or "",
                    "ts": meta.get("ts"),
                    "session_id": meta.get("session_id"),
                    "owner": meta.get("owner", owner or "local"),
                    "user": meta.get("user", ""),
                }
            )
        return out

    def delete_memory(self, doc_id: str, owner: str | None = None) -> bool:
        """删除某条记忆（连同归属校验）。"""
        if self.collection is None or not doc_id or not config.long_term_memory_enabled():
            return False
        try:
            data = self.collection.get(ids=[doc_id], include=["metadatas"])
            if not (data.get("ids") or []):
                return False
            meta = (data.get("metadatas") or [{}])[0] or {}
            if owner and owner != "local" and meta.get("owner") != owner:
                return False
            self.collection.delete(ids=[doc_id])
            self._content_cache = None  # 让内容去重索引失效
            return True
        except Exception as exc:
            config.get_logger().warning("删除记忆失败：%s", exc)
            return False

    # ---------------- 统计 ----------------
    def _count(self, collection) -> int:
        try:
            return int(collection.count()) if collection is not None else 0
        except Exception:
            return 0

    def _count_filtered(self, collection, where: dict) -> int:
        if collection is None:
            return 0
        try:
            data = collection.get(where=where, include=["metadatas"])
            return len(data.get("ids") or [])
        except Exception as exc:
            config.get_logger().warning("按 owner 统计记忆失败：%s", exc)
            return 0

    def counts(self, owner: str | None = None) -> dict:
        """记忆条数；传 owner（非 local）时只统计这个用户自己的对话记忆。

        故事设定（lore）是全局共享的，不做 owner 过滤。
        """
        memory = self._count(self.collection)
        if owner and owner != "local":
            memory = self._count_filtered(self.collection, {"owner": owner})
        return {
            "ready": self.ready,
            "memory": memory,
            "lore": self._count(self.lore_collection),
            "error": self.error,
        }


_rag_instance: MemoryRAG | None = None
_rag_lock = threading.Lock()


def get_rag() -> MemoryRAG:
    """全局单例（进程内只初始化一次向量库）。"""
    global _rag_instance
    if _rag_instance is None:
        with _rag_lock:
            if _rag_instance is None:
                _rag_instance = MemoryRAG()
    return _rag_instance


rag = get_rag()
