"""语音播放：把文字变声音、在页面上播出来。

2026-11 从 app.py 搬出来；行为逐字未改。
"""
from __future__ import annotations

import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
if str(_p) not in _sys.path:
    _sys.path.insert(0, str(_p))
del _sys, _pathlib, _p

import hashlib
import os
import time
import requests
import streamlit as st
import config
from text_utils import strip_markdown_for_tts


def _audio_mime(data: bytes) -> str:
    """按文件头判断音频类型。

    本地声音（GPT-SoVITS）返回的是 WAV，云端 MiniMax 返回的是 MP3；
    如果一律写死 format="audio/mp3"，WAV 会播不出来（浏览器解不了）→ 静音。
    """
    if not data:
        return "audio/mpeg"
    if data[:4] == b"RIFF":
        return "audio/wav"
    if data[:3] == b"ID3" or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2") or data[:2] == b"\xff\xff":
        return "audio/mpeg"
    return "audio/mpeg"


def _play_voice_minimax(clean: str) -> bytes | None:
    """云端 MiniMax TTS（原来那套）。"""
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
        # 云端偶发 SSL EOF：重试一次再放弃
        last_error = None
        response = None
        for attempt in range(2):
            try:
                response = requests.post(url, json=payload, headers=headers, timeout=90)
                response.raise_for_status()
                break
            except Exception as exc:
                last_error = exc
                if attempt == 0:
                    time.sleep(1.5)
                    continue
                raise
        if response is None:
            raise last_error or RuntimeError("云端无响应")
        data = response.json()
        audio_hex = (data.get("data") or {}).get("audio")
        if not audio_hex:
            st.error("云端 TTS 没有返回音频呢，请稍后再试~")
            return None
        return bytes.fromhex(audio_hex)
    except Exception as exc:
        config.get_logger().warning("MiniMax TTS 语音生成失败：%s", exc)
        st.error(f"云端TTS报错: {exc}")
        return None


def play_voice(text: str, message_index: int = 0):
    """按 config.TTS_PROVIDER 决定用本地还是云端；本地失败自动退回云端。

    - local  : 只用本地（失败就没声音，但会在界面上说明）
    - auto   : 本地优先，失败退回云端
    - minimax: 只用云端（默认，和以前一样）
    """
    if not config.TTS_ENABLED:
        return None

    clean = strip_markdown_for_tts(text)  # 链接/暗号/markdown 都不念
    if not clean:
        return None

    cache = st.session_state.setdefault("tts_cache", {})
    # 缓存键带上"模型版本 + 磁盘缓存版本"：换了 v2→v2Pro 之后旧音频不能再复用
    try:
        import os as _os

        import tts_local as _tl_key

        _tag = str(_os.getenv("XILIAN_TTS_VERSION", "v2Pro")) + "|" + str(_tl_key.CACHE_VERSION)
    except Exception:
        _tag = "v2Pro|4"
    cache_key = hashlib.sha1((clean + "||" + _tag).encode("utf-8")).hexdigest()
    if cache_key in cache:
        return cache[cache_key]

    provider = getattr(config, "TTS_PROVIDER", "minimax")

    # auto 模式：只有"本地服务已经预热好、且句子不长"时才用本地；
    # 否则直接云端 —— 避免点一次等 100 秒（冷启动 78s + 合成 30s）
    if provider == "auto":
        limit = int(getattr(config, "TTS_LOCAL_MAX_CHARS", 120) or 120)
        local_ready = False
        try:
            import tts_local as _tl_check

            local_ready = _tl_check.is_up(timeout=0.6)
        except Exception:
            local_ready = False
        if len(clean) > limit:
            config.get_logger().info("语音 %d 字 > %d，走云端", len(clean), limit)
            provider = "minimax"
        elif not local_ready:
            config.get_logger().info("本地声音未就绪（未预热），这次走云端")
            provider = "minimax"

    if provider in ("local", "auto"):
        try:
            import tts_local

            audio = tts_local.synthesize(clean, speed=getattr(config, "TTS_LOCAL_SPEED", 1.0))
        except Exception as exc:
            config.get_logger().warning("本地 TTS 调用异常：%s", exc)
            audio = None
        if audio:
            cache[cache_key] = audio
            return audio
        if provider == "local":
            st.error("本地声音服务没起来（托盘里可以启动，或先切回云端声音）")
            return None
        config.get_logger().info("本地 TTS 不可用，退回云端")

    audio = _play_voice_minimax(clean)
    if audio:
        cache[cache_key] = audio
    return audio


