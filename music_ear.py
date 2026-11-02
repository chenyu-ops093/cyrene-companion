"""让她「摸」到音乐：把音频算成情绪描述（她听不见，但她能推断）。

只用 av + numpy（本机已有），不装新东西。

输出
    analysis(path) -> {
        "ok": True,
        "seconds": 213.4, "bpm": 72,
        "key": "A 小调", "mode": "minor",
        "brightness": "偏暗", "dynamics": "起伏克制",
        "density": "疏", "trend": "先扬后落",
        "describe": "小调、慢速、偏暗、节奏疏、起伏克制 → 像独处时的想念",
        "text": "（给模型的短描述，约 80 字）"
    }
    describe_for_prompt(path) -> str   给提示词用的一句话
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

CACHE = Path(__file__).resolve().parent / "music_cache"
SR = 22050
MAX_SECONDS = 180.0   # 只分析前 3 分钟，够判断情绪

# 大调/小调的模板（Krumhansl 音级轮廓）
_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
_NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def _decode(path: Path) -> tuple[np.ndarray, int]:
    """解码成单声道 float32（用 av；mp3/m4a/flac/wav 都行）。"""
    import av

    container = av.open(str(path))
    stream = next(s for s in container.streams if s.type == "audio")
    resampler = av.AudioResampler(format="flt", layout="mono", rate=SR)
    chunks: list[np.ndarray] = []
    limit = int(SR * MAX_SECONDS)
    total = 0
    for frame in container.decode(stream):
        for out in resampler.resample(frame):
            arr = out.to_ndarray()
            arr = arr.reshape(-1).astype(np.float32)
            chunks.append(arr)
            total += arr.size
            if total >= limit:
                break
        if total >= limit:
            break
    container.close()
    if not chunks:
        return np.zeros(1, dtype=np.float32), SR
    y = np.concatenate(chunks)[:limit]
    peak = float(np.max(np.abs(y)) or 1.0)
    if peak > 1.0:
        y = y / peak
    return y, SR


def _frames(y: np.ndarray, size: int = 2048, hop: int = 1024) -> np.ndarray:
    if y.size < size:
        y = np.pad(y, (0, size - y.size))
    n = 1 + (y.size - size) // hop
    idx = np.arange(size)[None, :] + hop * np.arange(n)[:, None]
    return y[idx]


def _chroma_and_centroid(frames: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray]:
    win = np.hanning(frames.shape[1])
    spec = np.abs(np.fft.rfft(frames * win, axis=1))
    freqs = np.fft.rfftfreq(frames.shape[1], 1.0 / sr)
    # 只取有音高的范围
    mask = (freqs > 55) & (freqs < 2000)
    spec_h = spec[:, mask]
    freqs_h = freqs[mask]
    # 谱心
    denom = np.sum(spec_h, axis=1) + 1e-9
    centroid = np.sum(spec_h * freqs_h[None, :], axis=1) / denom
    # 音级
    pc = np.mod(np.round(12 * np.log2(freqs_h / 440.0) + 69), 12).astype(int)
    chroma = np.zeros(12)
    for i in range(12):
        chroma[i] = float(np.sum(spec_h[:, pc == i]))
    if chroma.sum() > 0:
        chroma = chroma / chroma.sum()
    return chroma, centroid


def _estimate_bpm(y: np.ndarray, sr: int) -> float:
    """用 onset 包络的频谱峰估 BPM（比自相关稳）；估不出就返回 0。"""
    try:
        frames = _frames(y)
        spec = np.abs(np.fft.rfft(frames * np.hanning(frames.shape[1]), axis=1))
        flux = np.maximum(0, np.diff(spec, axis=0)).sum(axis=1)
        flux = flux - flux.mean()
        if flux.size < 32 or np.allclose(flux, 0):
            return 0.0
        F = np.fft.rfft(flux * np.hanning(flux.size))
        freqs = np.fft.rfftfreq(flux.size, d=1024 / sr)
        band = (freqs > 0.4) & (freqs < 3.2)
        if not band.any():
            return 0.0
        i = int(np.argmax(np.abs(F)[band]))
        bpm = float(freqs[band][i] * 60.0)
        # 折叠到 50~160 之间，避免倍频
        while bpm > 160:
            bpm /= 2
        while 0 < bpm < 50:
            bpm *= 2
        return round(bpm, 0)
    except Exception:
        return 0.0


def _key(chroma: np.ndarray) -> tuple[str, str, float]:
    if chroma.sum() <= 0:
        return "", "unknown", 0.0
    best = (-2.0, "C", "major")
    for root in range(12):
        rotated = np.roll(chroma, -root)
        for mode, profile, tag in (("major", _MAJOR, "major"), ("minor", _MINOR, "minor")):
            corr = float(np.corrcoef(rotated, profile)[0, 1])
            if corr > best[0]:
                best = (corr, _NOTE_NAMES[root], tag)
    corr, note, mode = best
    return f"{note} {'大调' if mode == 'major' else '小调'}", mode, corr


def _labels(bpm: float, mode: str, centroid: float, crest: float, density: float) -> dict:
    if bpm <= 0:
        tempo = "无明显节拍"
    elif bpm < 70:
        tempo = "很慢"
    elif bpm < 95:
        tempo = "慢"
    elif bpm < 120:
        tempo = "中等"
    elif bpm < 150:
        tempo = "偏快"
    else:
        tempo = "很快"

    bright = "很暗" if centroid < 600 else "偏暗" if centroid < 1100 else "明亮" if centroid < 2000 else "很亮"
    dyn = "几乎没有起伏" if crest < 3 else "起伏克制" if crest < 6 else "起伏明显" if crest < 10 else "起伏很大"
    dens = "很疏" if density < 1.2 else "疏" if density < 2.5 else "适中" if density < 4.5 else "密集"
    return {"tempo": tempo, "brightness": bright, "dynamics": dyn, "density": dens}


def _trend(rms: np.ndarray) -> str:
    if rms.size < 8:
        return "平稳"
    third = rms.size // 3
    a, b, c = rms[:third].mean(), rms[third:2 * third].mean(), rms[2 * third:].mean()
    if b > a * 1.25 and c < b * 0.85:
        return "先扬后落"
    if c > a * 1.3:
        return "一点点推上去"
    if c < a * 0.75:
        return "慢慢淡下去"
    return "平稳"


def _mood(labels: dict, mode: str, trend: str) -> str:
    """把几个维度拼成一句"像什么"。"""
    slow = labels["tempo"] in ("很慢", "慢")
    dark = labels["brightness"] in ("很暗", "偏暗")
    bright = labels["brightness"] in ("明亮", "很亮")
    dense = labels["density"] in ("密集", "适中")
    minor = mode == "minor"

    if minor and slow and dark:
        return "像一个人守着灯，想起很远的事"
    if minor and slow:
        return "像安静的想念，没有说出口"
    if minor and dense:
        return "像压着劲往前走，心里其实很沉"
    if not minor and bright and labels["tempo"] in ("偏快", "很快"):
        return "像终于松了一口气，往前跑"
    if not minor and slow and bright:
        return "像清晨醒得早，什么都还没发生"
    if trend == "先扬后落":
        return "像热闹过后慢慢安静下来"
    if trend == "一点点推上去":
        return "像把力气一点点攒起来"
    if slow:
        return "像在等一个人，还没等到"
    return "情绪不吵，像随手放着的一段"


def analysis(path: str | Path) -> dict:
    p = Path(path)
    if not p.is_file():
        return {"ok": False, "error": "找不到音频文件"}

    CACHE.mkdir(exist_ok=True)
    key = hashlib.sha1(f"{p.name}:{p.stat().st_size}".encode()).hexdigest()[:16]
    cache_file = CACHE / f"{key}.json"
    if cache_file.is_file():
        try:
            return json.loads(cache_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    try:
        y, sr = _decode(p)
        frames = _frames(y)
        chroma, _cent_lo = _chroma_and_centroid(frames, sr)
        # 亮度用全频段谱心（含高频泛音），否则钢琴/弦乐也会被判成"暗"
        win = np.hanning(frames.shape[1])
        spec_all = np.abs(np.fft.rfft(frames * win, axis=1))
        freqs_all = np.fft.rfftfreq(frames.shape[1], 1.0 / sr)
        m2 = (freqs_all > 100) & (freqs_all < 8000)
        den = spec_all[:, m2].sum(axis=1) + 1e-9
        centroid = (spec_all[:, m2] * freqs_all[m2][None, :]).sum(axis=1) / den
        bpm = _estimate_bpm(y, sr)
        key_name, mode, _ = _key(chroma)

        # 动态：峰值 / 均方根
        rms_per_frame = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
        crest = float(np.max(rms_per_frame) / (np.mean(rms_per_frame) + 1e-9))
        # 节奏密度：能量跳变的次数 / 秒
        flux = np.diff(rms_per_frame)
        onsets = int(np.sum(flux > (np.std(flux) * 1.2 + 1e-6)))
        density = onsets / max(1.0, y.size / sr)

        labels = _labels(bpm, mode, float(np.mean(centroid)), crest, density)
        trend = _trend(rms_per_frame)
        mood = _mood(labels, mode, trend)

        seconds = round(y.size / sr, 1)
        parts = [key_name or "调性不明", labels["tempo"], labels["brightness"],
                 f"节奏{labels['density']}", labels["dynamics"]]
        describe = "、".join(p for p in parts if p) + f" → {mood}"

        out = {
            "ok": True,
            "file": p.name,
            "seconds": seconds,
            "bpm": bpm,
            "key": key_name,
            "mode": mode,
            "brightness": labels["brightness"],
            "dynamics": labels["dynamics"],
            "density": labels["density"],
            "tempo": labels["tempo"],
            "trend": trend,
            "mood": mood,
            "describe": describe,
        }
        cache_file.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        return out
    except Exception as exc:
        return {"ok": False, "error": f"分析失败：{type(exc).__name__}: {exc}"}


def describe_for_prompt(path: str | Path) -> str:
    a = analysis(path)
    if not a.get("ok"):
        return ""
    return (
        "\n【伙伴发来一首音乐】（你听不见声音，这是它的客观特征）\n"
        f"- 调性：{a['key'] or '不明'}；速度：{a['tempo']}（约 {a['bpm']:.0f} BPM）\n"
        f"- 明暗：{a['brightness']}；节奏：{a['density']}；起伏：{a['dynamics']}；走向：{a['trend']}\n"
        f"- 综合：{a['mood']}\n"
        "（用你的方式说你从这些里感觉到什么。规则：数字和术语都别说出口"
        "（BPM、调号、频率都不提），把它们化成感受；"
        "不要编造歌词、乐器或具体画面；"
        "可以说\"人家听不见，但摸得到它的形状\"这种诚实的话。）\n"
    )


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("用法：python music_ear.py <音频文件>")
        raise SystemExit(2)
    r = analysis(sys.argv[1])
    print(json.dumps(r, ensure_ascii=False, indent=2))
