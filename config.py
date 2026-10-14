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
from pathlib import Path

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

CHAT_HISTORY_FILE = BASE_DIR / "chat_history.json"   # 短期记忆（沿用旧文件与旧格式）
SUMMARY_FILE = BASE_DIR / "summaries.json"           # 旧的中期记忆文件：只读，不再写入
SUMMARY_LOG_FILE = BASE_DIR / "summaries_v2.json"    # 新的结构化中期记忆（追加写入）
MEMORY_STATE_FILE = BASE_DIR / "memory_state.json"   # 中期记忆水位线
TRACE_FILE = BASE_DIR / "trace.jsonl"                # 每轮对话的执行轨迹
CHROMA_DIR = BASE_DIR / "chroma_db"                  # 长期记忆（向量库）
DATA_DIR = BASE_DIR / "data"                         # read_file 工具只能读这里
STICKER_DIR = BASE_DIR / "stickers"
AUDIO_CACHE_DIR = BASE_DIR / "audio_cache"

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
PROMPT_HISTORY_SLICE = (-4, -1)   # 传给 agent 的短期历史窗口（保持原有行为）
TTS_ENABLED = True


def env(name: str, default: str | None = None) -> str | None:
    """读取环境变量；空字符串视为未设置。"""
    try:
        value = os.getenv(name)
    except Exception:
        value = None
    return value if value else default


def api_key() -> str | None:
    return env("OPENAI_API_KEY") or env("MINIMAX_API_KEY")


def base_url() -> str:
    return env("OPENAI_BASE_URL", DEFAULT_BASE_URL) or DEFAULT_BASE_URL


def model_name() -> str:
    return env("MODEL", DEFAULT_MODEL) or DEFAULT_MODEL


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
    """读 JSON；文件不存在或内容损坏时返回 default（绝不抛异常）。"""
    p = Path(path)
    try:
        if not p.is_file():
            return default
        with p.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        get_logger().warning("读取 %s 失败：%s", p.name, exc)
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
