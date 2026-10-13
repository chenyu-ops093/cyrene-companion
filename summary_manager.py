import os
import json
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()
client = OpenAI(
    api_key=os.getenv("OPENAI_API_KEY") or os.getenv("MINIMAX_API_KEY"),
    base_url=os.getenv("OPENAI_BASE_URL", "https://api.minimaxi.com/v1")
)

SUMMARY_FILE = "summaries.json"

def load_summaries():
    if os.path.exists(SUMMARY_FILE):
        with open(SUMMARY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def save_summaries(summaries):
    with open(SUMMARY_FILE, "w", encoding="utf-8") as f:
        json.dump(summaries, f, ensure_ascii=False, indent=2)

def generate_summary(recent_messages):
    """让模型总结最近几轮对话"""
    # 把最近的消息拼成文本
    history_text = ""
    for msg in recent_messages:
        role = "用户" if msg["role"] == "user" else "昔涟"
        history_text += f"{role}: {msg['content']}\n"

    prompt = f"""请阅读以下对话记录，用一段简短的话总结：
1. 这次聊了什么核心内容？
2. 用户想要什么？
3. 下一步是什么？
格式要求：直接输出一段连贯的总结，不要列清单，不要有多余的解释。

对话记录：
{history_text}"""

    try:
        resp = client.chat.completions.create(
            model=os.getenv("MODEL", "MiniMax-M3"),
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            timeout=15
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        print(f"❌ 生成总结失败: {e}")
        return None

def get_recent_summaries(n=3):
    """获取最近 n 条总结，用于注入到 system prompt 中"""
    summaries = load_summaries()
    if not summaries:
        return ""
    recent = summaries[-n:]
    summary_str = "\n【最近的对话总结】\n"
    for i, s in enumerate(recent):
        summary_str += f"第{i+1}条: {s}\n"
    return summary_str