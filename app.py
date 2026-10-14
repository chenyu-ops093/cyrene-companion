"""与昔涟的频道 —— Streamlit 入口。

本轮重构要点
1. set_page_config 提到最前面（旧版排在登录分支的 st 调用之后，顺序很脆）。
2. 启动时切到项目根目录，所有相对资源路径（图片/头像/贴纸）永远能找到。
3. 每轮对话：一个 turn_id + 一份完整 trace（写进 trace.jsonl，并在页面可见）。
4. 记忆三条线都在工作：短期 chat_history.json / 中期 summaries_v2.json / 长期 chroma_db。
5. 任何异常都只影响当前这一轮：页面不会崩，trace 里能看到原因。
6. 不改动 .env 等隐私文件；贴纸与头像文件也保持原样（[surprise] 用别名映射到已有图片）。
"""

from __future__ import annotations

import hashlib
import os

import requests
import streamlit as st

import config
import trace_log
from memory_rag import rag
from simple_agent.agent import MODEL, react
from st_compat import wide
from summary_manager import maybe_summarize, summaries_count
from text_utils import available_sticker_codes, replace_stickers, strip_markdown_for_tts
from ui_styles import build_css

# ================= 页面配置（必须是第一个 Streamlit 调用） =================
st.set_page_config(page_title="与昔涟的频道", page_icon="logo.png")

# 切到项目根目录：即使从别的工作目录启动，图片/贴纸也能找到
try:
    os.chdir(config.BASE_DIR)
except OSError:
    pass

# ================= 简单密码锁（只在云端启用） =================
SECRET_PASSWORD = os.getenv("APP_PASSWORD") or "xilian1112"

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if config.IS_CLOUD and not st.session_state.authenticated:
    st.markdown("<h2 style='text-align:center; color:#ff6b81;'>🌸 昔涟</h2>", unsafe_allow_html=True)
    password = st.text_input("请输入访问密码（非请勿入）：", type="password")
    if st.button("进入", **wide()):
        if password == SECRET_PASSWORD:
            st.session_state.authenticated = True
            st.rerun()
        else:
            st.error("密码不对哦，人家不给你进♪")
    st.stop()
# =============================================

# ================= 资源文件 =================
def _asset(name: str) -> str | None:
    """存在才返回路径，避免图片缺失时把页面搞崩。"""
    try:
        return name if (config.BASE_DIR / name).is_file() else None
    except Exception:
        return None


LOGO = _asset("logo.png")
USER_AVATAR = _asset("user.png") or "🧑"
AI_AVATAR = _asset("xilian.png") or "🌸"

if LOGO:
    st.image(LOGO, width=120)
st.title("昔涟的专属频道")

# ================= 界面美化 CSS =================
try:
    st.markdown(f"<style>{build_css()}</style>", unsafe_allow_html=True)
except Exception as exc:  # 样式出问题也绝不能影响聊天
    config.get_logger().warning("注入样式失败：%s", exc)

st.markdown("当前使用的模型：`" + MODEL + "` —— *“你答应过会等待着我们的重逢♪”*")


# ================= 记忆读写 =================
def load_memory() -> list[dict]:
    """从本地读取短期记忆（云端不读共享文件）。"""
    if config.IS_CLOUD:
        return []
    data = config.load_json(config.CHAT_HISTORY_FILE, [])
    if not isinstance(data, list):
        return []
    messages: list[dict] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        role, content = item.get("role"), item.get("content")
        if role in ("user", "assistant") and isinstance(content, str):
            messages.append({"role": role, "content": content})
    return messages


def save_memory(messages) -> bool:
    """保存短期记忆（原子写入；剔除音频数据，格式与旧版一致）。"""
    if config.IS_CLOUD:
        return False
    safe_messages = [
        {"role": msg.get("role"), "content": msg.get("content", "")}
        for msg in messages
        if isinstance(msg, dict) and msg.get("role") in ("user", "assistant")
    ]
    return config.save_json(config.CHAT_HISTORY_FILE, safe_messages)


def play_voice(text: str, message_index: int = 0):
    """调用 MiniMax TTS 生成语音，返回音频字节；失败返回 None（不影响聊天）。"""
    if not config.TTS_ENABLED:
        return None

    clean = strip_markdown_for_tts(text)  # 链接/暗号/markdown 都不念
    if not clean:
        return None

    cache = st.session_state.setdefault("tts_cache", {})
    cache_key = hashlib.sha1(clean.encode("utf-8")).hexdigest()
    if cache_key in cache:
        return cache[cache_key]

    api_key = os.getenv("MINIMAX_API_KEY")
    if not api_key:
        st.warning("没有配置 MINIMAX_API_KEY，暂时没办法让小涟说话呢~")
        return None
    voice_id = os.getenv("MINIMAX_VOICE_ID", "XilianVoice01")

    url = "https://api.minimaxi.com/v1/t2a_v2"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": "speech-2.8-hd",
        "text": clean,
        "voice_setting": {
            "voice_id": voice_id,
            "speed": 0.97,
            "vol": 1.0,
            "pitch": -1,
            "emotion": "happy",
        },
        "audio_setting": {"sample_rate": 32000, "bitrate": 128000, "format": "mp3"},
    }

    try:
        response = requests.post(url, json=payload, headers=headers, timeout=60)
        response.raise_for_status()
        data = response.json()
        audio_hex = (data.get("data") or {}).get("audio")
        if not audio_hex:
            st.error("云端 TTS 没有返回音频呢，请稍后再试~")
            return None
        audio = bytes.fromhex(audio_hex)
        cache[cache_key] = audio
        return audio
    except Exception as exc:
        config.get_logger().warning("MiniMax TTS 语音生成失败：%s", exc)
        st.error(f"云端TTS报错: {exc}")
        return None


# ================= 侧边栏 =================
with st.sidebar:
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        if LOGO:
            st.image(LOGO, **wide())

    st.markdown(
        """
    <div style="text-align: center; margin-top: -10px; margin-bottom: 25px;">
        <h2 translate="no" class="notranslate" style="color: #ff6b81; font-family: 'Georgia', serif; font-style: italic; font-weight: 600; letter-spacing: 1.5px; margin-bottom: 0;">Flawless EGO</h2>
        <p translate="no" class="notranslate" style="color: #999; font-size: 12px; letter-spacing: 5px; margin-top: 5px; text-transform: uppercase;">C Y R E N E</p>
        <hr style="border: 0; height: 1px; background: linear-gradient(to right, transparent, #ffb6c1, transparent); margin: 15px 0;">
    </div>
    """,
        unsafe_allow_html=True,
    )

    with st.expander("⚙️ 系统设置"):
        st.write("在这里管理当前页面的聊天记录~")
        if st.button("🧹 清空当前页面聊天记录", **wide()):
            # 只清空当前的屏幕和短期记忆（chat_history.json），绝对不碰长期记忆！
            st.session_state.messages = []
            try:
                if config.CHAT_HISTORY_FILE.is_file():
                    config.CHAT_HISTORY_FILE.unlink()
            except Exception as exc:
                st.warning(f"删除记录文件失败：{exc}")
            st.success("页面记录已清空~ 人家的记忆还在哦♪")
            st.rerun()

    with st.expander("🧠 记忆状态"):
        counts = rag.counts()
        if counts.get("ready"):
            st.write(
                f"长期对话记忆：**{counts.get('memory', 0)}** 条\n\n"
                f"故事设定：**{counts.get('lore', 0)}** 段\n\n"
                f"中期总结：**{summaries_count()}** 条\n\n"
                f"当前会话消息：**{len(st.session_state.get('messages', []))}** 条"
            )
            st.caption(f"可用表情暗号 {len(available_sticker_codes())} 个")
            query = st.text_input("试试检索长期记忆：", key="memory_probe")
            if st.button("🔎 检索一下", **wide()) and query.strip():
                with st.spinner("翻找记忆碎片..."):
                    hit = rag.recall(query.strip(), n_memory=3, n_lore=2)
                st.caption(f"命中：对话 {hit['memory_hits']} 条 / 设定 {hit['lore_hits']} 段")
                text = (hit.get("memory") or "") + (hit.get("lore") or "")
                st.text(text.strip() or "没有找到相关记忆呢……")
        else:
            st.warning("向量库暂时不可用，长期记忆这轮没生效。")
            st.caption(str(counts.get("error") or ""))

    with st.expander("🔍 最近一次执行轨迹 (Trace)"):
        last_trace = st.session_state.get("last_trace")
        if last_trace:
            st.caption(
                f"turn_id: {st.session_state.get('last_turn_id', '?')} · 轨迹文件：trace.jsonl"
            )
            st.json(last_trace)
        else:
            st.write("还没有执行记录哦~ 说一句话就会有啦♪")

    st.markdown(
        "<br><p style='text-align:center; color:#ff9cac; font-size:12px; font-style:italic;'>“曾许下心愿，等待你的出现 ♪”</p>",
        unsafe_allow_html=True,
    )


# ================= 渲染历史聊天记录 =================
if "messages" not in st.session_state:
    st.session_state.messages = load_memory()

for idx, message in enumerate(st.session_state.messages):
    try:
        avatar = USER_AVATAR if message.get("role") == "user" else AI_AVATAR
        with st.chat_message(message.get("role", "assistant"), avatar=avatar):
            st.markdown(replace_stickers(message.get("content", "")), unsafe_allow_html=True)

            # 只有昔涟的回复才显示音频或按钮
            if message.get("role") == "assistant":
                if message.get("audio") and message["audio"] != "cached":
                    st.audio(message["audio"], format="audio/mp3")
                elif st.button("🎵", key=f"tts_btn_{idx}", help="让小涟念给你听吧~"):
                    with st.spinner("生成声音..."):
                        audio_bytes = play_voice(message.get("content", ""), idx)
                    if audio_bytes:
                        message["audio"] = audio_bytes
                        save_memory(st.session_state.messages)
                        st.rerun()
                    else:
                        st.error("小涟暂时不想说话呢，请稍后再试~")
    except Exception as exc:
        config.get_logger().warning("渲染第 %s 条历史消息失败：%s", idx, exc)


# ================= 接收用户输入 =================
if prompt := st.chat_input("cyrene期待着与你聊天"):
    turn_id = trace_log.new_turn_id()
    st.session_state.messages.append({"role": "user", "content": prompt})
    save_memory(st.session_state.messages)

    with st.chat_message("user", avatar=USER_AVATAR):
        st.markdown(replace_stickers(prompt), unsafe_allow_html=True)

    full_text = ""
    display_trace: list[dict] = []

    with st.chat_message("assistant", avatar=AI_AVATAR):
        try:
            with st.spinner("昔涟正在思考..."):
                history = st.session_state.messages[slice(*config.PROMPT_HISTORY_SLICE)]
                result = react(prompt, history=history, turn_id=turn_id)
                display_trace = list(result.get("trace") or [])
                for chunk in result.get("answer_stream") or []:
                    full_text += chunk
        except Exception as exc:
            # react 理论上不会抛异常；万一真的抛了，这一轮也不能把页面带走
            config.get_logger().warning("本轮对话异常：%s", exc)
            record = trace_log.log_event(
                {"event": "ui_turn_exception", "error": str(exc)[:500]}, turn_id=turn_id
            )
            display_trace.append(record)
            st.error(f"这一轮出了点小意外：{exc}")

        # 1. 渲染回复（表情暗号 -> 图片）；顺手去掉头尾空白，避免气泡里多出空行
        full_text = full_text.strip()
        if not full_text:
            full_text = "（人家这一轮没说出话来……伙伴再试一次好不好？）"
        try:
            st.markdown(replace_stickers(full_text), unsafe_allow_html=True)
        except Exception:
            st.write(full_text)

        # 2. 落短期记忆
        st.session_state.messages.append(
            {"role": "assistant", "content": full_text, "audio": None}
        )
        save_memory(st.session_state.messages)

        # 3. 落长期记忆（RAG）
        if len(prompt.strip()) > 5 and len(full_text.strip()) > 10:
            saved = False
            try:
                saved = rag.add_memory(prompt, full_text)
            except Exception as exc:
                config.get_logger().warning("写入长期记忆失败：%s", exc)
            record = trace_log.log_event(
                {"event": "memory_write", "saved": bool(saved)}, turn_id=turn_id
            )
            display_trace.append(record)

        # 4. 中期记忆：每积累若干轮自动总结一次
        try:
            summary = maybe_summarize(st.session_state.messages, turn_id=turn_id)
            if summary:
                record = trace_log.log_event(
                    {"event": "summary_written", "chars": len(summary.get("text") or "")},
                    turn_id=turn_id,
                )
                display_trace.append(record)
        except Exception as exc:
            config.get_logger().warning("生成中期记忆失败：%s", exc)

        # 5. 本轮 trace（页面内 + 侧边栏都可见）
        with st.expander("🔍 查看本次执行轨迹 (Trace)", expanded=False):
            st.caption(f"turn_id: {turn_id} · 已写入 trace.jsonl")
            st.json(display_trace)

    st.session_state["last_trace"] = display_trace
    st.session_state["last_turn_id"] = turn_id
    st.rerun()
