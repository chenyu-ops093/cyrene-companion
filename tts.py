"""MiniMax 语音合成（无 Streamlit 依赖）。

桌面版 app.py 里也有一份同样的调用逻辑（那边要配合 st.audio 与按钮），
这里抽出来给后端 API 用：返回 mp3 字节，由调用方决定落盘还是直接回传。
"""

from __future__ import annotations

import os

import requests

import config
from text_utils import strip_markdown_for_tts

API_URL = "https://api.minimaxi.com/v1/t2a_v2"


def synthesize(text: str, timeout: int = 60) -> bytes | None:
    """把文字转成 mp3 字节；没有 key、文本为空或接口失败时返回 None。"""
    clean = strip_markdown_for_tts(text)
    if not clean:
        return None

    api_key = os.getenv("MINIMAX_API_KEY")
    if not api_key:
        config.get_logger().warning("TTS 跳过：没有配置 MINIMAX_API_KEY")
        return None

    voice_id = os.getenv("MINIMAX_VOICE_ID", "XilianVoice01")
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
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    try:
        response = requests.post(API_URL, json=payload, headers=headers, timeout=timeout)
        response.raise_for_status()
        audio_hex = (response.json().get("data") or {}).get("audio")
        if not audio_hex:
            config.get_logger().warning("TTS 返回里没有音频数据")
            return None
        return bytes.fromhex(audio_hex)
    except Exception as exc:
        config.get_logger().warning("TTS 生成失败：%s", exc)
        return None
