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
import re
import threading
import time

import chromadb
from openai import OpenAI

import config
from text_utils import strip_thinking

MEMORY_HEADER = "\n【与伙伴的记忆碎片】\n"
LORE_HEADER = "\n【关于昔涟的回忆与故事设定】\n"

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
    """用大模型把用户的问题扩展成关键词，用于精准检索（失败就退回原句）。"""
    query = (query or "").strip()
    if not query:
        return ""
    if query in _expand_cache:
        return _expand_cache[query]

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


class MemoryRAG:
    def __init__(self) -> None:
        self.client = None
        self.collection = None
        self.lore_collection = None
        self.error: str | None = None
        self._content_cache: set[str] | None = None
        self._init_client()

    # ---------------- 初始化 ----------------
    def _init_client(self) -> None:
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                self.client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
                self.collection = self.client.get_or_create_collection(name="xilian_memory")
                self.lore_collection = self.client.get_or_create_collection(name="xilian_lore")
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
    def add_memory(self, user_text: str, ai_text: str) -> bool:
        """把一轮对话存进长期记忆；成功返回 True，重复/失败返回 False。"""
        if self.collection is None:
            return False
        try:
            user_text = (user_text or "").strip()
            ai_text = (ai_text or "").strip()
            if not user_text or not ai_text:
                return False

            content = f"伙伴：{user_text}\n昔涟：{ai_text}"
            doc_id = "mem_" + hashlib.sha256(content.encode("utf-8")).hexdigest()[:24]

            existing = self.collection.get(ids=[doc_id])
            if existing.get("ids"):
                return False
            if _normalize(content) in self._known_contents():
                return False

            self.collection.add(
                documents=[content],
                metadatas=[
                    {
                        "type": "chat",
                        "ts": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "user": user_text[:200],
                    }
                ],
                ids=[doc_id],
            )
            if self._content_cache is not None:
                self._content_cache.add(_normalize(content))
            return True
        except Exception as exc:
            config.get_logger().warning("写入长期记忆失败：%s", exc)
            return False

    # ---------------- 检索 ----------------
    def _query(self, collection, query: str, n_results: int) -> list[str]:
        if collection is None or not query:
            return []
        try:
            total = collection.count()
            if total <= 0:
                return []
            n = max(1, min(int(n_results or 1), total))
            result = collection.query(query_texts=[query], n_results=n)
            docs = result.get("documents") or []
            return [d for d in (docs[0] if docs else []) if d]
        except Exception as exc:
            config.get_logger().warning("检索记忆失败：%s", exc)
            return []

    @staticmethod
    def _format(header: str, docs: list[str]) -> str:
        if not docs:
            return ""
        text = header
        for doc in docs:
            text += f"{doc}\n---\n"
        return text

    def recall(self, query: str, n_memory: int = 3, n_lore: int = 2) -> dict:
        """一轮对话只调用一次：同时检索聊天记忆与故事设定，并给出命中数。"""
        memory_docs: list[str] = []
        lore_docs: list[str] = []
        if n_memory and n_memory > 0:
            memory_docs = self._query(self.collection, _expand_query(query), n_memory)
        if n_lore and n_lore > 0:
            lore_docs = self._query(self.lore_collection, (query or "").strip(), n_lore)
        return {
            "memory": self._format(MEMORY_HEADER, memory_docs),
            "lore": self._format(LORE_HEADER, lore_docs),
            "memory_hits": len(memory_docs),
            "lore_hits": len(lore_docs),
        }

    def search_memory(self, query: str, n_results: int = 5) -> str:
        """根据问题，去记忆库找相关的记忆（带智能查询扩展）。"""
        return self.recall(query, n_memory=n_results, n_lore=0)["memory"]

    def search_lore(self, query: str, n_results: int = 3) -> str:
        """去故事书架里翻找相关的设定。"""
        return self.recall(query, n_memory=0, n_lore=n_results)["lore"]

    # ---------------- 统计 ----------------
    def counts(self) -> dict:
        def _count(collection) -> int:
            try:
                return int(collection.count()) if collection is not None else 0
            except Exception:
                return 0

        return {
            "ready": self.ready,
            "memory": _count(self.collection),
            "lore": _count(self.lore_collection),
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
