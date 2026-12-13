"""与昔涟的频道 —— Streamlit 入口（多会话版）。

存储
- 会话 / 消息 / 阶段性总结都在 SQLite（sessions.db）里，按 session_id 隔离；
  旧的 chat_history.json 只在首次启动时导入一次，原文件保持不动。
- 多窗口：消息不再缓存在 st.session_state 里，每次交互都从数据库读，
  所以另一个窗口发的新消息，在你下次交互（或刷新）时就能看到。
- 长期记忆（向量库）默认跨会话共享——换会话她依然记得你；也可以切成「只在本会话」。

其余保持原样：6 个工具与人设文案未改；每轮都有带 turn_id 的 trace；
异常只影响当前这一轮，页面不会崩。
"""

from __future__ import annotations

import hashlib
import os
import sys
import threading
import time
import types
from pathlib import Path

import requests
import streamlit as st

# ================= 页面配置（必须是第一个 Streamlit 调用） =================
def _page_icon():
    """页面/任务栏图标。

    注意：新版 Streamlit 的 page_icon 只认 emoji 或图片对象，
    直接传文件名（"logo.png"）会让 /favicon.png 变成空文件 → 任务栏图标糊成一团。
    这里显式读成 PIL 图片再传进去。
    """
    try:
        from PIL import Image

        for name in ("favicon.png", "logo.png"):
            path = Path(__file__).resolve().parent / name
            if path.is_file():
                with Image.open(path) as img:
                    return img.convert("RGBA").copy()
    except Exception:
        pass
    return "🌸"


# WAL 定期收敛（>8MB 才动手；正常退出也收一下）
try:
    import atexit

    import session_store as _ss

    _ss.checkpoint_wal()
    atexit.register(lambda: _ss.checkpoint_wal(force=True))
except Exception:
    pass

st.set_page_config(page_title="与昔涟的频道", page_icon=_page_icon())

BASE_DIR = Path(__file__).resolve().parent
try:
    os.chdir(BASE_DIR)  # 切到项目根目录：图片/贴纸/数据库路径从此不再依赖启动目录
except OSError:
    pass


# ==========================================================================
# 启动自检（在任何项目模块导入之前执行）
#
# 背景：Streamlit 的「自动重跑」只会重新执行 app.py，不会重新 import 已经加载过的模块。
# 于是会出现「app.py 是新的、config 是旧的」这种混合状态，报出很难懂的 AttributeError。
# 这里用三层防护把它变成一句「请重启」。
# ==========================================================================
def _stamp_start() -> float:
    """进程启动时刻的兜底来源。

    往 sys.modules 里塞一个「没有文件的后备模块」来记忆：Streamlit 每次交互都会重新
    执行 app.py，但 sys.modules 不会清空，所以同一个进程里这个值是稳定的，
    而且它不依赖任何项目模块（避免「用旧 config 检查旧 config」）。
    """
    stamp = sys.modules.get("_xilian_process_stamp")
    if stamp is None:
        stamp = types.ModuleType("_xilian_process_stamp")
        stamp.started_at = time.time()  # type: ignore[attr-defined]
        sys.modules["_xilian_process_stamp"] = stamp
    return float(getattr(stamp, "started_at", time.time()))


# 优先用 config 里记录的值（若它已经是新版）；旧版 config 没有这个属性时用后备戳
try:
    import config as _config_probe

    PROCESS_START = float(getattr(_config_probe, "PROCESS_START", 0) or 0) or _stamp_start()
except Exception:
    PROCESS_START = _stamp_start()


def _stale_source_files() -> list[str]:
    """第一层：找出「比本进程更新」的项目源码 —— 说明进程里缓存的是改动前的旧模块。"""
    stale: list[str] = []
    try:
        candidates = list(BASE_DIR.glob("*.py")) + list(BASE_DIR.glob("simple_agent/*.py"))
    except Exception:
        return stale
    for path in candidates:
        try:
            if path.stat().st_mtime > PROCESS_START + 1:  # 1 秒容差
                stale.append(path.name)
        except OSError:
            continue
    return sorted(set(stale))


_RESTART_HINT = (
    "点下面的「立即重启」就好，不用开终端、不用手动敲命令。"
    "（重启期间她会离开十几秒，回来看这条消息就说明又连上了）"
)

_STALE = _stale_source_files()
# 只有页面本身（app.py）变了才必须拦住；其它模块变了只提示，不挡聊天
_STALE_BLOCKS = [n for n in _STALE if n == "app.py"]

if _STALE:
    with st.container():
        _lead = (
            "检测到程序代码刚更新过，需要重启一次才能生效。\n\n"
            if _STALE_BLOCKS
            else "有些模块刚更新过（不影响聊天，重启后会全生效）。\n\n"
        )
        st.warning(_lead + _RESTART_HINT + f"\n\n更新过的文件：{'、'.join(_STALE[:6])}")
        col_a, col_b = st.columns([1, 3])
        if col_a.button("立即重启", type="primary", use_container_width=True):
            import subprocess
            import sys

            try:
                pythonw = Path(sys.executable).with_name("pythonw.exe")
                exe = str(pythonw if pythonw.is_file() else sys.executable)
                subprocess.Popen(
                    [exe, str(BASE_DIR / "launcher" / "restart_xilian.pyw")],
                    cwd=str(BASE_DIR),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                    close_fds=True,
                )
                col_b.success("正在重启…这个页面会自动刷新，稍等一下下 ♪")
            except Exception as exc:
                col_b.error(f"重启失败：{exc}")
    if _STALE_BLOCKS:
        st.stop()


# ---------- 首次运行：在页面上填 API Key（不用碰命令行） ----------
# ================= 界面小组件（已拆到 ui/）=================
from ui.key_setup import _key_setup_panel  # noqa: E402  —— 门面，老代码照旧用这些名字
from ui.sessions import _session_label, _switch_session, _resolve_session_id  # noqa: E402  —— 门面，老代码照旧用这些名字
from ui.assets import _asset, LOGO, USER_AVATAR, AI_AVATAR, avatar_for, topbar_avatar  # noqa: E402  —— 门面，老代码照旧用这些名字
from ui import settings as ui_settings  # noqa: E402  —— 外观设置（主题/头像/背景）
from ui import service_panel  # noqa: E402  —— 服务与 Key（模型/搜索/天气/语音）
import user_profile  # noqa: E402  —— 用户资料（称呼/生日/城市/时区/自我介绍）
from ui.pages import _goto, _render_diary_page, _render_timeline_page  # noqa: E402  —— 门面，老代码照旧用这些名字
from ui.rerun_cache import cached as _cached, drop as _cache_drop  # noqa: E402  —— 贵的东西别每次重跑都算
from ui.voice import _audio_mime, _play_voice_minimax, play_voice  # noqa: E402  —— 门面，老代码照旧用这些名字




if _key_setup_panel():
    st.stop()


# ---------- 第二 / 三层：导入项目模块并核对关键接口 ----------
_IMPORT_ERROR: Exception | None = None
_MISSING: list[str] = []
try:
    import config
    import summary_manager
    import trace_log
    from memory_rag import rag
    from session_store import store
    from simple_agent.agent import MODEL, react, run_tool
    from st_compat import wide
    from text_utils import available_sticker_codes, replace_stickers, strip_markdown_for_tts
    from ui_styles import build_css

    # 第二层：即使 mtime 判不出来，也能发现「旧版模块缺少新版接口」
    for name in ("SESSION_DB", "CHAT_HISTORY_FILE", "PROCESS_START", "MEMORY_SCOPE_SHARED"):
        if not hasattr(config, name):
            _MISSING.append(f"config.{name}")
    for name in ("maybe_summarize", "summaries_count"):
        if not hasattr(summary_manager, name):
            _MISSING.append(f"summary_manager.{name}")
except Exception as exc:  # 第三层：导入失败也不显示裸 traceback
    _IMPORT_ERROR = exc

if _IMPORT_ERROR is not None:
    st.error(
        "启动时导入项目模块失败（多半是同一个原因：进程里还是旧模块）。\n\n"
        f"`{type(_IMPORT_ERROR).__name__}: {_IMPORT_ERROR}`\n\n" + _RESTART_HINT
    )
    st.stop()

if _MISSING:
    st.error(
        "检测到进程里的模块缺少新版接口，说明它们是改动前加载的旧版本：\n\n"
        f"缺少：{'、'.join(_MISSING)}\n\n" + _RESTART_HINT
    )
    st.stop()
# ==========================================================================


# ---------- 轨迹里的人话版：出口 8 道改写 ----------
def render_pipeline(events, key: str = "") -> None:
    """如果这一轮走了出口改写，先给一张人能读的表，再给原始 JSON。

    为什么要有：原始 trace 里 `stages` 是一串 JSON，扫一眼看不出"哪道动了手"。
    这里只读不写；没有 output_pipeline 事件就什么都不显示。
    """
    try:
        pipe = None
        for e in events or []:
            if e.get("event") == "output_pipeline":
                pipe = e
                break
        if not pipe:
            return
        hits = pipe.get("hits") or []
        st.markdown(
            f"**出口改写**：原话 {pipe.get('original_chars')} 字 → 终稿 {pipe.get('final_chars')} 字　"
            + (f"动过手的：`{'` `'.join(hits)}`" if hits else "这一轮一句都没改")
        )
        rows = []
        for s in pipe.get("stages") or []:
            if s.get("skip"):
                mark, extra = "·", "跳过"
            elif s.get("hit"):
                mark, extra = "✅", f"{s.get('before')} → {s.get('after')} 字"
            else:
                mark, extra = "·", "无变化"
            rows.append(
                f"| {mark} | `{s.get('s', '?')}` | {extra} | {s.get('why') or ''} |"
            )
        if rows:
            st.markdown("| | 哪一道 | 字数 | 为什么 |\n|---|---|---|---|\n" + "\n".join(rows))
            st.caption("要连原话全文一起看：`python tools\\why.py --last --full`")
    except Exception:
        pass

# 自检通过（进程里都是最新的模块），这时才绑定具体函数名
maybe_summarize = summary_manager.maybe_summarize
summaries_count = summary_manager.summaries_count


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

# ================= 会话解算 =================






migration = store.migrate_legacy()
if migration.get("migrated") and not st.session_state.get("migration_notice_shown"):
    st.session_state["migration_notice_shown"] = True
    st.info(
        f"🌸 已把旧的 chat_history.json 导入成一个会话（{migration.get('messages', 0)} 条消息"
        f"{'，' + str(migration.get('summaries', 0)) + ' 条阶段性总结' if migration.get('summaries') else ''}）。"
        "原文件保持原样，之后的新消息都存进 sessions.db。"
    )

session_id = _resolve_session_id()

# ================= 资源文件 =================


# 昔涟的头像：优先用新画的这幅（xilian_avatar.png），找不到就退回旧图，再找不到用 emoji

# ================= 顶部品牌栏（应用化） =================
# 用自绘的一条栏代替 Streamlit 的大标题：更像"桌面应用"，而不是"网页文档"
# 注意：侧边栏已经有她的大 logo（见上面 col2 那段），这里只放一个 40px 的小头像，不要重复加大图。
try:
    # 外观设置里换过头像就用新的；没换就还是默认立绘（带版本戳，换图不会吃旧缓存）
    _avatar_url = topbar_avatar()
    if not _avatar_url:
        _avatar_url = "/app/static/avatar_inapp.png"
    st.markdown(
        f"""
        <div class="app-topbar">
            <img class="app-avatar" src="{_avatar_url}" alt="昔涟" />
            <div class="app-titles">
                <div class="app-name">昔涟</div>
                <div class="app-sub">C Y R E N E</div>
            </div>
            <div class="app-status"><span class="app-dot"></span>{MODEL.split('/')[-1]}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
except Exception as exc:
    config.get_logger().warning("渲染顶部栏失败：%s", exc)
    st.title("昔涟的专属频道")

# ================= 界面美化 CSS =================
try:
    st.markdown(f"<style>{build_css()}</style>", unsafe_allow_html=True)
except Exception as exc:  # 样式出问题也绝不能影响聊天
    config.get_logger().warning("注入样式失败：%s", exc)

# 任务栏/窗口图标：Streamlit 自带的 favicon 只有 32×32，在缩放屏上会糊。
# 这里显式指向 ./static 里的 256 尺寸图标（需要启动参数 --server.enableStaticServing true）。
try:
    st.markdown(
        "<link rel='icon' type='image/png' sizes='256x256' href='/app/static/favicon.png'>"
        "<link rel='shortcut icon' href='/app/static/favicon.ico'>",
        unsafe_allow_html=True,
    )
except Exception:
    pass

# ================= 页面切换：聊天 / 她的日记 =================
# 注意：Streamlit 禁止在控件实例化之后再改它的 session_state 值（会抛异常）。
# 所以按钮里只"排队"一个意图，等下一轮开头（控件创建之前）再真正应用。
_pending_goto = st.session_state.pop("_goto", None)
if _pending_goto:
    st.session_state["view"] = _pending_goto
    st.session_state["view_switch"] = _pending_goto     # 必须在控件创建之前设置

_current_view = st.session_state.get("view") or "聊天"
# 用 setdefault 预置控件值，就不要再传 default（否则 Streamlit 会警告"既给默认值又设 session_state"）
st.session_state.setdefault("view_switch", _current_view)
_picked = st.segmented_control(
    "页面",
    ["聊天", "她的日记", "年表"],
    key="view_switch",
    label_visibility="collapsed",
)
_view = _picked or _current_view
st.session_state["view"] = _view






if _view == "她的日记":
    _render_diary_page()
    # 常驻悬浮按钮：回到聊天（不用划回页面顶部）
    try:
        with st.container(key="fab_back"):
            if st.button("💬", help="回到聊天", key="fab_back_btn"):
                _goto("聊天")
    except Exception:
        pass
    st.stop()




if _view == "年表":
    _render_timeline_page()
    try:
        with st.container(key="fab_back"):
            if st.button("💬", help="回到聊天", key="fab_back_btn_timeline"):
                _goto("聊天")
    except Exception:
        pass
    st.stop()

# 后台预热：把本地嵌入模型先加载好（否则第一句话要多等 2~5 秒）
if not st.session_state.get("memory_warmed"):
    st.session_state["memory_warmed"] = True

    def _warm_memory() -> None:
        try:
            from memory_rag import rag as _rag

            _rag.warm_up()
        except Exception as exc:
            config.get_logger().debug("预热跳过：%s", exc)

    threading.Thread(target=_warm_memory, daemon=True).start()

# 打开应用时，若"该写日记了"就顺手写一篇（每个会话最多检查一次，背后 1 次模型调用）
if (
    getattr(config, "AUTO_DIARY", True)
    and not st.session_state.get("diary_checked")
):
    st.session_state["diary_checked"] = True
    try:
        import diary as _diary_boot

        _pending = _diary_boot.should_write("local")
        if _pending:
            with st.spinner("她正在写今天的日记…"):
                _written = _diary_boot.write_due("local")
            if _written:
                st.toast(f"她写了一篇日记：{_written[0].get('title')}", icon="📔")
    except Exception as exc:
        config.get_logger().warning("自动写日记失败（忽略）：%s", exc)

# 常驻悬浮按钮：进入「她的日记」（不用划回页面顶部）
try:
    with st.container(key="fab_diary"):
        if st.button("📔", help="看她的日记", key="fab_diary_btn"):
            _goto("她的日记")
except Exception:
    pass

# 语音预热：页面加载后后台拉起本地声音服务（否则第一次点 🎵 要等 30~105 秒）
if getattr(config, "TTS_PROVIDER", "") in ("local", "auto") and not st.session_state.get("tts_prewarmed"):
    st.session_state["tts_prewarmed"] = True

    def _prewarm_tts() -> None:
        try:
            import tts_local as _tl

            if not _tl.is_up():
                _tl.ensure_started()
        except Exception as exc:
            config.get_logger().debug("语音预热跳过：%s", exc)

    threading.Thread(target=_prewarm_tts, daemon=True).start()

st.markdown("当前使用的模型：`" + MODEL + "` —— *“你答应过会等待着我们的重逢♪”*")


# ================= 音频格式识别 =================


# ================= TTS =================


# ================= 侧边栏要用的只读数据源 =================
# 注意：侧边栏里的 expander 默认是收起的，但 Streamlit **照样会执行里面的代码**，
# 所以这些读取每一轮交互都会跑一遍。集合/统计都缓存几十秒：
# 347 篇文章整读一次约 110ms，统计约 76ms——不缓存的话，点任何一个控件都要多付这些时间。
def _reading_collection():
    """她读过的文章（独立的 chroma 集合，和长期记忆分开）。"""
    import chromadb as _chroma

    _client = _chroma.PersistentClient(path=str(config.CHROMA_DIR))
    return _client.get_or_create_collection("xilian_reading")


def _reading_notes_snapshot() -> dict:
    return _reading_collection().get(include=["documents", "metadatas"])


# ================= 侧边栏 =================
memory_scope = config.MEMORY_SCOPE_SHARED

# 清空资料：在控件创建前清掉它们的 session_state（控件建好之后不能再改）
if st.session_state.pop("_profile_reset_pending", False):
    for _k in (
        "profile_nickname",
        "profile_gender",
        "profile_address",
        "profile_birthday",
        "profile_city",
        "profile_timezone",
        "profile_intro",
    ):
        st.session_state.pop(_k, None)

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

    # ---------------- 会话管理 ----------------
    # SIDEBAR_GROUPED: 由 patch_sidebar_groups.py 生成
    st.markdown(
        '''<div style="display:flex;align-items:center;gap:8px;margin:10px 0 2px 2px;"><img src="/app/static/icons/happy.png" style="width:26px;height:26px;border-radius:8px;object-fit:cover;box-shadow:0 1px 4px rgba(255,140,170,.35);"></div>''',
        unsafe_allow_html=True,
    )
    with st.expander("会话", expanded=False):
        with st.expander("会话", expanded=True):
            sessions = store.list_sessions()
            if not sessions:
                store.ensure_default_session()
                sessions = store.list_sessions()
            by_id = {s["id"]: s for s in sessions}
            ids = [s["id"] for s in sessions]
            if session_id not in by_id:
                session_id = ids[0]
                st.session_state["session_id"] = session_id

            gen = st.session_state.get("session_gen", 0)
            picked = st.selectbox(
                "切换会话",
                ids,
                index=ids.index(session_id),
                format_func=lambda sid: _session_label(by_id.get(sid, {})),
                key=f"session_select_{gen}",
            )
            if picked != session_id:
                _switch_session(picked)
                st.rerun()

            c1, c2 = st.columns(2)
            with c1:
                if st.button("➕ 新会话", key="btn_new_session", **wide()):
                    _switch_session(store.create_session())
                    st.rerun()
            with c2:
                if st.button("✏️ 改标题", key="btn_rename_toggle", **wide()):
                    st.session_state["renaming"] = not st.session_state.get("renaming", False)

            if st.session_state.get("renaming"):
                current_title = (store.get_session(session_id) or {}).get("title", "")
                new_title = st.text_input("新的会话名", value=current_title, key=f"rename_input_{session_id}")
                if st.button("保存标题", key="btn_rename_save", **wide()):
                    if store.rename_session(session_id, new_title):
                        st.session_state["renaming"] = False
                        st.rerun()
                    else:
                        st.warning("标题不能为空哦~")

            with st.expander("删除这个会话"):
                st.caption("会删掉本会话的消息与阶段性总结；长期记忆（向量库）不受影响。")
                confirmed = st.checkbox("我确认删除", key=f"confirm_del_{session_id}")
                if st.button("删除会话", key="btn_delete_session", disabled=not confirmed, **wide()):
                    store.delete_session(session_id)
                    st.session_state.pop("session_id", None)
                    st.session_state["session_gen"] = st.session_state.get("session_gen", 0) + 1
                    try:
                        if not config.IS_CLOUD and "s" in st.query_params:
                            del st.query_params["s"]
                    except Exception:
                        pass
                    st.rerun()

    # ---------------- 服务与 Key（模型 / 联网 / 天气 / 语音） ----------------
    with st.expander("服务与 Key", expanded=False):
        service_panel.render()

        # ---------------- 心情花圃 ----------------
    st.markdown(
        '''<div style="display:flex;align-items:center;gap:8px;margin:10px 0 2px 2px;"><img src="/app/static/icons/curious.png" style="width:26px;height:26px;border-radius:8px;object-fit:cover;box-shadow:0 1px 4px rgba(255,140,170,.35);"></div>''',
        unsafe_allow_html=True,
    )
    with st.expander("她的读书角", expanded=False):
        with st.expander("让她读文件"):
            st.caption("txt / md / py / json / csv / pdf / docx / xlsx —— 文件只在你本地解析成文字，随这一问一起发给她。")
            uploaded = st.file_uploader(
                "选一个文件",
                type=["txt", "md", "py", "json", "jsonl", "csv", "epub", "log", "yml", "yaml", "toml", "ini",
                      "pdf", "docx", "xlsx", "xlsm"],
                key="file_uploader",
            )
            if uploaded is not None:
                try:
                    import file_reader

                    cache_key = f"{uploaded.name}|{uploaded.size}"
                    cache = st.session_state.get("file_cache") or {}
                    if cache.get("key") != cache_key:
                        cache = {"key": cache_key, "result": file_reader.extract(uploaded.name, uploaded.getvalue())}
                        st.session_state["file_cache"] = cache
                    result = cache.get("result") or {}
                    # 超过 2 万字 → 分块摘要，别硬截断
                    try:
                        if result.get("ok") and len(result.get("text") or "") > 20000:
                            import doc_digest as _ddg

                            _dg = _ddg.digest(result.get("text") or "")
                            result["text"] = _ddg.render(_dg)
                            result["note"] = (_dg.get("note") or "") + (                                "\\n" + str(result.get("note")) if result.get("note") else ""
                            )
                            result["digested"] = True
                            result["delivered"] = len(result["text"])
                            result["chunks"] = int(_dg.get("chunks") or 0)
                    except Exception:
                        pass

                    if not result.get("ok"):
                        st.warning(result.get("error") or "这个文件读不了")
                    else:
                        st.caption(
                            f"**{result['name']}** · {result['kind']} · 共 {result['chars']:,} 字"
                            + (f"（交给她 {result['delivered']:,} 字）" if result.get("truncated") else "")
                            + (f"\n\n{result['note']}" if result.get("note") else "")
                        )
                        with st.expander("先看看内容预览"):
                            st.code(result.get("preview") or "", language=None)

                        def _queue(action: str, question: str = "") -> None:
                            st.session_state["pending_turn"] = {
                                "prompt": file_reader.build_question(result, question, action=action),
                                "display": f"（我把「{result['name']}」交给人家了）"
                                + (f"{question.strip()}" if question.strip() else ""),
                            }
                            st.rerun()

                        row1 = st.columns(3)
                        if row1[0].button("📝 摘要", key="file_summary", **wide()):
                            _queue("summary")
                        if row1[1].button("✅ 要做什么", key="file_action", **wide()):
                            _queue("action")
                        if row1[2].button("🎓 讲给我听", key="file_explain", **wide()):
                            _queue("explain")

                        question = st.text_input(
                            "或者直接问她：",
                            placeholder="例如：这份合同有哪些对我不利的地方？",
                            key="file_question",
                        )
                        if st.button("问这个文件", key="file_ask", **wide()) and (question or "").strip():
                            _queue("", question.strip())
                except Exception as exc:
                    st.warning(f"处理文件时出错：{exc}")

        # ---------------- 她记得的事（关于伙伴的事实） ----------------
        with st.expander("她想给你看的"):
            try:
                import curiosity as _cur

                _enabled = bool(_cur.state().get("enabled", True))
                _new = st.toggle("让她自己去逛", value=_enabled, key="cur_enabled",
                                 help="她每天最多找 2 篇自己感兴趣的文章分享给你")
                if _new != _enabled:
                    _cur.set_enabled(_new)
                    st.rerun()

                _st = _cur.state()
                _item_list = _cur.items()
                _pend = [x for x in _item_list if not x.get("read")]
                st.caption(
                    f"今天读了 {_st.get('reads', 0)}/{_st.get('read_limit', 6)} 页 · "
                    f"分享了 {_st.get('shared', 0)}/{_st.get('share_limit', 3)} 篇 · "
                    f"你还没看 {len(_pend)} 篇"
                )

                _share_now = int(_st.get("share_limit", 3))
                _share_new = st.slider("每天最多分享几篇", 1, 6, _share_now, key="cur_share_limit",
                                       help="想让她多分享就调大；每多 1 篇约多花 4300 token（≈1 句聊天）")
                if _share_new != _share_now:
                    _st["share_limit"] = int(_share_new)
                    Path(config.BASE_DIR / "curiosity_state.json").write_text(
                        __import__("json").dumps(_st, ensure_ascii=False, indent=2), encoding="utf-8"
                    )
                    st.rerun()

                _items = _item_list
                if st.button("🔄 现在让她逛一次", key="btn_cur_run", **wide()):
                    with st.spinner("她去逛了…"):
                        _r = _cur.explore(force=True)
                    if _r.get("ok"):
                        st.success("她找到了一篇，下面是她的推荐")
                        st.rerun()
                    else:
                        st.info(f"这次没找到合适的（{_r.get('skipped')}）")

                for _it in reversed(_items[-12:]):
                    _c1, _c2 = st.columns([6, 1])
                    _mark = "" if _it.get("read") else "🆕 "
                    _c1.markdown(f"{_mark}**{_it.get('title','')[:50]}**")
                    _c1.caption(f"{_it.get('message','')[:100]}")
                    _c1.caption(f"[原文]({_it.get('url','')}) · {_it.get('host','')} · {_it.get('at','')}")
                    if _c2.button("✓", key=f"seen_{_it.get('id')}", help="标记已读"):
                        _cur.mark_seen(_it.get("id") or "")
                        st.rerun()
            except Exception as _exc:
                st.caption(f"读取失败：{_exc}")

        # ---------------- 她读过的 ----------------
        # ---------------- 她在读的书 ----------------
        with st.expander("📚 她在读的书"):
            try:
                import bookshelf as _bs

                with st.spinner("看看 books/ 里有没有新书…"):
                    _scan = _bs.scan_books()
                if _scan.get("ingested"):
                    _titles = "、".join(f"《{b.get('title')}》" for b in _scan["ingested"][:3])
                    st.success(f"从 books/ 自动收下 {len(_scan['ingested'])} 本：{_titles}")
                if _scan.get("errors"):
                    _errs = "；".join(
                        f"{e.get('file')}（{e.get('error')}）" for e in _scan["errors"][:2]
                    )
                    st.warning(f"有书没拆成：{_errs}")
                _books = _bs.list_books()
                st.caption("把书丢进 `books/` 目录，或在这里上传；打开这个面板会自动扫描并拆章。她一章一章读，边读边写笔记")
                _cfg = _bs.auto_settings()
                _auto = st.toggle(
                    "她每晚自动读一章",
                    value=bool(_cfg.get("enabled", True)),
                    key="book_auto_enabled",
                    help="到点自己读一章（默认 21:00），读完会通知你",
                )
                if _auto != bool(_cfg.get("enabled", True)):
                    _bs.set_auto(enabled=_auto)
                    st.rerun()

                _up = st.file_uploader(
                    "给她一本新书",
                    type=["txt", "md", "pdf", "docx", "epub"],
                    key="book_uploader",
                )
                if _up is not None:
                    _key = f"{_up.name}|{_up.size}"
                    if st.session_state.get("_book_ingested") != _key:
                        with st.spinner("在拆章…"):
                            _tmp = Path(config.BASE_DIR) / "books" / _up.name
                            _tmp.parent.mkdir(parents=True, exist_ok=True)
                            _tmp.write_bytes(_up.getvalue())
                            _res = _bs.ingest(_tmp)
                        if _res.get("ok"):
                            st.session_state["_book_ingested"] = _key
                            st.success(f"收下了：《{_res['book']['title']}》（{len(_res['book']['chapters'])} 章）")
                            st.rerun()
                        else:
                            st.warning(_res.get("error") or "这本书解析不了")

                if not _books:
                    st.caption("还没有书呢。丢一本 txt/pdf 进来试试？")
                for _b in _books:
                    _c1, _c2 = st.columns([5, 2])
                    _c1.markdown(f"**{_b.get('title','')[:24]}**")
                    _c1.caption(
                        f"第 {_b.get('done')}/{_b.get('total')} 章 · 已读 {_b.get('percent')}%"
                        f" · 共 {_b.get('chars', 0):,} 字"
                    )
                    _c1.progress(min(1.0, (_b.get("percent") or 0) / 100))
                if _c2.button("我读完了", key=f"coread_{_b.get('id')}"):
                    with st.spinner("她在想问题…"):
                        _q = _bs.mark_user_read(str(_b.get("id")))
                    if _q.get("ok"):
                        st.session_state["_last_book_note"] = (
                            "【共读讨论 · " + (_q.get("chapter") or "") + "】\n"
                            + "\n".join("- " + x for x in (_q.get("questions") or []))
                        )
                        st.rerun()
                    else:
                        st.warning(_q.get("error") or "出不了题")

                    if _c2.button("读后感", key=f"reviewbook_{_b.get('id')}"):
                        with st.spinner("她在想整本书…"):
                            _rv = _bs.write_review(str(_b.get("id")))
                        if _rv.get("ok"):
                            st.session_state["_last_book_note"] = (
                                "【整本心得】" + (_rv.get("review") or "")
                                + ("\n" + "\n".join("- " + o for o in (_rv.get("opinions") or [])) if _rv.get("opinions") else "")
                            )
                            st.rerun()
                        else:
                            st.warning(_rv.get("error") or "写不出来")

                if _c2.button("读一章", key=f"readbook_{_b.get('id')}"):
                        with st.spinner("她在读…"):
                            _r = _bs.read_chapter(str(_b.get("id")))
                        if _r.get("ok"):
                            st.success(f"读完 {_r.get('chapter')}（{_r.get('progress')}）")
                            st.session_state["_last_book_note"] = _r.get("note")
                            st.rerun()
                        elif _r.get("skipped") == "finished":
                            st.info("这本已经读完啦")
                        else:
                            st.warning(_r.get("error") or "没读成")

                _last = st.session_state.get("_last_book_note")
                if _last:
                    st.markdown("**刚读完这一章的笔记**")
                    st.text(_last[:900])
            except Exception as _exc:
                st.caption(f"读书模块出错了：{_exc}")


        with st.expander("她读过的"):
            try:
                _got = _cached("reading_notes", 60.0, _reading_notes_snapshot)
                _docs = _got.get("documents") or []
                _ids = _got.get("ids") or []
                _metas = _got.get("metadatas") or []
            except Exception as _exc:
                _docs, _ids, _metas = [], [], []
                st.caption(f"读取失败：{_exc}")

            st.caption(f"共 {len(_docs)} 篇 · 她读完会用一句话写下来，**只当'看到过'，不当事实**")

            # 给她一篇看看：贴链接 → 直接读 → 她记一句
            _url = st.text_input("给她看这一篇（贴网址）", key="read_url", placeholder="https://…")
            if st.button("📖 让她读", key="btn_read", **wide()) and _url.strip():
                with st.spinner("她在读…"):
                    try:
                        _res = run_tool("read_page", {"url": _url.strip()})
                    except Exception as _e:
                        _res = {"ok": False, "error": f"{type(_e).__name__}: {_e}"}
                if _res.get("ok"):
                    st.session_state["read_preview"] = _res
                    st.success(f"读到了：{( _res.get('title') or '')[:40]}（{_res.get('chars')} 字）")
                else:
                    st.warning(_res.get("error") or "读不了这个地址")

            _preview = st.session_state.get("read_preview")
            if _preview:
                st.text_area("正文预览", (_preview.get("text") or "")[:1200], height=140, key="read_text")
                _gist = st.text_input("她记下的一句话（留空则由她自己写）", key="read_gist")
                if st.button("✅ 让她记下来", key="btn_read_save", **wide()):
                    if _gist.strip():
                        _saved = run_tool(
                            "save_reading_note",
                            {"gist": _gist.strip(), "source": _preview.get("url", ""), "title": _preview.get("title", "")},
                        )
                    else:
                        _msg = f"人家刚读了《{_preview.get('title','那篇')}》。正文大意是：{(_preview.get('text') or '')[:800]}\n请你用一句话写下你记住了什么。"
                        _r = react(_msg, history=[], session_id=session_id, owner="local")
                        _saved = {"ok": False}
                        st.caption("她说了：" + (_r.get("answer_stream") and "".join(_r["answer_stream"]).strip()[:200] or ""))
                    if _saved.get("ok"):
                        st.success("记下了")
                        st.session_state.pop("read_preview", None)
                        st.rerun()

            # 列表只画最近的一小段：每篇 = 两列 + 一条 markdown + 一个删除按钮。
            # 347 篇就是一千多个元素，浏览器每次重跑都要重排一遍 —— 这是侧边栏最"重"的地方。
            _reading_shown = int(st.session_state.get("_reading_shown") or 8)
            _total_reading = len(_docs)
            for _doc, _id, _meta in list(zip(_docs, _ids, _metas))[-_reading_shown:]:
                _c1, _c2 = st.columns([6, 1])
                _c1.markdown(f"**{(_doc or '')[:80]}**")
                if _meta and _meta.get("source"):
                    _c1.caption(str(_meta.get("source"))[:60])
                if _c2.button("✕", key=f"del_read_{_id}"):
                    try:
                        _reading_collection().delete(ids=[_id])
                        _cache_drop("reading_notes")   # 删完让下次重跑立刻重新读
                    except Exception:
                        pass
                    st.rerun()

            if _total_reading > _reading_shown:
                if st.button(
                    f"显示更多（还有 {_total_reading - _reading_shown} 篇）",
                    key="btn_reading_more",
                    **wide(),
                ):
                    st.session_state["_reading_shown"] = _reading_shown + 20
                    st.rerun()

        # ---------------- 她的收藏 ----------------
    st.markdown(
        '''<div style="display:flex;align-items:center;gap:8px;margin:10px 0 2px 2px;"><img src="/app/static/icons/love.png" style="width:26px;height:26px;border-radius:8px;object-fit:cover;box-shadow:0 1px 4px rgba(255,140,170,.35);"></div>''',
        unsafe_allow_html=True,
    )
    with st.expander("她的心事", expanded=False):
        with st.expander("今天她的日子"):
            try:
                import her_day as _hd

                st.caption("她自己的一天：读到哪里、心情、想说的话（每 6 小时更新）")
                if st.button("让她写今天的", key="btn_her_day", **wide()):
                    with st.spinner("她在想今天…"):
                        _hd.today_card(force=True)
                    st.rerun()
                for _card in _hd.recent(5):
                    st.markdown(f"**{_card.get('date')}**　`{_card.get('at','')}`")
                    st.write(_card.get("text", "")[:300])
                    if _card.get("reading"):
                        st.caption(_card["reading"])
                    st.divider()
            except Exception as _exc:
                st.caption(f"读取失败：{_exc}")

        with st.expander("心情花圃与纪念日"):
            try:
                import journal

                garden = journal.garden("local", days=14)
            except Exception as exc:
                garden = None
                st.caption(f"花圃暂时读不到：{exc}")

            if garden:
                today_row = garden.get("today")
                if today_row:
                    st.markdown(
                        f"<div style='font-size:34px;line-height:1.1'>{today_row['emoji']}</div>",
                        unsafe_allow_html=True,
                    )
                    st.write(f"**{today_row['name']}** · {today_row['meaning']}")
                    reply = journal.MOODS.get(today_row["mood"], {}).get("reply", "")
                    if reply:
                        st.caption(reply)
                    if today_row.get("note"):
                        st.caption(f"备注：{today_row['note']}")
                    if st.button("换一朵心情花", key="btn_mood_change", **wide()):
                        st.session_state["mood_picking"] = True
                else:
                    st.session_state["mood_picking"] = True

                if st.session_state.get("mood_picking"):
                    st.caption("今天的心情，是哪一朵？")
                    mood_cols = st.columns(3)
                    for index, key in enumerate(journal.MOOD_ORDER):
                        item = journal.MOODS[key]
                        if mood_cols[index % 3].button(
                            f"{item['emoji']} {item['name']}",
                            key=f"btn_mood_{key}",
                            help=item["meaning"],
                            **wide(),
                        ):
                            planted = journal.plant("local", key)
                            st.session_state["mood_picking"] = False
                            if planted.get("ok"):
                                st.toast(planted.get("reply", "种下啦~"))
                            st.rerun()

                week = garden.get("week") or {}
                if week:
                    names = [f"{journal.MOODS.get(k, {}).get('name', k)} {v} 天" for k, v in week.items()]
                    st.caption("本周：" + "、".join(names))

                days = garden.get("days") or []
                if days:
                    st.caption("最近 14 天")
                    st.markdown(
                        "<div style='font-size:22px;letter-spacing:6px;line-height:1.5'>"
                        + "".join(item["emoji"] for item in reversed(days))
                        + "</div>",
                        unsafe_allow_html=True,
                    )
                else:
                    st.caption("花圃还空着，种下第一朵吧~")

                st.markdown("---")
                milestones = journal.items("local")
                for item in milestones:
                    tag = "（自动）" if item.get("auto") else ""
                    st.caption(f"🎗 {item['title']}{tag} · {item['day']} · 已经 {item['days']} 天")

                with st.form("form_add_milestone", clear_on_submit=True):
                    title = st.text_input(
                        "记住今天…",
                        placeholder="例如：第一次跑通代码",
                        key="milestone_title",
                    )
                    repeat_label = st.selectbox(
                        "提醒方式", ["每年", "每月", "只在今天"], index=0, key="milestone_repeat"
                    )
                    if st.form_submit_button("记下来", **wide()) and (title or "").strip():
                        repeat = {"每年": "yearly", "每月": "monthly", "只在今天": "none"}[repeat_label]
                        result = journal.add("local", title.strip(), repeat=repeat)
                        if result.get("ok"):
                            st.toast("记住啦 ♪")
                            st.rerun()
                        else:
                            st.warning(result.get("error") or "没存下来")

        # ---------------- 让她读文件 ----------------
        with st.expander("她的收藏"):
            try:
                _favs = store.list_favorites("local", limit=30)
                _total = store.count_favorites("local")
            except Exception as _exc:
                _favs, _total = [], 0
                st.caption(f"读取失败：{_exc}")
            st.caption(f"共 {_total} 件 · 她说「记住了」的东西会收在这里，聊天时她会自然提起")
            if not _favs:
                st.caption("还没有收藏。试试跟她说「这句话我记住了」，或者送她一首歌~")
            for _fav in _favs:
                _c1, _c2 = st.columns([6, 1])
                _kind_name = {"line": "句子", "song": "歌", "quote": "话", "place": "地方"}.get(
                    _fav.get("kind") or "", "其它"
                )
                _c1.markdown(f"`{_kind_name}` **{(_fav.get('content') or '')[:60]}**")
                if (_fav.get("note") or "").strip():
                    _c1.caption(f"她的感想：{_fav.get('note')}")
                if _c2.button("✕", key=f"del_fav_{_fav.get('id')}", help="从收藏里删掉"):
                    store.delete_favorite(int(_fav.get("id") or 0), "local")
                    st.rerun()

        # ---------------- 系统设置 ----------------
        with st.expander("她记得的事"):
            try:
                known_facts = store.list_facts("local", limit=40)
            except Exception as exc:
                known_facts = []
                st.caption(f"读取失败：{exc}")
            if not known_facts:
                st.caption("还什么都没记呢 —— 跟她说「我最喜欢雾霾蓝」这种，她会自己记下来。")
            else:
                st.caption("这些是她自己记下来的、关于你的事实（每轮都会带上，不靠检索）。记错了就删掉：")
                for _i, item in enumerate(known_facts):
                    col_text, col_btn = st.columns([5, 1])
                    col_text.markdown(f"**{item['key']}**：{item['value']}")
                    # key 要唯一：历史上有两条同名事实（"喜欢的颜色" / "local::喜欢的颜色"），
                    # 只按 key 名字建 widget 会撞车 → StreamlitDuplicateElementKey
                    if col_btn.button("✕", key=f"del_fact_{_i}_{item['key']}", help="删掉这条"):
                        store.delete_fact("local", item["key"])
                        st.rerun()

        # ---------------- 记忆状态 ----------------
        with st.expander("记忆状态"):
            # 只做展示用的计数：缓存 60 秒，别每次重跑都去问一遍向量库（约 76ms）
            counts = _cached("rag_counts", 60.0, rag.counts)
            stats = store.stats()

            choice = st.radio(
                "长期记忆范围",
                ["跨会话共享", "只在本会话"],
                index=0,
                key=f"scope_radio_{gen}",
                help="跨会话共享：换会话她依然记得你；只在本会话：只回忆这个会话里记下的内容。",
            )
            memory_scope = config.MEMORY_SCOPE_SESSION if choice == "只在本会话" else config.MEMORY_SCOPE_SHARED
            if memory_scope == config.MEMORY_SCOPE_SESSION:
                st.caption("🚪 当前：只在本会话里回忆（从本会话开始记录的长期记忆）")
            else:
                st.caption("🌐 当前：跨会话共享（她会一直记得你）")

            if counts.get("ready"):
                st.write(
                    f"长期对话记忆：**{counts.get('memory', 0)}** 条\n\n"
                    f"故事设定：**{counts.get('lore', 0)}** 段\n\n"
                    f"本会话阶段性总结：**{summaries_count(session_id)}** 条\n\n"
                    f"本会话消息：**{store.count_messages(session_id)}** 条 · "
                    f"全部会话：**{stats.get('sessions', 0)}** 个"
                )
                st.caption(f"可用表情暗号 {len(available_sticker_codes())} 个")
                query = st.text_input("试试检索长期记忆：", key="memory_probe")
                if st.button("🔎 检索一下", key="btn_probe", **wide()) and query.strip():
                    with st.spinner("翻找记忆碎片..."):
                        hit = rag.recall(
                            query.strip(),
                            n_memory=3,
                            n_lore=2,
                            session_id=(session_id if memory_scope == config.MEMORY_SCOPE_SESSION else None),
                        )
                    st.caption(f"命中：对话 {hit['memory_hits']} 条 / 设定 {hit['lore_hits']} 段")
                    text = (hit.get("memory") or "") + (hit.get("lore") or "")
                    st.text(text.strip() or "没有找到相关记忆呢……")

                st.divider()
                st.markdown("**记忆管理**")
                st.caption("这里只列长期对话记忆（向量库）；「关于你的事实」在「她记得的事」里删。")
                try:
                    import memory_admin as _ma

                    _mems = _ma.list_memories("local", limit=10)
                    for _m in _mems:
                        _c1, _c2 = st.columns([6, 1])
                        _c1.caption(
                            f"{str(_m.get('ts') or '')[:10]} · {str(_m.get('text') or '')[:90]}"
                        )
                        if _c2.button("删", key=f"delmem_{_m['id']}"):
                            if _ma.delete_memory(str(_m["id"]), "local"):
                                st.toast("这条记忆删掉了")
                                st.rerun()
                    if not _mems:
                        st.caption("还没有长期记忆。")
                except Exception as _exc:
                    st.caption(f"读取记忆失败：{_exc}")

                _wipe_ok = st.checkbox(
                    "我确认清空长期记忆（向量 + 关于你的事实，会先备份）",
                    key="wipe_mem_ok",
                )
                if st.button(
                    "🧹 清空长期记忆",
                    key="btn_wipe_mem",
                    disabled=not _wipe_ok,
                    **wide(),
                ):
                    try:
                        _res = _ma.wipe("local")
                        st.toast(
                            f"清空完成：记忆 {_res['memories']} 条、事实 {_res['facts']} 条、"
                            f"候选 {_res.get('candidates', 0)} 条"
                        )
                        st.caption(f"备份：{_res['backup']}")
                        st.rerun()
                    except Exception as _exc:
                        st.error(f"清空失败：{_exc}")
            else:
                st.warning("向量库暂时不可用，长期记忆这轮没生效。")
                st.caption(str(counts.get("error") or ""))

        # ---------------- 她想给你看的 ----------------
    st.markdown(
        '''<div style="display:flex;align-items:center;gap:8px;margin:10px 0 2px 2px;"><img src="/app/static/icons/wink.png" style="width:26px;height:26px;border-radius:8px;object-fit:cover;box-shadow:0 1px 4px rgba(255,140,170,.35);"></div>''',
        unsafe_allow_html=True,
    )
    # ---------------- 我的资料（称呼 / 生日 / 城市 / 时区 / 自我介绍） ----------------
    with st.expander("你们的关系", expanded=False):
        try:
            import relationship as _rel

            _st = _rel.status("local")
            st.markdown(
                f"**{_st['stage_cn']}** · 从 {_st['since']} 起（{_st['days']} 天）"
            )
            st.caption(f"她叫你「{_st['she_calls_him']}」；你叫她「{_st['he_calls_her']}」")
            if _st["pending"]:
                st.caption("他提过、她还没答应的称呼：" + "、".join(_st["pending"]))
            if _st["refused"]:
                st.caption("她已经拒过的称呼：" + "、".join(_st["refused"]))
            if _st["evidence"]:
                with st.expander("最近的关系记录"):
                    for _e in reversed(_st["evidence"]):
                        st.caption(
                            f"{_e.get('at', '')} · {_e.get('kind', '')} · {_e.get('quote', '')}"
                        )
            st.caption("关系是慢变的：阶段只升不降、一次一级；这里只读。")
        except Exception as _exc:
            st.caption(f"关系状态暂时读不到：{_exc}")

    with st.expander("我的资料", expanded=False):
        _pf = user_profile.load()
        st.caption("这些只存在本机；她会用它们称呼你、判断城市和时间。")
        with st.form("form_user_profile"):
            _pf_nick = st.text_input(
                "昵称", value=_pf["nickname"], placeholder="她可以叫你的名字", max_chars=20, key="profile_nickname"
            )
            _pf_gender = st.selectbox(
                "性别",
                list(user_profile.GENDERS),
                index=list(user_profile.GENDERS).index(_pf["gender"]) if _pf["gender"] in user_profile.GENDERS else 0,
                format_func=lambda key: user_profile.GENDERS[key],
                key="profile_gender",
            )
            _pf_addr = st.text_input(
                "称呼偏好",
                value=_pf["address"],
                help="她叫你什么；默认「伙伴」",
                max_chars=12,
                key="profile_address",
            )
            _pf_bd = st.text_input(
                "生日（YYYY-MM-DD，可不填）",
                value=_pf["birthday"],
                placeholder="1998-09-10",
                max_chars=10,
                key="profile_birthday",
            )
            _pf_city = st.text_input(
                "默认城市",
                value=_pf["city"],
                help="天气等需要城市的工具会优先用它",
                max_chars=20,
                key="profile_city",
            )
            _pf_tz_keys = [key for key, _ in user_profile.TIMEZONES]
            if _pf["timezone"] not in _pf_tz_keys:
                _pf_tz_keys = [_pf["timezone"]] + _pf_tz_keys
            _pf_tz = st.selectbox(
                "时区",
                _pf_tz_keys,
                index=_pf_tz_keys.index(_pf["timezone"]) if _pf["timezone"] in _pf_tz_keys else 0,
                format_func=lambda key: user_profile.TIMEZONE_LABELS.get(key, key),
                key="profile_timezone",
            )
            _pf_intro = st.text_area(
                "自我介绍",
                value=_pf["intro"],
                max_chars=500,
                height=90,
                placeholder="比如：我在北京上学，平时喜欢……",
                key="profile_intro",
            )
            _pf_save = st.form_submit_button("保存资料", **wide())

        if _pf_save:
            try:
                user_profile.save(
                    {
                        "nickname": _pf_nick,
                        "gender": _pf_gender,
                        "address": _pf_addr,
                        "birthday": _pf_bd,
                        "city": _pf_city,
                        "timezone": _pf_tz,
                        "intro": _pf_intro,
                    }
                )
                st.toast("资料已保存")
                st.rerun()
            except Exception as _exc:
                st.error(f"保存失败：{_exc}")

        if st.button("清空资料", key="profile_reset", **wide()):
            try:
                user_profile.reset()
            except Exception as _exc:
                st.error(f"清空失败：{_exc}")
                st.stop()
            st.session_state["_profile_reset_pending"] = True
            st.toast("资料已清空")
            st.rerun()

    # ---------------- 外观（头像 / 背景 / 主题） ----------------
    with st.expander("外观", expanded=False):
        _ui = ui_settings.load()
        st.caption("只改你看到的界面；图片存在本机，不会上传到别处。")
        with st.form("form_ui_appearance", clear_on_submit=True):
            _theme_keys = list(ui_settings.THEMES.keys())
            _theme_now = _ui.get("theme", "sakura")
            _theme = st.selectbox(
                "界面主题",
                _theme_keys,
                index=_theme_keys.index(_theme_now) if _theme_now in _theme_keys else 0,
                format_func=lambda key: ui_settings.THEMES[key]["label"],
                key="ui_theme",
            )
            _ai_up = st.file_uploader(
                "她的头像（方形最好，会自动缩到 256）",
                type=["png", "jpg", "jpeg", "webp"],
                key="ui_avatar_ai_upload",
            )
            _user_up = st.file_uploader(
                "你的头像（方形最好）",
                type=["png", "jpg", "jpeg", "webp"],
                key="ui_avatar_user_upload",
            )
            _bg_up = st.file_uploader(
                "聊天背景（横图，建议 16:9）",
                type=["png", "jpg", "jpeg", "webp"],
                key="ui_background_upload",
            )
            _veil = st.slider(
                "背景遮罩（越大字越清楚）",
                0.0,
                0.8,
                value=float(_ui.get("bg_veil", 0.28)),
                step=0.05,
                key="ui_bg_veil",
            )
            _font = st.slider(
                "聊天字号",
                14.0,
                18.0,
                value=float(_ui.get("font_size", 15.5)),
                step=0.5,
                key="ui_font_size",
            )
            _save_ui = st.form_submit_button("保存并应用", **wide())

        if _save_ui:
            try:
                _patch = {
                    "theme": _theme,
                    "bg_veil": float(_veil),
                    "font_size": float(_font),
                }
                if _ai_up is not None:
                    _patch["avatar_ai"] = ui_settings.save_image("avatar_ai", _ai_up.getvalue())
                if _user_up is not None:
                    _patch["avatar_user"] = ui_settings.save_image("avatar_user", _user_up.getvalue())
                if _bg_up is not None:
                    _patch["background"] = ui_settings.save_image("background", _bg_up.getvalue())
                ui_settings.save(_patch)
                st.toast("外观已保存")
                st.rerun()
            except Exception as _exc:
                st.error(f"保存失败：{_exc}")

        _p1, _p2, _p3 = st.columns(3)
        with _p1:
            _ai_url = ui_settings.asset_url(_ui.get("avatar_ai") or "")
            if _ai_url:
                st.image(_ai_url, width=56)
            else:
                st.caption("她：默认")
        with _p2:
            _user_url = ui_settings.asset_url(_ui.get("avatar_user") or "")
            if _user_url:
                st.image(_user_url, width=56)
            else:
                st.caption("你：默认")
        with _p3:
            _bg_url = ui_settings.asset_url(_ui.get("background") or "")
            if _bg_url:
                st.image(_bg_url, width=56)
            else:
                st.caption("背景：默认")

        if st.button("清除背景", key="ui_clear_bg", **wide()):
            ui_settings.save({"background": ui_settings.clear_image("background")})
            st.rerun()
        if st.button("恢复默认外观", key="ui_reset", **wide()):
            ui_settings.reset()
            st.toast("已恢复默认外观")
            st.rerun()

    with st.expander("设置与工具", expanded=False):
        st.toggle(
            "自动刷新（让她发来的消息自己出现）",
            value=bool(st.session_state.get("auto_refresh", True)),
            key="auto_refresh",
            help="每 5 秒检查一次有没有新消息；关掉就只能手动刷新",
        )
        st.caption("")


        with st.expander("系统设置"):
            st.write("在这里管理当前会话~")
            if st.button("🧹 清空当前会话的消息", key="btn_clear_session", **wide()):
                removed = store.clear_messages(session_id)
                st.session_state["audio_by_msg"] = {}
                st.success(f"已清空本会话的 {removed} 条消息~ 长期记忆还在哦♪")
                st.rerun()
            st.caption(f"存储位置：{stats.get('path', '?')}")
            if stats.get("mode") == "memory":
                st.warning("会话库当前运行在内存模式（不落盘）。")

            # ---------------- 她的主动关心 ----------------
            st.markdown("**💌 主动关心**")
            try:
                import companion as _companion

                _care_on = st.checkbox(
                    "允许她主动说一句话（早安 / 晚安 / 你很久没来）",
                    value=_companion.enabled(),
                    key="care_enabled",
                )
                if _care_on != _companion.enabled():
                    _companion.set_enabled(_care_on)
                _state = _companion.load_state()
                _last = _state.get("last_care_at") or "还没主动说过话"
                _pol = _companion.policy()
                st.caption(
                    f"上次主动：{_last} · 今天 {_state.get('count_' + _companion._now().date().isoformat(), 0)} 次"
                    f"（{_pol['start_hour']}:00~{_pol['end_hour']}:00，每天最多 {_pol['max_per_day']} 次，"
                    f"间隔至少 {int(_pol['cooldown_minutes']) // 60} 小时）"
                )
                _col_a, _col_b = st.columns(2)
                if _col_a.button("💌 现在说一句", key="btn_care_now", **wide()):
                    with st.spinner("她正在想该说什么…"):
                        _res = _companion.tick(force="missing")
                    if _res.get("sent"):
                        st.success(f"她说：{_res.get('text')}")
                        st.rerun()
                    else:
                        st.error(_res.get("info", {}).get("why") or "这次没说成")
                if _col_b.button("🌙 试一句晚安", key="btn_care_night", **wide()):
                    with st.spinner("她正在想该说什么…"):
                        _res = _companion.tick(force="night")
                    if _res.get("sent"):
                        st.success(f"她说：{_res.get('text')}")
                        st.rerun()
                    else:
                        st.error(_res.get("info", {}).get("why") or "这次没说成")
            except Exception as _exc:
                st.caption(f"主动关心暂不可用：{_exc}")

            # ---------------- 使用与休息 ----------------
            st.divider()
            st.markdown("**🕯 使用与休息**")
            try:
                import deliberate as _dl
                import usage as _usage

                _us = _usage.status("local")
                st.caption(f"今天聊了 {_us['minutes']} 分钟 · 你说了 {_us['count']} 句")
                _ds = _dl.status("local")
                if _ds.get("mute_until"):
                    st.caption(f"今晚不打扰到 {_ds['mute_until']}（到点自动解除）")
                _m1, _m2 = st.columns(2)
                if _m1.button("🌙 今晚不打扰（10 小时）", key="btn_mute_night", **wide()):
                    _dl.mute("local", 10)
                    st.toast("到明早之前她不会主动开口")
                    st.rerun()
                if _m2.button("取消静音", key="btn_unmute", **wide()):
                    _dl.unmute("local")
                    st.toast("已取消静音")
                    st.rerun()
            except Exception as _exc:
                st.caption(f"使用状态暂时读不到：{_exc}")

            # ---------------- 声音来源 ----------------
            st.markdown("**🔊 她的声音**")
            try:
                import tts_local

                local_state = tts_local.info()
            except Exception as exc:
                local_state = {"ok": False, "error": str(exc)[:80]}

            _provider_override = st.session_state.get("tts_provider")
            _provider_now = _provider_override or getattr(config, "TTS_PROVIDER", "auto")
            _choice = st.radio(
                "用哪种声音",
                ["auto（本地优先，失败退回云端）", "local（只用本地）", "minimax（只用云端）"],
                index={"auto": 0, "local": 1, "minimax": 2}.get(_provider_now, 0),
                key="tts_provider_radio",
            )
            st.caption(
                f"auto 模式：**{getattr(config, 'TTS_LOCAL_MAX_CHARS', 60)} 字以内用本地声音**（更像她），"
                "更长的用云端（稳定、不占内存）"
            )

            _map = {
                "auto（本地优先，失败退回云端）": "auto",
                "local（只用本地）": "local",
                "minimax（只用云端）": "minimax",
            }
            config.TTS_PROVIDER = _map.get(_choice, "auto")

            if local_state.get("ok"):
                st.caption(
                    f"本地声音：**已就绪**（{local_state.get('device')} · 参考 {local_state.get('ref')}）"
                )
            else:
                st.caption("本地声音：**未启动**（点下面按钮，第一次约 10~20 秒加载模型）")

            # 不管有没有就绪，都把按钮留着（就绪时是"重启"）—— 之前就绪就隐藏，容易被当成"没了"
            _c1, _c2 = st.columns(2)
            if _c1.button(
                "▶ 启动/重启本地声音" if local_state.get("ok") else "▶ 启动本地声音",
                key="btn_start_voice",
                **wide(),
            ):
                with st.spinner("正在启动她自己的声音…"):
                    try:
                        import tts_local as _tl

                        _tl.START_COOLDOWN = 0 if hasattr(_tl, "START_COOLDOWN") else 0
                        ok = _tl.ensure_started()
                    except Exception as exc:
                        ok = False
                        st.warning(f"启动失败：{exc}")
                if ok:
                    st.rerun()
                else:
                    st.warning("没能启动（可以先用云端声音，或看 logs/tts_server.log）")

            if st.button("🧽 清空语音缓存（换模型后用）", key="btn_clear_tts_cache", **wide()):
                st.session_state["tts_cache"] = {}
                st.session_state["audio_by_msg"] = {}
                st.success("已清空，下次点 🎵 会重新合成")

            if _c2.button("🔊 试听一句", key="btn_voice_test", **wide()):
                with st.spinner("让她说一句…"):
                    try:
                        import tts_local as _tl2

                        _audio = _tl2.synthesize("今天也辛苦了呀，人家陪着你好不好？", speed=0.90, use_cache=False)
                    except Exception:
                        _audio = None
                if _audio:
                    st.audio(_audio, format="audio/wav")
                    st.caption("这是**本地声音**（v2Pro）现在的样子")
                else:
                    st.warning("本地声音没出来（可能还在加载，或这次退回云端了）")

        # ---------------- 轨迹 ----------------
        with st.expander("最近一次执行轨迹 (Trace)"):
            # 只展示最近一轮；取不到就退回本次对话内存里的那一轮
            last_trace = None
            turn_label = None
            source = "trace.jsonl"
            try:
                _recent = trace_log.read_events(limit=200)
            except Exception:
                _recent = []
            if _recent:
                turn_label = _recent[-1].get("turn_id")
                last_trace = [e for e in _recent if e.get("turn_id") == turn_label]
            else:
                last_trace = st.session_state.get("last_trace")
                turn_label = st.session_state.get("last_turn_id")
                source = "本次对话"

            if last_trace:
                st.caption(f"turn_id: {turn_label or '?'} · 共 {len(last_trace)} 条事件 · 文件：trace.jsonl")
                render_pipeline(last_trace, key="side")
                st.json(last_trace)
            else:
                st.write("还没有执行记录哦~ 说一句话就会有啦♪")

            # 完整轨迹从这里导出（文件本身也一直存在项目根目录）
            try:
                _trace_file = Path(config.BASE_DIR) / "trace.jsonl"
                if _trace_file.is_file():
                    st.download_button(
                        "⬇ 下载完整 trace.jsonl",
                        data=_trace_file.read_bytes(),
                        file_name="trace.jsonl",
                        mime="application/x-ndjson",
                        key="dl_trace",
                    )
            except Exception:
                pass

        st.markdown(
            "<br><p style='text-align:center; color:#ff9cac; font-size:12px; font-style:italic;'>“曾许下心愿，等待你的出现 ♪”</p>",
            unsafe_allow_html=True,
        )


# ================= 自动刷新（她发来的消息自己出现） =================
# 为什么需要：Streamlit 只在"你有操作"时重画；后台写进库的消息（主动关心、别的窗口、
# 她自己逛完的分享）不刷新就看不到。这里每 5 秒探一次库，发现新消息就整页重画一次。
def _auto_refresh_enabled() -> bool:
    return bool(st.session_state.get("auto_refresh", True))


@st.fragment(run_every="10s")
def _live_probe() -> None:
    if not _auto_refresh_enabled():
        return
    # 她正在生成回答时不要重绘（否则会打断/重复这一轮）
    try:
        _started = float(st.session_state.get("_turn_started_at") or 0)
        if _started and (time.time() - _started) < 300:
            return
    except Exception:
        pass
    try:
        rows = store.get_messages(session_id, limit=1) or []
        newest = int(rows[-1].get("id") or 0) if rows else 0
        key = f"_live_seen::{session_id}"
        seen = int(st.session_state.get(key) or 0)
        if newest and newest != seen:
            st.session_state[key] = newest
            if seen:                      # 第一次只是记录基准，不重画
                st.rerun(scope="app")
    except Exception:
        return


# ================= 渲染当前会话的历史消息 =================
# 注意：每次 rerun 都从数据库读取（不缓存在 session_state 里），这样多窗口才能看到彼此的新消息
_live_probe()

_all_messages = store.get_messages(session_id)
_show_key = f"_show_n::{session_id}"
_show_n = int(st.session_state.get(_show_key) or 60)
if len(_all_messages) > _show_n:
    _more = len(_all_messages) - _show_n
    if st.button(f"⬆ 显示更早的 50 条（还有 {_more} 条）", key=f"btn_more::{session_id}"):
        st.session_state[_show_key] = _show_n + 50
        st.rerun()
messages = _all_messages[-_show_n:]
audio_by_msg = st.session_state.setdefault("audio_by_msg", {})

for message in messages:
    try:
        role = message.get("role")
        message_id = message.get("id")
        avatar = avatar_for("user" if role == "user" else "ai")
        with st.chat_message(role, avatar=avatar):
            # 她/他发过的图片（桌面版识图功能存的）
            image_url = message.get("image_url")
            if image_url:
                try:
                    file_path = Path(__file__).resolve().parent / str(image_url).lstrip("/").replace(
                        "static/uploads/", "static_api/uploads/"
                    )
                    if file_path.is_file():
                        st.image(str(file_path), width=260)
                except Exception:
                    pass
            st.markdown(replace_stickers(message.get("content", "")), unsafe_allow_html=True)

            if role == "assistant":
                audio = audio_by_msg.get(message_id)
                if audio:
                    st.audio(audio, format=_audio_mime(audio))
                elif st.button("🎵", key=f"tts_btn_{message_id}", help="让小涟念给你听吧~"):
                    with st.spinner("生成声音..."):
                        audio_bytes = play_voice(message.get("content", ""), message_id)
                    if audio_bytes:
                        audio_by_msg[message_id] = audio_bytes
                        st.rerun()
                    else:
                        st.error("小涟暂时不想说话呢，请稍后再试~")
    except Exception as exc:
        # 原来这里只记日志，那条消息就整条不见了（看起来像"我发的没显示"）。
        # 现在至少退化成纯文本，宁可难看也别吞掉。
        config.get_logger().warning("渲染消息 %s 失败：%s", message.get("id"), exc)
        try:
            with st.chat_message(role if role in ("user", "assistant") else "assistant"):
                st.text(str(message.get("content") or ""))
            trace_log.log_event(
                {"event": "render_fallback", "message_id": message.get("id"), "error": str(exc)[:200]}
            )
        except Exception:
            pass


# ================= 接收用户输入 =================
try:
    import sticker_sync

    sticker_sync.sync()
except Exception:
    pass
try:
    _codes = available_sticker_codes()
except Exception:
    _codes = []

_queued = st.session_state.get("queued_sticker") or ""
if _codes:
    _c_hint, _c_sticker = st.columns([9, 1])
    with _c_sticker:
        with st.popover("♪", use_container_width=True):
            _per_row = 5
            for _r in range(0, len(_codes), _per_row):
                _cols = st.columns(_per_row)
                for _i, _code in enumerate(_codes[_r : _r + _per_row]):
                    with _cols[_i]:
                        # 走 static 直链：省掉服务端"读图 + 缩到 52px 再编码"（约 2.5ms/张，
                        # 12 张就是 30ms，而且每次重跑都要重来一遍）
                        if (config.BASE_DIR / "static" / "stickers" / f"{_code}.png").is_file():
                            st.image(f"/app/static/stickers/{_code}.png", width=52, caption=_code)
                        elif (config.STICKER_DIR / f"{_code}.png").is_file():
                            st.image(str(config.STICKER_DIR / f"{_code}.png"), width=52, caption=_code)
                        if st.button("选" if _code != _queued else "已选",
                                     key=f"pick_sticker_{_code}", use_container_width=True):
                            st.session_state["queued_sticker"] = _code
                            st.rerun()
    with _c_hint:
        if _queued:
            _q1, _q2, _q3, _q4 = st.columns([1, 1, 1, 5])
            _qp = config.STICKER_DIR / f"{_queued}.png"
            _q_static = config.BASE_DIR / "static" / "stickers" / f"{_queued}.png"
            if _q_static.is_file():
                _q1.image(f"/app/static/stickers/{_queued}.png", width=44)
            elif _qp.is_file():
                _q1.image(str(_qp), width=44)
            if _q2.button("单独发", key="send_queued_only", use_container_width=True):
                st.session_state["pending_turn"] = {
                    "prompt": f"（伙伴发来一个表情：[{_queued}]）",
                    "display": f"[{_queued}]",
                }
                st.session_state.pop("queued_sticker", None)
                st.rerun()
            if _q3.button("取消", key="clear_queued", use_container_width=True):
                st.session_state.pop("queued_sticker", None)
                st.rerun()
            _q4.caption(f"已选 [{_queued}]：直接打字发送，会跟着这条一起发出去")
        else:
            st.caption("点右边 ♪ 挑个表情（会先排队），然后打字发送就一起带上；只想发表情点「单独发」。")

_chat_value = st.chat_input(
    "cyrene期待着与你聊天",
    accept_file=True,
    file_type=["png", "jpg", "jpeg", "webp", "gif", "mp3", "wav", "m4a", "ogg", "flac"],
    max_upload_size=30,
)
pending_turn = st.session_state.pop("pending_turn", None)

typed_prompt = ""
uploaded_images: list = []
uploaded_audio: list = []
if _chat_value:
    typed_prompt = (getattr(_chat_value, "text", "") or "").strip()
    _files = list(getattr(_chat_value, "files", None) or [])
    # 音频和图片分开：音频给她"摸"，图片给她"看"
    uploaded_audio = [f for f in _files if str(getattr(f, "name", "")).lower().rsplit(".", 1)[-1]
                      in ("mp3", "wav", "m4a", "ogg", "flac")]
    uploaded_images = [f for f in _files if f not in uploaded_audio]
    # 同一条文字 3 秒内只发一次（防连点/重复回车）
    try:
        _last = st.session_state.get("_last_sent") or {}
        if typed_prompt and _last.get("text") == typed_prompt and (
            time.time() - float(_last.get("ts") or 0)
        ) < 3:
            typed_prompt = ""
            uploaded_images = []
        elif typed_prompt:
            st.session_state["_last_sent"] = {"text": typed_prompt, "ts": time.time()}
    except Exception:
        pass

image_data_url = ""
image_url_for_history = ""
_ocr_text = ""
_music_desc = ""
_music_name = ""
if uploaded_audio:
    try:
        import music_ear

        _af = uploaded_audio[0]
        _music_name = str(getattr(_af, "name", "song.mp3"))
        _dst = Path(config.UPLOAD_DIR) / f"music_{int(time.time())}_{_music_name}"
        _dst.parent.mkdir(parents=True, exist_ok=True)
        _dst.write_bytes(_af.getvalue())
        _music_desc = music_ear.describe_for_prompt(_dst)
        if not _music_desc:
            _info = music_ear.analysis(_dst)
            _music_desc = f"\n【伙伴发来一首音乐】（分析失败：{_info.get('error')}）\n"
    except Exception as _me:
        config.get_logger().warning("音乐分析失败：%s", _me)
if uploaded_images and not uploaded_audio:
    # 更高清（长边 1400）；长截图会自动切块
    try:
        import image_ocr
        import image_prep
        import media

        raw = uploaded_images[0].getvalue()
        saved = media.save_raw(raw, config.UPLOAD_DIR, "/static/uploads", max_side=1400)
        if saved:
            image_url_for_history = saved
        urls = image_prep.prepare(raw, max_side=1400)
        image_data_url = urls[0] if urls else ""
        _ask_text = bool(typed_prompt) and any(
            w in typed_prompt
            for w in ("写了什么", "写的什么", "念一下", "读一下", "文字", "截图", "翻译", "识别")
        )
        if urls and (len(urls) > 1 or _ask_text):
            _ocr_text = image_ocr.ocr_many(urls)
    except Exception as exc:
        config.get_logger().warning("桌面版处理图片失败：%s", exc)

if _ocr_text:
    prompt = (
        (typed_prompt or "帮我看看这张图")
        + "\n\n（伙伴发来的图里，人家读到的文字如下，供你参考：\n"
        + _ocr_text[:4000]
        + "\n）"
    )
    display_text = typed_prompt or "（我发了一张图给她）"
elif uploaded_audio:
    prompt = (
        (typed_prompt + "\n\n" if typed_prompt else "")
        + _music_desc
        + "\n（伙伴刚发来一首音乐，说说你从里面感觉到什么。）"
    )
    display_text = typed_prompt or f"（我发了一首歌给她：{_music_name}）"
elif typed_prompt or image_data_url:
    prompt = typed_prompt or "（人家收到你发来的一张图片，自己看看是什么吧）"
    display_text = typed_prompt or "（我发了一张图给她）"
elif pending_turn:
    prompt = pending_turn.get("prompt") or ""
    display_text = pending_turn.get("display") or "（我把一个文件交给人家了）"
    # 同一件事 20 秒内只跑一次（Streamlit 偶发整页重跑会让它跑两遍）
    try:
        _pt_sig = (prompt or "")[:200] + "|" + (display_text or "")[:80]
        _pt_last = st.session_state.get("_pending_guard") or {}
        if _pt_last.get("sig") == _pt_sig and (time.time() - float(_pt_last.get("ts") or 0)) < 20:
            prompt, display_text = "", ""
        else:
            st.session_state["_pending_guard"] = {"sig": _pt_sig, "ts": time.time()}
    except Exception:
        pass
else:
    prompt, display_text = "", ""

# 选过表情 + 这轮有内容 → 把表情一起带上（"只发这个表情"走 pending_turn）
_picked_sticker = ""
if prompt:
    _queued_pick = ""
    try:
        _queued_pick = str(st.session_state.pop("queued_sticker", "") or "")
    except Exception:
        _queued_pick = ""
    if _queued_pick and f"[{_queued_pick}]" not in (display_text or ""):
        prompt = prompt + f"\n\n（伙伴还发了一个表情：[{_queued_pick}]）"
        display_text = (display_text or "") + f"[{_queued_pick}]"

_TRIVIAL_PROMPTS = (
    "在吗", "在不在", "在么", "晚安", "早安", "早上好", "晚上好", "午安", "睡了",
    "你好", "hi", "hello", "嗯", "嗯嗯", "哦", "好", "好吧", "好的", "哈哈哈", "在",
)
def _worth_remembering(prompt: str, answer: str) -> bool:
    """这句话值不值得进长期记忆（废话不写，越用越吵）。"""
    p = (prompt or "").strip()
    a = (answer or "").strip()
    if not p or not a:
        return False
    if len(p) <= 6 and any(w in p.lower() for w in _TRIVIAL_PROMPTS):
        return False
    if len(p) < 5 and len(a) < 12:
        return False
    return True


def _error_hint(err: str) -> str:
    """把服务端错误翻译成一句人能看懂的运维提示（不给"她"念）。

    为什么单拎出来：模型欠费 / Key 失效的时候，返回的是一坨 JSON，
    以前这坨 JSON 会被塞进她的道歉话里，看起来像"她坏了"。
    现在她说人话，这句话说问题，各自说各自的。
    """
    e = (err or "").lower()
    if "insufficient_balance" in e or "402" in e:
        return "模型账户额度不足（402）：去 MiniMax 充值，或在 .env 里换 OPENAI_BASE_URL 和 MODEL。"
    if "401" in e or "invalid api key" in e or "authentication" in e or "unauthorized" in e:
        return "API Key 无效或过期（401）：检查 .env 里的 MINIMAX_API_KEY。"
    if "429" in e or "rate limit" in e or "too many requests" in e:
        return "被限流了（429）：等几分钟再试。"
    if "timeout" in e or "timed out" in e:
        return "模型接口超时：网络或代理问题，看看 .env 里的 OPENAI_PROXY。"
    return "服务端出错，详情在 logs/streamlit.log 里搜 turn_error。"


if prompt:
    st.session_state["_turn_started_at"] = time.time()
    turn_id = trace_log.new_turn_id()
    # 会话里只存"短的那句"，文件正文只在这一轮发给模型 —— 避免把历史撑爆
    store.add_message(
        session_id, "user", display_text, turn_id=turn_id, image_url=image_url_for_history or None
    )
    store.auto_title(session_id, display_text)
    try:
        import usage as _usage

        _usage.note("local")
    except Exception:
        pass

    with st.chat_message("user", avatar=avatar_for("user")):
        if image_url_for_history:
            try:
                st.image(str(Path(config.UPLOAD_DIR) / Path(image_url_for_history).name), width=260)
            except Exception:
                pass
        st.markdown(replace_stickers(display_text), unsafe_allow_html=True)

    full_text = ""
    display_trace: list[dict] = []

    with st.chat_message("assistant", avatar=avatar_for("ai")):
        try:
            # 占位符放在 spinner 外面：否则 spinner 收起前，界面不会逐块刷新
            _stream_ph = st.empty()
            with st.spinner("昔涟正在思考..."):
                history = store.get_messages(session_id)[slice(*config.PROMPT_HISTORY_SLICE)]
                result = react(
                    prompt,
                    history=history,
                    turn_id=turn_id,
                    session_id=session_id,
                    memory_scope=memory_scope,
                    image=image_data_url or None,
                )
                display_trace = list(result.get("trace") or [])
            # 边收边吐：占位符逐块更新，别攒完再渲染
            _last_paint = 0.0
            for chunk in result.get("answer_stream") or []:
                full_text += chunk
                _now_paint = time.time()
                if _now_paint - _last_paint >= 0.04:
                    _last_paint = _now_paint
                    try:
                        _stream_ph.markdown(
                            replace_stickers(full_text.strip()), unsafe_allow_html=True
                        )
                    except Exception:
                        _stream_ph.write(full_text)
            # 不要清空：直接把最终文本画在同一个占位符里，避免"文字突然消失再重刷"
            _ph_rendered = False
            try:
                _final_txt = full_text.strip()
                _stream_ph.markdown(
                    replace_stickers(_final_txt), unsafe_allow_html=True
                )
                _ph_rendered = True
            except Exception:
                _stream_ph.write(full_text)
                _ph_rendered = True
        except Exception as exc:
            # react 理论上不会抛异常；万一真的抛了，这一轮也不能把页面带走
            config.get_logger().warning("本轮对话异常：%s", exc)
            display_trace.append(
                trace_log.log_event(
                    {"event": "ui_turn_exception", "session_id": session_id, "error": str(exc)[:500]},
                    turn_id=turn_id,
                )
            )
            st.error(f"这一轮出了点小意外：{exc}")

        # 1. 渲染回复（表情暗号 -> 图片）；顺手去掉头尾空白
        full_text = full_text.strip()
        if not full_text:
            full_text = "（人家这一轮没说出话来……伙伴再试一次好不好？）"
        if not locals().get("_ph_rendered"):
            try:
                st.markdown(replace_stickers(full_text), unsafe_allow_html=True)
            except Exception:
                st.write(full_text)

        # 服务端出错时，她说的是兜底话术——真正的原因用运维口吻单独说，
        # 不塞进她嘴里（以前 402 欠费的 JSON 就是这么被她念出来的）。
        if str(result.get("status") or "") == "error":
            st.warning("这次没能正常回答（上面是她的话术兜底）。" + _error_hint(result.get("error", "")))

        # 她自己心里挂着的事：每 8 轮在后台扫一遍（不阻塞回复）
        # 注意：这里必须给 owner。之前写的是裸 name `owner`，而这个脚本里从没定义过它，
        # 于是每轮都 NameError 被下面的 except 吞掉——fact_sweep 一次都没真正跑过。
        try:
            import fact_sweep as _fsw

            _fsw.maybe_sweep(
                "local",
                list(history or [])
                + [
                    {"role": "user", "content": display_text},
                    {"role": "assistant", "content": full_text},
                ],
            )
        except Exception:
            pass

        try:
            import want_sweep as _wsw

            _wsw.maybe_sweep(
                "local",
                list(history or [])
                + [
                    {"role": "user", "content": display_text},
                    {"role": "assistant", "content": full_text},
                ],
            )
        except Exception:
            pass

        # 2. 落短期记忆（当前会话）
        # 防止同一句回答被存两遍（10 秒内内容完全一致就跳过）
        _dup_guard = False
        try:
            _prev = store.get_messages(session_id, limit=2) or []
            for _m in reversed(_prev):
                if _m.get("role") != "assistant":
                    continue
                _age = time.time() - __import__("datetime").datetime.strptime(
                    str(_m.get("created_at"))[:19], "%Y-%m-%d %H:%M:%S"
                ).timestamp()
                if _age < 10 and str(_m.get("content") or "").strip() == full_text.strip():
                    _dup_guard = True
                break
        except Exception:
            _dup_guard = False
        if not _dup_guard:
            store.add_message(session_id, "assistant", full_text, turn_id=turn_id)
        st.session_state.pop("_turn_started_at", None)

        # 2.5 她自己的记忆层：从她刚说的话里抽一条"关于她自己"的（必须是原话子串）
        try:
            import self_memory as _selfmem

            _card = None
            try:
                import threading as _th

                def _bg_extract(_u=display_text, _a=full_text, _sid=session_id, _turn=turn_id):
                    try:
                        import self_memory as _sm2

                        _c = _sm2.maybe_extract(_u, _a, session_id=_sid, owner="local")
                        if _c:
                            config.get_logger().info("记住她自己说的：%s", _c.get("text"))
                            trace_log.log_event(
                                {
                                    "event": "self_memory_saved",
                                    "text": _c.get("text"),
                                    "kind": _c.get("kind"),
                                    "session_id": _sid,
                                },
                                turn_id=_turn,
                            )
                    except Exception:
                        pass

                _th.Thread(target=_bg_extract, daemon=True).start()
            except Exception:
                pass
            if _card:
                config.get_logger().info("记住她自己说的：%s", _card.get("text"))
                trace_log.log_event(
                    {"event": "self_memory", "text": _card.get("text"), "kind": _card.get("kind")},
                    turn_id=turn_id,
                )
        except Exception as _exc:
            config.get_logger().warning("自我记忆抽取失败（忽略）：%s", _exc)

        # 3. 落长期记忆（RAG）；会话范围记忆带 session_id
        #    注意：用 display_text 而不是 prompt —— 读文件那一轮的 prompt 里带着整份文件正文，
        #    把它塞进长期记忆会污染检索（每次都被翻出来一大段）。
        _turn_failed = str(result.get("status") or "") in ("parse_failed", "error")
        if _turn_failed:
            # 那句"没接住"是兜底话术，不是她真的想说的话 —— 别让它进长期记忆，
            # 否则以后她会以为自己失手过，还会拿它当回忆讲。
            saved = False
        elif len(display_text.strip()) > 5 and len(full_text.strip()) > 10:
            saved = False
            try:
                saved = (
            rag.add_memory(display_text, full_text, session_id=session_id)
            if _worth_remembering(display_text, full_text)
            else False
        )
            except Exception as exc:
                config.get_logger().warning("写入长期记忆失败：%s", exc)
            display_trace.append(
                trace_log.log_event(
                    {"event": "memory_write", "saved": bool(saved), "session_id": session_id},
                    turn_id=turn_id,
                )
            )

        # 4. 中期记忆：每积累若干轮自动总结一次（按会话隔离）
        try:
            summary = maybe_summarize(session_id, store.get_messages(session_id), turn_id=turn_id)
            if summary:
                display_trace.append(
                    trace_log.log_event(
                        {
                            "event": "summary_written",
                            "session_id": session_id,
                            "chars": len(summary.get("text") or ""),
                            "covered_message_id": summary.get("covered_message_id"),
                        },
                        turn_id=turn_id,
                    )
                )
        except Exception as exc:
            config.get_logger().warning("生成中期记忆失败：%s", exc)

        # 5. 本轮 trace（页面内 + 侧边栏都可见）
        with st.expander("查看本次执行轨迹 (Trace)", expanded=False):
            st.caption(f"turn_id: {turn_id} · 会话 {session_id} · 已写入 trace.jsonl")
            render_pipeline(display_trace, key="inline")
            st.json(display_trace)

    st.session_state["last_trace"] = display_trace
    st.session_state["last_turn_id"] = turn_id
    st.rerun()






