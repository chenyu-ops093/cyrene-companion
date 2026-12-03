"""本地 TTS 客户端：程序里调她自己的声音。

用法（在 app.py / api 里）：
    from tts_local import synthesize
    audio = synthesize("今天也辛苦了", speed=1.0)   # bytes(wav) 或 None

- 服务没开时**自动拉起**（首次约 6 秒，之后常驻）
- 失败一律返回 None，让调用方回退到 MiniMax，绝不把聊天卡死
- 同一句话有磁盘缓存，重复播放/重开不重复合成
"""

from __future__ import annotations

import hashlib

from winhide import quiet as _quiet_kwargs
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import config

_logger = config.get_logger()

BASE_URL = f"http://127.0.0.1:{config.TTS_LOCAL_PORT}"
CACHE_DIR = config.BASE_DIR / "tts_local_cache"
_start_lock = threading.Lock()
_last_start_try = 0.0
START_COOLDOWN = 60          # 拉不起来就别一直重试，冷却 60 秒
START_WAIT = 150             # 等模型加载最多这么久（首次冷启动实测约 55 秒）

# 这些符号模型发不出音：句中出现会被当成"停顿"，插一段静音，
# 后半句被迫赶着说完 —— 听感就是"碰到音符后突然加速"（实测多出 0.7s 停顿）。
# 所以送进模型前统一清理；省略号换逗号（语义上本来就是小停顿）。
_DECOR_RE = re.compile(r"[♪♬♩♫♡♥✧✨★☆※～~〜]")
_ELLIPSIS_RE = re.compile(r"[…⋯]|\.{2,}")
_DUP_PUNCT_RE = re.compile(r"([，,、；;：:])\s*(?=[，,、；;：:])")
_SPACE_RE = re.compile(r"\s+")


def sanitize_for_tts(text: str) -> str:
    """清理不适合朗读的符号（只影响送进 TTS 的文本，会话里原话不动）。"""
    if not text:
        return ""
    # 换行 → 句号：每一行都当成完整一句（否则整串没标点，模型容易吞话）
    t = re.sub(r"\n\s*\n+", "。", text)
    t = re.sub(r"\n", "。", t)
    t = _ELLIPSIS_RE.sub("，", t)     # …… / ... → ，
    t = _DECOR_RE.sub("", t)             # ♪ ~ 等装饰符号 → 删
    # 空格 → 逗号：中文句子之间的空格其实是停顿，直接删会黏成一句导致吞字
    t = re.sub(r"\s+", "，", t)
    t = _DUP_PUNCT_RE.sub("", t)
    t = re.sub(r"[，,]{2,}", "，", t)
    t = re.sub(r"([，,、；;：:])\s*([。！？!?])", r"\2", t)
    t = _SPACE_RE.sub(" ", t)
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", t)  # 中文之间的空格去掉
    t = t.strip(" ，,、；;：:")
    return t or text.strip()


# 合成参数一变（分句方式/参考音频等），就要作废旧缓存 —— 改这两行的事情
CACHE_VERSION = 4
# ---------------- 语气路由 ----------------
_EMO_DIR = Path(__file__).resolve().parent / "voice_ref" / "emo"
_PROMPTS_FILE = _EMO_DIR / "prompts.json"
_REFS: dict[str, tuple[str, str, float]] = {}


def _load_refs() -> dict[str, tuple[str, str, float]]:
    """{档位: (音频路径, 提示文本, 语速系数)}"""
    global _REFS
    if _REFS:
        return _REFS
    import json as _json

    prompts = {}
    try:
        if _PROMPTS_FILE.is_file():
            prompts = _json.loads(_PROMPTS_FILE.read_text(encoding="utf-8"))
    except Exception:
        prompts = {}

    def pick(name: str) -> tuple[str, str]:
        path = _EMO_DIR / f"{name}.wav"
        text = prompts.get(f"{name}.wav") or ""
        return (str(path) if path.is_file() else "", text)

    soft_path, soft_text = pick("soft_1")
    bright_path, bright_text = pick("bright_1")
    calm_path, calm_text = pick("calm_1")

    _REFS = {
        "soft": (soft_path, soft_text, 0.96),
        "bright": (bright_path, bright_text, 1.04),
        "calm": (calm_path, calm_text, 1.0),
    }
    return _REFS


_SOFT_WORDS = ("难过", "累", "哭", "害怕", "睡不着", "失眠", "疼", "焦虑", "失败", "对不起", "抱歉")
_BRIGHT_WORDS = ("太好了", "好消息", "成功", "通过", "赢了", "开心", "哈哈", "好耶")


def pick_style(text: str = "") -> tuple[str, str, str, float]:
    """返回 (档位, 参考音路径, 提示文本, 语速系数)。"""
    import datetime as _dt

    refs = _load_refs()
    hour = _dt.datetime.now().hour
    t = text or ""

    level = "calm"
    if any(w in t for w in _SOFT_WORDS) or hour >= 23 or hour < 7:
        level = "soft"
    elif "♪" in t or "！" in t or "!" in t or any(w in t for w in _BRIGHT_WORDS):
        level = "bright"

    # 2026-10-23 伙伴试听：bright_1 那段不好听 → 不再用它，改用 calm 参考音 + 轻微提速
    if level == "bright":
        level_ref, speed_boost = "calm", 1.03
    else:
        level_ref, speed_boost = level, 1.0

    path, prompt, factor = refs.get(level_ref) or ("", "", 1.0)
    if not path:                      # 缺文件就退回默认
        return ("calm", "", "", 1.0)
    return (level, path, prompt, factor * speed_boost)


def _cache_tag(text: str) -> str:
    level, path, prompt, factor = pick_style(text)
    return f"{level}:{Path(path).name if path else 'default'}"



def _cache_path(text: str, speed: float) -> Path:
    key = hashlib.sha1(f"v{CACHE_VERSION}|{text}|{speed:.2f}|{_cache_tag(text)}".encode("utf-8")).hexdigest()[:24]
    return CACHE_DIR / f"{key}.wav"


def is_up(timeout: float = 1.5) -> bool:
    try:
        import requests

        resp = requests.get(f"{BASE_URL}/health", timeout=timeout)
        return resp.status_code == 200 and bool(resp.json().get("ok"))
    except Exception:
        return False


def ensure_started() -> bool:
    """确保服务在跑；需要时拉起进程并等它就绪。"""
    global _last_start_try
    if is_up():
        return True
    with _start_lock:
        if is_up():
            return True
        if time.time() - _last_start_try < START_COOLDOWN:
            return False
        _last_start_try = time.time()

        starter = config.BASE_DIR / "launcher" / "start_voice.pyw"
        if not starter.is_file():
            # 离线版/最小版里没有 launcher/：这是正常情况，别在控制台吓人
            _logger.debug("没有本地语音启动器：%s", starter)
            return False
        try:
            subprocess.Popen(
                [sys.executable.replace("python.exe", "pythonw.exe"), str(starter)],
                creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
            )
        except Exception as exc:
            _logger.warning("拉起本地 TTS 失败：%s", exc)
            return False

        deadline = time.time() + START_WAIT
        tick = 0
        while time.time() < deadline:
            if is_up():
                _logger.info("本地 TTS 已就绪")
                # 刚起来：让页面下一次重跑立刻看到"已就绪"（平时 state 是缓存 8 秒的）
                _INFO_CACHE["ts"] = 0.0
                return True
            tick += 1
            if tick % 10 == 0:
                _logger.info("本地 TTS 还在加载中…（已等 %d 秒）", int(tick * 1.5))
            time.sleep(1.5)
        _logger.warning("本地 TTS 启动超时")
        return False


# ---------------- 逐句合成（根治"只读一半"） ----------------
# 原因：整段丢给模型时，它偶尔只念前半句就收尾；合并后的总时长看起来正常，
# 检查不出来。改成：先按句切，一句一次合成，每句都验证时长/音量，
# 任何一句不合格就整体回退云端 —— 宁可没声音，也不播半句。
_SENT_END = "。！？；!?;"


def split_sentences(text: str, max_len: int = 26) -> list[str]:
    """把文本切成适合单次合成的小句（尽量不拆开一个短句）。"""
    raw, buf = [], ""
    for ch in text or "":
        buf += ch
        if ch in _SENT_END:
            raw.append(buf)
            buf = ""
    if buf.strip():
        raw.append(buf)

    out: list[str] = []
    for piece in raw:
        piece = piece.strip()
        while len(piece) > max_len:
            cut = max(piece.rfind("，", 0, max_len), piece.rfind(",", 0, max_len))
            if cut < 4:
                cut = max_len - 1
            out.append(piece[: cut + 1].strip())
            piece = piece[cut + 1 :].strip()
        if piece:
            out.append(piece)
    return [x for x in out if x]


def _synth_segment_once(seg: str, speed: float, seed: int) -> tuple["object", int] | None:
    _style = pick_style(seg)
    """合成一句，返回 (numpy 数组, 采样率)；不合格返回 None。"""
    import io as _io

    import numpy as _np
    import requests
    import soundfile as _sf

    try:
        resp = requests.post(
            f"{BASE_URL}/tts",
            json={
            "text": seg,
            "speed": speed * _style[3],
            "split": "cut0",
            "seed": seed,
            **({"ref_audio": _style[1], "ref_text": _style[2]} if _style[1] else {}),
        },
            timeout=180,
        )
        if resp.status_code != 200 or len(resp.content) < 1000:
            _logger.warning("分句合成失败 %s：%s", resp.status_code, resp.text[:120])
            return None
        data, sr = _sf.read(_io.BytesIO(resp.content), always_2d=False, dtype="float32")
        if data is None or len(data) == 0:
            return None
        spoken = [c for c in seg if c not in "，。！？、；： 「」『』"]
        # 实测约 0.22 秒/字 @speed=1.0；取 0.6 倍做下限——
        # 只念了一半时会明显短于这个数（这正是要抓的）
        need = len(spoken) * 0.132 / max(0.6, float(speed))
        dur = len(data) / float(sr or 32000)
        peak = float(_np.max(_np.abs(data)))
        if peak < 0.02 or dur < max(0.28, need):
            _logger.warning("分句异常：%s 字→%.2fs（期望≥%.2fs）峰值 %.3f", len(spoken), dur, need, peak)
            return None
        return data, int(sr or 32000)
    except Exception as exc:
        _logger.warning("分句合成异常：%s", exc)
        return None


def _synth_segment(seg: str, speed: float) -> tuple["object", int] | None:
    """合成一句；第一次不合格就换个种子再试一次。"""
    import random

    for attempt in range(2):
        got = _synth_segment_once(seg, speed, random.randint(0, 2**31 - 1))
        if got is not None:
            return got
    return None


def synthesize_by_sentences(cleaned: str, speed: float) -> bytes | None:
    """一句一句合成再拼起来；中途任何一句不行就返回 None（调用方回退云端）。"""
    import io as _io

    import numpy as _np
    import soundfile as _sf

    segs = split_sentences(cleaned)
    if not segs:
        return None
    pieces, sr = [], 32000
    for seg in segs:
        got = _synth_segment(seg, speed)
        if got is None:
            return None
        data, sr = got
        pieces.append(data)
        pieces.append(_np.zeros(int(sr * 0.10), dtype=data.dtype))  # 句间 100ms 呼吸
    if not pieces:
        return None
    merged = _np.concatenate(pieces)
    buffer = _io.BytesIO()
    _sf.write(buffer, merged, sr, format="WAV", subtype="PCM_16")
    return buffer.getvalue()


def synthesize(text: str, speed: float = 1.0, use_cache: bool = True) -> bytes | None:
    """合成一句话，返回 wav 字节；任何失败都返回 None（调用方回退）。

    送进模型前会先清理 ♪ ~ … 这类"发不出音"的符号（见 sanitize_for_tts），
    否则它们会被当成停顿，导致后半句语速变快。
    """
    text = (text or "").strip()
    if not text:
        return None
    cleaned = sanitize_for_tts(text)
    if len(cleaned) > 300:
        cleaned = cleaned[:300]
    if not cleaned.strip():
        return None

    cached = _cache_path(cleaned, speed)
    if use_cache and cached.is_file():
        try:
            return cached.read_bytes()
        except Exception:
            pass

    if not ensure_started():
        return None

    try:
        # 长一点的句子走"逐句合成"：每句都验证，任何一句不合格就整句回退（绝不播半句）
        if len(cleaned) > 22 and (cleaned.count("。") + cleaned.count("！") + cleaned.count("？") + cleaned.count("；")) >= 1:
            audio = synthesize_by_sentences(cleaned, speed)
            if not audio:
                _logger.warning("逐句合成有段落不合格，整句回退云端：%s", cleaned[:24])
                return None
            try:
                CACHE_DIR.mkdir(parents=True, exist_ok=True)
                cached.write_bytes(audio)
            except Exception:
                pass
            return audio

        import requests

        _style = pick_style(cleaned)
        resp = requests.post(
            f"{BASE_URL}/tts",
            json={
                "text": cleaned,
                "speed": speed * _style[3],
                **({"ref_audio": _style[1], "ref_text": _style[2]} if _style[1] else {}),
            },
            timeout=180,
        )
        if resp.status_code != 200:
            _logger.warning("本地 TTS 返回 %s：%s", resp.status_code, resp.text[:200])
            return None
        audio = resp.content
        if not audio or len(audio) < 1000:
            return None
        # 时长校验：没有句号的句子最容易"只念一半"，按字数反推下限
        try:
            import io as _io

            import numpy as _np
            import soundfile as _sf

            _data, _sr = _sf.read(_io.BytesIO(audio), always_2d=False, dtype="float32")
            if _data is not None and len(_data):
                _spoken = [c for c in cleaned if c not in "，。！？、；： 「」『』"]
                _need = len(_spoken) * 0.132 / max(0.6, float(speed))
                _dur = len(_data) / float(_sr or 32000)
                if _dur < _need:
                    _logger.warning(
                        "本地音频偏短（%d字→%.1fs，期望≥%.1fs），改逐句重来", len(_spoken), _dur, _need
                    )
                    retry_audio = synthesize_by_sentences(cleaned, speed)
                    if retry_audio:
                        try:
                            CACHE_DIR.mkdir(parents=True, exist_ok=True)
                            cached.write_bytes(retry_audio)
                        except Exception:
                            pass
                        return retry_audio
                    return None
        except Exception:
            pass
        # 静音检测：模型偶尔会输出全零音频（尤其没句号的长句）→ 别让用户听到"没声音"
        try:
            import io as _io

            import numpy as _np
            import soundfile as _sf

            data, _sr = _sf.read(_io.BytesIO(audio), always_2d=True)
            if len(data) and float(_np.max(_np.abs(data))) < 0.02:
                _logger.warning("本地 TTS 输出静音（%d 字节），回退云端", len(audio))
                return None
        except Exception:
            pass
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            cached.write_bytes(audio)
        except Exception:
            pass
        return audio
    except Exception as exc:
        _logger.warning("本地 TTS 请求失败：%s", exc)
        return None


_INFO_CACHE: dict = {"ts": 0.0, "data": None}


def info(ttl: float = 8.0, force: bool = False) -> dict:
    """给 UI 看的状态。

    这个函数会被页面在**每次重跑**时调用（Streamlit 里点任何一个控件都会重跑整页）。
    而服务没起来时 requests 会一直等到超时 —— 1.5 秒 × 每次交互 = 页面一直发卡。
    所以：状态缓存 ttl 秒（默认 8 秒），单次探测只等 0.6 秒。
    真正要立刻看最新状态的地方（比如「启动声音」之后）传 force=True。
    """
    now = time.time()
    cached = _INFO_CACHE.get("data")
    if not force and cached and (now - float(_INFO_CACHE.get("ts") or 0.0)) < ttl:
        return dict(cached)
    try:
        import requests

        resp = requests.get(f"{BASE_URL}/health", timeout=0.6)
        data = resp.json()
        data["url"] = BASE_URL
    except Exception as exc:
        data = {"ok": False, "url": BASE_URL, "error": str(exc)[:100]}
    _INFO_CACHE["ts"] = now
    _INFO_CACHE["data"] = dict(data)
    return dict(data)
