import os
import json
import chromadb
import streamlit as st
from dotenv import load_dotenv
from openai import OpenAI

# 强制加载 .env 文件
load_dotenv()

# 初始化大模型客户端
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
        text = resp.choices[0].message.content.strip()
        # 【核心修复】强制过滤掉 <think> 标签及其内容
        import re
        text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()
        return text
    except Exception as e:
        print(f"查询扩展失败: {e}")
        return query


class MemoryRAG:
    def __init__(self):
        # 数据库存到本地这个文件夹里
        self.client = chromadb.PersistentClient(path="./chroma_db")
        # 创建一个表（集合）
        self.collection = self.client.get_or_create_collection(name="xilian_memory")

    def add_memory(self, user_text, ai_text):
        """把一轮对话存进图书馆"""
        #print("🔥🔥🔥 1. 确实进入了 add_memory 函数！")
        
        try:
           # print(f"🔥🔥🔥 2. 当前集合名字: {self.collection.name}")
            
            # 生成唯一ID和内容
            doc_id = str(hash(user_text + ai_text))
            content = f"伙伴：{user_text}\n昔涟：{ai_text}"
            
            # 检查是否已存在
            existing = self.collection.get(ids=[doc_id])
            if existing["ids"]:
                #print("⏭️ 3. 这条记忆已经存在，跳过。")
                return
                
            #print("🔥🔥🔥 4. 准备执行 add 写入操作...")
            
            # 写入数据库
            self.collection.add(
                documents=[content],
                metadatas=[{"type": "chat"}],
                ids=[doc_id]
            )
            #print("🔥🔥🔥 5. add 执行完成！")
            
            # 写入后立刻查询数量确认
            current_count = self.collection.count()
            #print(f"🔥🔥🔥 6. 写入后检查条数: {current_count}")
            
        except Exception as e:
            print(f"❌ 致命错误: {e}")
            import traceback
            traceback.print_exc()

    def search_memory(self, query, n_results=5):
        """根据问题，去图书馆找相关的记忆（带智能查询扩展）"""
        if self.collection.count() == 0:
            return ""
        
        # 先扩展关键词，再去搜索
        expanded_query = _expand_query(query)
        print(f"🔍 检索原句: {query} | 扩展后: {expanded_query}")
        
        results = self.collection.query(
            query_texts=[expanded_query],
            n_results=n_results
        )
        
        if not results["documents"] or not results["documents"][0]:
            return ""
            
        memory_str = "\n【与伙伴的记忆碎片】\n"
        for doc in results["documents"][0]:
            memory_str += f"{doc}\n---\n"
        return memory_str

    def search_lore(self, query, n_results=3):
        """去故事书架里翻找相关的设定"""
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


# 创建一个全局实例（使用 Streamlit 缓存，防止重复加载）
@st.cache_resource(show_spinner=False)
def get_rag():
    return MemoryRAG()

rag = get_rag()