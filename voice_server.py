"""本地 TTS 服务（GPT-SoVITS v2），给昔涟提供"她的声音"。

跑在 GPT-SoVITS 的虚拟环境里（torch 在那边）：
    <venv>/Scripts/python.exe voice_server.py
    （<venv> 由 XILIAN_VOICE_HOME 或仓库内 voice_env/ 决定）

接口：
    GET  /health           → {"ok": true, "device": "cuda", "ref": "..."}
    POST /tts  {"text": "...", "speed": 1.0}  → audio/wav 二进制
    POST /warmup           → 预热（加载模型 + 跑一句短音频）

设计取舍：
- 模型**启动时加载一次**并常驻，避免每次请求都等 5 秒；
- 参考音频固定用 S1（「睡不着的时候，我会数天上的星星」，实测最像）；
- 单并发（一个 GPU），用锁保护，避免并发把显存打爆。
"""

from __future__ import annotations

import io
import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("is_g2pw", "false")     # g2pW 要 600MB 内存，先关

PROJECT = Path(__file__).resolve().parent

# 语音环境根目录：三级回退（XILIAN_VOICE_HOME → voice_env/ → 无则退出并提示）
sys.path.insert(0, str(PROJECT))   # 让自己能 import 到 config（纯 stdlib，安全）
from config import voice_home  # noqa: E402

GSV_ROOT = voice_home()
if GSV_ROOT is None:
    print(
        "没找到语音环境。设置 XILIAN_VOICE_HOME 指向 GPT-SoVITS 目录，"
        "或把环境放在仓库内 voice_env/。"
    )
    sys.exit(2)
SHIMS = PROJECT / "voice_tools" / "shims"

sys.path.insert(0, str(SHIMS))
sys.path.insert(0, str(GSV_ROOT))
sys.path.insert(0, str(GSV_ROOT / "GPT_SoVITS"))
CALLER_CWD = Path.cwd()

import numpy as np                      # noqa: E402
import soundfile as sf                  # noqa: E402
import torch                            # noqa: E402
import torchaudio                       # noqa: E402
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import Response  # noqa: E402
from pydantic import BaseModel           # noqa: E402

# 参考音频：S1 实测最像
REF_AUDIO = PROJECT / "voice_ref" / "ref_s1.wav"
REF_TEXT = "睡不着的时候，我会数天上的星星"
if not REF_AUDIO.is_file():
    fallback = PROJECT / "voice_ref" / "ref_sweep" / "S1_睡不着数星星.wav"
    if fallback.is_file():
        REF_AUDIO.parent.mkdir(parents=True, exist_ok=True)
        REF_AUDIO.write_bytes(fallback.read_bytes())


def _patch_torchaudio() -> None:
    """新版 torchaudio.load 依赖 torchcodec，换成 soundfile。"""
    def _load(path, **kwargs):
        data, sr = sf.read(str(path), always_2d=True)
        return torch.from_numpy(data.T.astype(np.float32)), sr

    torchaudio.load = _load


_patch_torchaudio()
os.chdir(GSV_ROOT)

app = FastAPI(title="Xilian Local TTS")

_lock = threading.Lock()
_tts = None
_device = "cpu"
_load_error = ""
_last_use = time.time()

# 闲置多久自动退出（秒）。0 = 不退出。
# 为什么要有：模型常驻约占 2.4GB 内存 + 1.5GB 显存；
# 聊完不用时自动释放，下次点播放会由客户端自动再拉起（首次约 5~10 秒）。
IDLE_EXIT_SEC = int(os.environ.get("XILIAN_TTS_IDLE_EXIT", "1200") or 480)


def _free_memory_gb() -> float | None:
    try:
        import psutil

        return psutil.virtual_memory().available / 1024 ** 3
    except Exception:
        return None


def _idle_watchdog() -> None:
    """闲置太久、或者系统内存紧张时，主动退出，把 2.4GB 还回去。"""
    while True:
        time.sleep(20)
        if IDLE_EXIT_SEC > 0:
            idle = time.time() - _last_use
            if idle >= IDLE_EXIT_SEC:
                print(f"[tts] 闲置 {idle / 60:.0f} 分钟，退出以释放内存", flush=True)
                os._exit(0)
        # 内存告急：闲置 3 分钟以上就退（避免把整机拖垮，Streamlit 被挤死过一次）
        try:
            free_gb = _free_memory_gb()
            if free_gb is not None and free_gb < 1.2 and (time.time() - _last_use) > 180:
                print(f"[tts] 系统内存仅剩 {free_gb:.1f}GB，退出以释放", flush=True)
                os._exit(0)
        except Exception:
            pass


def _build():
    global _tts, _device, _load_error
    use_cuda = torch.cuda.is_available()
    _device = "cuda" if use_cuda else "cpu"
    # 版本可由环境变量切换（默认 v2，不动现有行为）；v2Pro/v3/v4/v5 见 GPT_SoVITS/TTS_infer_pack/TTS.py 的 presets
    # 2026-10-23 起默认 v2Pro（A/B 试听：细节更清楚、合成更快）；要退回 v2 就设 XILIAN_TTS_VERSION=v2
    _ver = (os.getenv("XILIAN_TTS_VERSION") or "v2Pro").strip()
    _presets = {
        "v2": (
            "v2",
            "GPT_SoVITS/pretrained_models/gsv-v2final-pretrained/s1bert25hz-5kh-longer-epoch=12-step=369668.ckpt",
            "GPT_SoVITS/pretrained_models/gsv-v2final-pretrained/s2G2333k.pth",
        ),
        "v2Pro": (
            "v2Pro",
            "GPT_SoVITS/pretrained_models/s1v3.ckpt",
            "GPT_SoVITS/pretrained_models/v2Pro/s2Gv2Pro.pth",
        ),
        "v4": (
            "v4",
            "GPT_SoVITS/pretrained_models/s1v3.ckpt",
            "GPT_SoVITS/pretrained_models/gsv-v4-pretrained/s2Gv4.pth",
        ),
    }
    _v, _t2s, _vits = _presets.get(_ver, _presets["v2"])
    cfg = {
        "device": _device,
        "is_half": use_cuda,
        "version": _v,
        "t2s_weights_path": _t2s,
        "vits_weights_path": _vits,
        "cnhuhbert_base_path": "GPT_SoVITS/pretrained_models/chinese-hubert-base",
        "bert_base_path": "GPT_SoVITS/pretrained_models/chinese-roberta-wwm-ext-large",
    }
    t0 = time.time()
    try:
        from GPT_SoVITS.TTS_infer_pack.TTS import TTS, TTS_Config

        _tts = TTS(TTS_Config({"custom": cfg}))
        print(f"[tts] 模型加载完成 {time.time() - t0:.1f}s device={_device}", flush=True)
    except Exception as exc:
        _load_error = f"{type(exc).__name__}: {exc}"
        print(f"[tts] 模型加载失败: {_load_error}", flush=True)


class TTSRequest(BaseModel):
    text: str
    speed: float = 1.0
    seed: int = 42
    # 下面几个是调参用的可选项，不传就用默认值（给对照实验用）
    split: str = ""            # cut0 / cut1 / cut2 / cut3 / cut5
    ref_audio: str = ""      # 可选：换参考音频
    ref_text: str = ""       # 可选：参考音频文本
    repetition_penalty: float = 0.0
    top_k: int = 0
    temperature: float = 0.0


def _synth(text: str, speed: float = 1.0, seed: int = 42, split: str = "", rp: float = 0.0, top_k: int = 0, temperature: float = 0.0, ref_audio: str = "", ref_text: str = "") -> tuple[bytes, float]:
    if _tts is None:
        raise RuntimeError(_load_error or "模型还没加载好")
    # 预处理：空格/换行 → 逗号；没有句末标点就补一个（否则整段连着合成容易退化）
    import re as _re

    text = _re.sub(r"\\s+", "，", text).strip("，, ")
    if text and text[-1] not in "。！？!?；;":
        text += "。"

    # 分句方式：有句号→按句号(cut3)；没有句号的长句→按标点细切(cut5)，避免一次塞太长
    if split:
        split_method = split
    elif "。" in text[:-1] or len(text) <= 20:
        split_method = "cut3"
    else:
        split_method = "cut5"

    inputs = {
        "text": text,
        "text_lang": "zh",
        "ref_audio_path": (str(Path(ref_audio).resolve()) if ref_audio else str(REF_AUDIO.resolve())),
        "prompt_text": (ref_text or REF_TEXT),
        "prompt_lang": "zh",
        "top_k": top_k if top_k > 0 else 15,
        "top_p": 1.0,
        "temperature": temperature if temperature > 0 else 1.0,
        # 短句整段合成（cut0）最连贯；长句按句号切（cut3）避免一次塞太多。
        # 原来用 cut5（按逗号也切）→ 切太碎，句间有拼接感。
        "text_split_method": split_method,
        "batch_size": 1,
        "speed_factor": max(0.6, min(1.6, float(speed or 1.0))),
        "seed": seed,
        "parallel_infer": True,
        "repetition_penalty": rp if rp > 0 else 1.35,
    }
    with _lock:
        chunks, sr_out = [], None
        for sr, chunk in _tts.run(inputs):
            sr_out = sr
            chunks.append(chunk)
    if not chunks:
        raise RuntimeError("没有合成出音频")

    # 逐句检查：某个分句整段静音/过短时，合并后的总峰值是正常的，检查不出来。
    # 实测「三行文本」里就有一句被吞掉 → 所以这里逐块验证，坏的块单独重合成。
    sr_out = sr_out or 32000
    fixed = 0
    for i, chunk in enumerate(chunks):
        seg_dur = len(chunk) / sr_out
        seg_peak = float(np.max(np.abs(chunk))) if len(chunk) else 0.0
        if seg_peak >= 0.02 and seg_dur >= 0.35:
            continue
        print(f"[tts] 第 {i + 1} 段异常（{seg_dur:.2f}s 峰值 {seg_peak:.3f}），单独重合成", flush=True)
        retry_inputs = dict(inputs)
        retry_inputs["text_split_method"] = "cut0"
        # 用同样的分句方式再跑一次，取第一段有效结果替换
        with _lock:
            for sr, again in _tts.run(retry_inputs):
                if len(again) / sr >= 0.35 and float(np.max(np.abs(again))) >= 0.02:
                    chunks[i] = again
                    fixed += 1
                    break
    if fixed:
        print(f"[tts] 修复了 {fixed} 个异常分句", flush=True)

    audio = np.concatenate(chunks) if len(chunks) > 1 else chunks[0]

    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if peak < 0.02:
        # 合成出静音：换更细的分句方式重试一次
        print("[tts] 输出静音，改用 cut5 重试", flush=True)
        inputs["text_split_method"] = "cut5"
        chunks, sr_out = [], None
        with _lock:
            for sr, chunk in _tts.run(inputs):
                sr_out = sr
                chunks.append(chunk)
        if chunks:
            audio = np.concatenate(chunks) if len(chunks) > 1 else chunks[0]
            peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if peak < 0.02:
        raise RuntimeError(f"合成结果是静音（{len(audio) / (sr_out or 32000):.1f}s）")

    # 丢字检测：中文正常语速约 4~6 字/秒；如果快到 8 字/秒以上，多半是吞字了。
    # 实测 0.95 语速会把「好呀歇着吧…」吞掉一段，所以这里按"每字至少 0.12 秒"兜底。
    spoken = [c for c in text if c not in "，。！？、；： 「」『』\n\t "]
    dur_actual = len(audio) / (sr_out or 32000)
    min_expected = len(spoken) * 0.12 * float(inputs["speed_factor"])
    if dur_actual < min_expected:
        print(f"[tts] 疑似丢字（{len(spoken)}字→{dur_actual:.1f}s，期望≥{min_expected:.1f}s），改用 cut5 重试", flush=True)
        inputs["text_split_method"] = "cut5"
        inputs["speed_factor"] = 1.0
        chunks, sr_out = [], None
        with _lock:
            for sr, chunk in _tts.run(inputs):
                sr_out = sr
                chunks.append(chunk)
        if chunks:
            audio = np.concatenate(chunks) if len(chunks) > 1 else chunks[0]
            dur_actual = len(audio) / (sr_out or 32000)
            print(f"[tts] 重试后 {dur_actual:.1f}s", flush=True)
            if dur_actual < min_expected:
                raise RuntimeError(f"合成时长异常（{dur_actual:.1f}s < {min_expected:.1f}s），可能丢字")
    buffer = io.BytesIO()
    sf.write(buffer, audio, sr_out, format="WAV", subtype="PCM_16")
    return buffer.getvalue(), len(audio) / sr_out


@app.get("/health")
def health():
    return {
        "ok": _tts is not None,
        "device": _device,
        "ref": REF_AUDIO.name,
        "load_error": _load_error,
    }


@app.post("/warmup")
def warmup():
    try:
        _synth("嗯。", speed=1.0)
        return {"ok": True}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/tts")
def tts(request: TTSRequest):
    global _last_use
    _last_use = time.time()
    text = (request.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="text 不能为空")
    if len(text) > 300:
        text = text[:300]
    t0 = time.time()
    try:
        audio, dur = _synth(text, request.speed, request.seed, request.split, request.repetition_penalty, request.top_k, request.temperature, request.ref_audio, request.ref_text)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    print(f"[tts] {len(text)}字 → {dur:.1f}s 音频 | {time.time() - t0:.1f}s", flush=True)
    return Response(content=audio, media_type="audio/wav")


@app.on_event("startup")
def _startup():
    threading.Thread(target=_build, daemon=True).start()
    threading.Thread(target=_idle_watchdog, daemon=True).start()


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("XILIAN_TTS_PORT", "9880"))
    print(f"[tts] 启动服务 127.0.0.1:{port}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
