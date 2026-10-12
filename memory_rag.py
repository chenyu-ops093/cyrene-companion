import chromadb
from chromadb.config import Settings
import json
import os
from openai import OpenAI
client = OpenAI(
    api_key=os.getenv("OPENAI_API_KEY") or os.getenv("MINIMAX_API_KEY"),
    base_url=os.getenv("OPENAI_BASE_URL", "https://api.minimaxi.com/v1")
)
def _expand_query(query):
    """用大模型把用户的问题扩展成关键词，用于精准检索"""
    prompt = f"""请将以下用户的问题，提取出3-5个用于数据库检索的关键词，只输出关键词，用空格隔开，不要有任何多余的文字。
用户问题：{query}"""
    try:
        resp = client.chat.completions.create(
            model=os.getenv("MODEL", "MiniMax-M3"),
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            timeout=10
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        print(f"查询扩展失败: {e}")
        return query # 失败就返回原句
class MemoryRAG:
    def __init__(self):
        # 数据库存到本地这个文件夹里
        self.client = chromadb.PersistentClient(path="./chroma_db")
        # 创建一个表（集合）
        self.collection = self.client.get_or_create_collection(name="xilian_memory")

    def add_memory(self, user_text, ai_text):
     if "mount/src" in os.getcwd(): # 判断云端
        return # 云端直接跳过，防止跨用户污染
    # ... 下面是你原来的代码，保持不变 ...
        """把一轮对话存进图书馆"""
        doc_id = str(hash(user_text + ai_text)) # 给这页书做个唯一编号
        content = f"伙伴：{user_text}\n昔涟：{ai_text}"
        
        # 如果已经存过就不重复存
        existing = self.collection.get(ids=[doc_id])
        if existing["ids"]:
            return
            
        self.collection.add(
            documents=[content],
            metadatas=[{"type": "chat"}],
            ids=[doc_id]
        )
    def search_lore(self, query, n_results=3):
        """去故事书架里翻找相关的设定"""
        # 获取专门的设定集合
        lore_collection = self.client.get_or_create_collection(name="xilian_lore")
        if lore_collection.count() == 0:
            return ""
            
        results = lore_collection.query(
            query_texts=[query],
            n_results=n_results
        )
        
        if not results["documents"] or not results["documents"][0]:
            return ""
            
        lore_str = "\n【关于昔涟的回忆与故事设定】\n"
        for doc in results["documents"][0]:
            lore_str += f"{doc}\n---\n"
        return lore_str
    
       
    def search_memory(self, query, n_results=5):
        """根据问题，去图书馆找相关的记忆（带智能查询扩展）"""
        if self.collection.count() == 0:
            return ""
        
        # 【核心修改】先扩展关键词，再去搜索！
        expanded_query = _expand_query(query)
        print(f"🔍 检索原句: {query} | 扩展后: {expanded_query}")
        
        results = self.collection.query(
            query_texts=[expanded_query], # 用扩展后的关键词去搜
            n_results=n_results
        )
        
        if not results["documents"] or not results["documents"][0]:
            return ""
            
        memory_str = "\n【与伙伴的记忆碎片】\n"
        for doc in results["documents"][0]:
            memory_str += f"{doc}\n---\n"
        return memory_str

# 创建一个全局实例
import streamlit as st  # 在文件最上面记得加这一行

# ... 上面是你的类代码 ...

# 替换掉原来的 rag = MemoryRAG()
@st.cache_resource(show_spinner=False)
def get_rag():
    return MemoryRAG()

rag = get_rag()