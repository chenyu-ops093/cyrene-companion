"""全局配置：路径、环境变量、运行环境判定、安全的 JSON 读写、日志。

设计目标
1. 所有路径都基于「本文件所在目录」推导，不再依赖 os.getcwd()，
   这样无论从哪个工作目录启动 streamlit / python 脚本都不会找不到文件。
2. .env 只做「只读加载」，绝不写回；隐私文件与数据文件不在这里改动。
3. 所有文件 IO 都是「出错就降级」，把异常记进日志而不是把主流程带崩。
"""

from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

# --------------------------------------------------------------------------
# 环境变量读取（后面所有配置都要用，所以放在最前面）
# --------------------------------------------------------------------------
def env(name: str, default: str | None = None) -> str | None:
    """读取环境变量；空字符串视为未设置。"""
    try:
        value = os.getenv(name)
    except Exception:
        value = None
    return value if value else default


# --------------------------------------------------------------------------
# 路径
# --------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent

# ---- 只读加载 .env（隐私文件，只读不写）----
try:
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
except Exception:  # pragma: no cover - 缺少 dotenv 时也不该崩
    pass

def voice_home() -> Path | None:
    """语音环境根目录（GPT-SoVITS 所在的目录）。

    三级回退：
      1. XILIAN_VOICE_HOME（环境变量 / .env）
      2. 仓库内 voice_env/（给不装外部环境的人用）
      3. 都没有 → 返回 None，调用方降级（关闭语音，不影响主程序启动）。
    绝不硬编码任何机器的绝对路径。
    """
    raw = env("XILIAN_VOICE_HOME")
    if raw:
        return Path(raw)
    local = BASE_DIR / "voice_env"
    if local.is_dir():
        return local
    return None


CHAT_HISTORY_FILE = BASE_DIR / "chat_history.json"   # 旧版短期记忆：只读导入用，不再写入
SESSION_DB = Path(                                   # 会话/消息/阶段性总结（SQLite）
    env("XILIAN_SESSION_DB") or str(BASE_DIR / "sessions.db")
)
SUMMARY_FILE = BASE_DIR / "summaries.json"           # 旧的中期记忆文件：只读，不再写入
SUMMARY_LOG_FILE = BASE_DIR / "summaries_v2.json"    # 旧的结构化中期记忆：只读导入用
MEMORY_STATE_FILE = BASE_DIR / "memory_state.json"   # 旧水位线文件：已被 SQLite 取代，保留不删
TRACE_FILE = Path(                                   # 每轮对话的执行轨迹
    env("XILIAN_TRACE_FILE") or str(BASE_DIR / "trace.jsonl")
)
CHROMA_DIR = Path(                                   # 长期记忆（向量库）
    env("XILIAN_CHROMA_DIR") or str(BASE_DIR / "chroma_db")
)
LORE_CARD_FILE = BASE_DIR / "lore_card.txt"          # 关掉长期记忆时用的浓缩世界观
LORE_CANON_FILE = BASE_DIR / "lore_canon.md"              # 故事里的昔涟（主题卡，检索用）
LORE_SELF_FILE = BASE_DIR / "lore_self.txt"                # 她"为什么在这里"（只给她自己，不拿来回答）
DATA_DIR = BASE_DIR / "data"                         # read_file 工具只能读这里
STICKER_DIR = BASE_DIR / "stickers"
AUDIO_CACHE_DIR = BASE_DIR / "audio_cache"
UPLOAD_DIR = Path(                                   # 伙伴发来的图片（识图功能）
    env("XILIAN_UPLOAD_DIR") or str(BASE_DIR / "static_api" / "uploads")
)
AVATAR_DIR = Path(                                   # 用户自己设置的头像（每人一份）
    env("XILIAN_AVATAR_DIR") or str(BASE_DIR / "static_api" / "avatars")
)
BLESSINGS_FILE = Path(                               # 伙伴自己写进签池的句子（可写、会随数据卷保留）
    env("XILIAN_BLESSINGS_FILE") or str(BASE_DIR / "user_blessings.json")
)
REPORTS_FILE = Path(                                 # 客户端错误上报（JSONL，云端在 /data 上）
    env("XILIAN_REPORTS_FILE") or str(BASE_DIR / "reports.jsonl")
)

# 打开桌面版时，若"该写日记了"就顺手写一篇（会花 1 次模型调用）。
# 自检/自动化测试里会把它关掉，避免离线测试去调模型。
AUTO_DIARY = env("XILIAN_AUTO_DIARY", "1").strip().lower() not in ("0", "false", "no", "off")

# --------------------------------------------------------------------------
# 模型 / 服务
# --------------------------------------------------------------------------
DEFAULT_BASE_URL = "https://api.minimaxi.com/v1"
DEFAULT_MODEL = "MiniMax-M3"
DEFAULT_WEATHER_HOST = "https://kx3aatg55n.re.qweatherapi.com"

# --------------------------------------------------------------------------
# 行为参数
# --------------------------------------------------------------------------
SUMMARY_EVERY_USER_TURNS = 6      # 每积累多少轮用户对话生成一次中期总结
SUMMARY_INPUT_MAX_CHARS = 6000    # 生成总结时最多喂给模型多少字
PROMPT_HISTORY_SLICE = (-24, -1)  # 传给 agent 的短期历史窗口
# 原来只有 3 条（-4,-1）。她因此看不到自己上一轮问过什么，
# 同一个问题隔几轮就又问一遍（"一起睡那件事"问了三次就是这么来的）。
# 历史在提示词的尾部（缓存边界之后），放宽不影响前缀缓存。
MEMORY_SCOPE_SHARED = "shared"    # 长期记忆范围：跨会话共享（她能一直记得你）
MEMORY_SCOPE_SESSION = "session"  # 长期记忆范围：只在本会话里回忆
TTS_ENABLED = True

# ---- 声音来源 ----
# minimax：云端（原来用的）
# local  ：本地 GPT-SoVITS（她自己的声音，需 XILIAN_VOICE_HOME / voice_env/ 那套环境）
# auto   ：优先本地，本地不可用就退回 minimax
TTS_PROVIDER = (env("XILIAN_TTS_PROVIDER", "auto") or "minimax").strip().lower()
TTS_LOCAL_PORT = int(env("XILIAN_TTS_PORT", "9880") or 9880)
TTS_LOCAL_SPEED = float(env("XILIAN_TTS_SPEED", "0.90") or 0.90)

# auto 模式下的分流阈值：不超过这个字数用本地（更像她），超过就用云端（稳定不限长）
TTS_LOCAL_MAX_CHARS = int(env("XILIAN_TTS_LOCAL_MAX_CHARS", "60") or 60)


def long_term_memory_enabled() -> bool:
    """是否启用「长期记忆」（向量库那套）。

    默认开启（桌面版本地使用）。
    云端/小程序部署建议关掉（环境变量 XILIAN_LONG_TERM_MEMORY=0）：
    这样就不需要向量数据库、不需要下载嵌入模型、也不怕容器重启丢记忆，
    短期记忆（当前会话的消息 + 阶段性总结）依然完好。
    """
    value = (env("XILIAN_LONG_TERM_MEMORY", "1") or "1").strip().lower()
    return value not in ("0", "false", "no", "off")


def static_lore_enabled() -> bool:
    """关掉长期记忆时，是否把浓缩版世界观固定注入（环境变量 XILIAN_STATIC_LORE=0 可关）。"""
    value = (env("XILIAN_STATIC_LORE", "1") or "1").strip().lower()
    return value not in ("0", "false", "no", "off")


def api_key() -> str | None:
    """按 base_url 选对应的 key：MiniMax 用 MINIMAX_API_KEY，其它用 OPENAI_API_KEY。"""
    url = (base_url() or "").lower()
    if "minimax" in url:
        return env("MINIMAX_API_KEY") or env("OPENAI_API_KEY")
    return env("OPENAI_API_KEY") or env("MINIMAX_API_KEY")


def base_url() -> str:
    return env("OPENAI_BASE_URL", DEFAULT_BASE_URL) or DEFAULT_BASE_URL


def api_proxy() -> str:
    """只给模型请求用的代理（比如 V2RayN 的 socks5://127.0.0.1:10808）。

    不设就直连；设了也不会影响搜索/语音那些国内接口。
    """
    return (env("OPENAI_PROXY", "") or "").strip()


def model_name() -> str:
    return env("MODEL", DEFAULT_MODEL) or DEFAULT_MODEL


def reply_model() -> str:
    """她开口说话用的模型（可以和内部判断用的不是同一个）。

    2026-12-12 加：deepseek-v4-pro 是推理模型，小 max_tokens 的调用会先把预算
    花在思考上、正文返回空（实测 max_tokens=20/80 都是空）。所以内部那些
    「判断一句 / 抽一条事实」的小调用留在 MODEL（flash），只有真正生成她的话
    的那两次调用走 XILIAN_REPLY_MODEL（默认跟 MODEL 一样，不设就不变）。
    """
    return env("XILIAN_REPLY_MODEL", model_name()) or model_name()


def weather_host() -> str:
    return (env("QWEATHER_API_HOST", DEFAULT_WEATHER_HOST) or DEFAULT_WEATHER_HOST).rstrip("/")


def is_cloud() -> bool:
    """是否运行在 Streamlit 云端（云端不落盘个人聊天记录）。"""
    try:
        cwd = str(Path.cwd()).replace("\\", "/").lower()
    except Exception:
        cwd = ""
    hostname = (env("HOSTNAME", "") or "").lower()
    return "mount/src" in cwd or "streamlit" in hostname


IS_CLOUD = is_cloud()

# 本进程的启动时刻：被 import 的模块会一直留在 sys.modules 里（Python 的 import 只执行一次），
# 而 Streamlit 的「自动重跑」只会重新执行 app.py、不会重新 import 这些模块。
# 拿它和源码文件的修改时间比一比，就能发现「改完代码没重启」的旧模块缓存。
PROCESS_START = time.time()


# --------------------------------------------------------------------------
# 日志
# --------------------------------------------------------------------------
def get_logger() -> logging.Logger:
    logger = logging.getLogger("xilian")
    if not getattr(logger, "_xilian_ready", False):
        try:
            if hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
        try:
            handler = logging.StreamHandler(sys.stdout)
            handler.setFormatter(
                logging.Formatter("[%(asctime)s] %(levelname)s %(message)s", "%H:%M:%S")
            )
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)
            logger.propagate = False
        except Exception:
            pass
        logger._xilian_ready = True  # type: ignore[attr-defined]
    return logger


# --------------------------------------------------------------------------
# 安全 JSON 读写
# --------------------------------------------------------------------------
def load_json(path, default):
    """读 JSON；坏了先试 .bak，再退默认（并把坏文件留档）。"""
    try:
        import json_store

        return json_store.load(path, default)
    except Exception as exc:  # 极端情况：别让读状态把整轮对话弄崩
        get_logger().warning("读取 %s 失败：%s", Path(path).name, exc)
        return default


def save_json(path, data) -> bool:
    """原子写入 JSON（先写临时文件再替换），避免写一半崩溃导致文件损坏。"""
    p = Path(path)
    tmp = None
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=p.name + ".", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
        return True
    except Exception as exc:
        get_logger().warning("写入 %s 失败：%s", p.name, exc)
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return False


def read_text(path, default: str = "") -> str:
    try:
        p = Path(path)
        if not p.is_file():
            return default
        return p.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        get_logger().warning("读取 %s 失败：%s", path, exc)
        return default
