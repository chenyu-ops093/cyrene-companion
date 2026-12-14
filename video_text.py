"""视频 → 文字：她有视频链接时，先把"说出来的话"取成文字，再读。

支持
    B 站（bilibili.com / b23.tv 短链）
       1. 先试官方字幕（多数视频需要登录才有，常常为空）
       2. 没有字幕 → 下载音轨 → 本地 funasr 转写（存在 TTS venv 里）
输出
    data/videos/<bvid>.txt   （缓存，第二次直接读）

对外
    get_text(url) -> {"ok", "title", "text", "source", "chars"} | {"ok": False, "error"}
"""

from __future__ import annotations
import json_store

import json
import re
import subprocess
from pathlib import Path

import requests

import config

BASE = Path(config.BASE_DIR)
OUT_DIR = BASE / "data" / "videos"
# 语音环境（GPT-SoVITS 所在目录）三级回退：XILIAN_VOICE_HOME → voice_env/ → 无则关闭转写
_VOICE_HOME = config.voice_home()
TTS_PY = _VOICE_HOME / "venv" / "Scripts" / "python.exe" if _VOICE_HOME else None
ASR = BASE / "asr_worker.py"

# 判断"这句是不是已经收尾"的字符集（以前只有引用没有定义，NameError 被外层 except 吞掉，
# 结果整段断句逻辑其实一直没跑）
_SENTENCE_END = "。！？!?…~～♪.,;"

def _cookie_header() -> str:
    """从环境变量 / .env 里取 B 站 cookie（长视频需要登录才给完整音轨）。"""
    import os as _os

    raw = (_os.getenv("BILI_SESSDATA") or _os.getenv("BILI_COOKIE") or "").strip()
    if not raw:
        try:
            env = Path(__file__).resolve().parent / ".env"
            if env.is_file():
                for line in env.read_text(encoding="utf-8").splitlines():
                    if line.strip().startswith(("BILI_SESSDATA", "BILI_COOKIE")):
                        raw = line.split("=", 1)[1].strip().strip('"').strip("'")
                        break
        except Exception:
            pass
    if not raw:
        return ""
    return raw if "=" in raw else f"SESSDATA={raw}"


H = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Referer": "https://www.bilibili.com/",
}
_COOKIE = _cookie_header()
if _COOKIE:
    H["Cookie"] = _COOKIE


def _norm(url: str) -> str:
    u = (url or "").strip()
    if "b23.tv" in u:
        try:
            u = requests.get(u, headers=H, timeout=15, allow_redirects=True).url
        except Exception:
            pass
    return u


def _bvid(url: str) -> str:
    m = re.search(r"(BV[0-9A-Za-z]{10})", url or "")
    return m.group(1) if m else ""


def _bili_meta(bvid: str) -> tuple[int, int, str]:
    """取 (aid, cid, title)。走 bili_fetch：它带 buvid 指纹，能过 412 风控。"""
    import bili_fetch

    aid, cid, title = bili_fetch.view(bvid)
    return aid, cid, title


def _bili_subtitle(bvid: str, aid: int, cid: int) -> list[dict]:
    """取官方字幕：保留每行的时间戳，并给行尾补句读。

    旧版是 "".join(content)：字幕行之间没有标点、没有时间轴，转写变成一条
    没有句读的长串，既难读也没法分段做摘要。这里改成段落列表。
    """
    try:
        r = requests.get(
            "https://api.bilibili.com/x/player/v2",
            params={"aid": aid, "cid": cid, "bvid": bvid},
            headers=H,
            timeout=20,
        ).json()
        subs = (((r.get("data") or {}).get("subtitle") or {}).get("subtitles")) or []
        if not subs:
            return []
        url = subs[0].get("subtitle_url") or ""
        if url.startswith("//"):
            url = "https:" + url
        body = (requests.get(url, headers=H, timeout=20).json() or {}).get("body") or []

        segs: list[dict] = []
        for x in body:
            text = str(x.get("content") or "").strip()
            if not text:
                continue
            try:
                start = float(x.get("from") or 0)
            except Exception:
                start = 0.0
            try:
                end = float(x.get("to") or 0)
            except Exception:
                end = start + 1.0
            segs.append({"t": int(start), "text": text, "end": end})

        # 行尾没有标点就补一个：停顿 ≥2 秒算句号，否则逗号
        for i, seg in enumerate(segs):
            text = seg["text"]
            if not text or text[-1] in _SENTENCE_END:
                continue
            nxt = segs[i + 1] if i + 1 < len(segs) else None
            gap = (nxt["t"] - seg.get("end", 0)) if nxt and isinstance(nxt.get("t"), int) else 0
            seg["text"] = text + ("。" if gap >= 2.0 else "，")
        return segs
    except Exception:
        return []


def _bili_audio(bvid: str, cid: int, out_file: Path) -> bool:
    """下载音轨（多镜像重试）。"""
    import bili_fetch

    return bili_fetch.download_audio(bvid, cid, out_file)


def _to_wav(src: Path, dst: Path) -> bool:
    try:
        r = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(src),
                "-ac",
                "1",
                "-ar",
                "16000",
                str(dst),
            ],
            capture_output=True,
            timeout=300,
        )
        return r.returncode == 0 and dst.is_file()
    except Exception:
        return False


# ---------------------------------------------------------------- 段落解析与回读
# 缓存/中间文件格式：一行一段，`[mm:ss] 文本`；没有时间戳的行也接受（t=None）
_TIMED_RE = re.compile(r"^\[(\d{1,3}):([0-5]\d)\]\s*(.+)$")


def _parse_timestamped(text: str) -> list[dict]:
    segs: list[dict] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _TIMED_RE.match(line)
        if m:
            segs.append({"t": int(m.group(1)) * 60 + int(m.group(2)), "text": m.group(3).strip()})
        else:
            segs.append({"t": None, "text": line})
    return segs


def _bigrams(text: str) -> set[str]:
    t = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", text or "").lower()
    if len(t) < 2:
        return {t} if t else set()
    return {t[i:i + 2] for i in range(len(t) - 1)}


def pick_segments(segments: list[dict], focus: str, limit: int = 12) -> list[dict]:
    """按字面重合度挑出与 focus 最相关的几段（纯本地匹配，不花模型、不联网）。"""
    segments = segments or []
    focus_bg = _bigrams(focus)
    if not focus_bg or not segments:
        return segments[:limit]
    scored: list[tuple[int, int, dict]] = []
    for i, seg in enumerate(segments):
        score = len(focus_bg & _bigrams(seg.get("text") or ""))
        if score:
            scored.append((score, i, seg))
    if not scored:
        return segments[:limit]
    scored.sort(key=lambda x: (-x[0], x[1]))
    picked = [seg for _, _, seg in scored[:limit]]
    picked.sort(key=lambda s: next(i for i, x in enumerate(segments) if x is s))
    return picked


def render_segments(segments: list[dict], with_time: bool = True) -> str:
    out: list[str] = []
    for seg in segments or []:
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        t = seg.get("t")
        if not isinstance(t, int):
            try:
                t = int(seg.get("start") or 0) if seg.get("start") is not None else None
            except Exception:
                t = None
        if with_time and isinstance(t, int):
            out.append(f"[{t // 60:02d}:{t % 60:02d}] {text}")
        else:
            out.append(text)
    return "\n".join(out)


def _join_text(segments: list[dict]) -> str:
    parts = [(s.get("text") or "").strip() for s in segments or []]
    return re.sub(r"\s+", " ", " ".join(p for p in parts if p)).strip()


def _split_by_punct(text: str, max_len: int = 120) -> list[dict]:
    """没有时间戳时，至少按句末标点断成一段一段。"""
    segs: list[dict] = []
    buf = ""
    for piece in re.split(r"(?<=[。！？!?])", text or ""):
        piece = piece.strip()
        if not piece:
            continue
        buf += piece
        if len(buf) >= max_len:
            segs.append({"t": None, "text": buf})
            buf = ""
    if buf.strip():
        segs.append({"t": None, "text": buf})
    return segs


def _asr(wav: Path, out_txt: Path) -> list[dict]:
    """调用本地 funasr（另一个 venv），返回带时间戳的段落。"""
    if TTS_PY is None or not TTS_PY.is_file():
        return []
    try:
        subprocess.run(
            [str(TTS_PY), str(ASR), str(wav), str(out_txt)],
            capture_output=True,
            timeout=1800,
        )
    except Exception:
        return []
    if not out_txt.is_file():
        return []
    raw = out_txt.read_text(encoding="utf-8", errors="ignore")
    segs = _parse_timestamped(raw)
    if segs and all(s.get("t") is None for s in segs):
        return _split_by_punct(" ".join(s["text"] for s in segs))
    return segs


def _fix_names(segs: list[dict]) -> list[dict]:
    """专名纠错（希联→昔涟 这类），纯本地。"""
    try:
        from zh_glossary import fix as _fix

        for s in segs or []:
            if s.get("text"):
                s["text"] = _fix(s["text"])
    except Exception:
        pass
    return segs


def _pack(title: str, bvid: str, source: str, segs: list[dict]) -> dict:
    """统一出口：段落 + 连续文本 + 字数 + 时长。"""
    text = _join_text(segs)
    times = [s["t"] for s in segs if isinstance(s.get("t"), int)]
    segs = _fix_names(segs)
    return {
        "ok": True,
        "title": title,
        "bvid": bvid,
        "source": source,
        "segments": segs,
        "text": text,
        "chars": len(text),
        "duration": max(times) if times else 0,
    }


def get_text(url: str, force: bool = False) -> dict:
    """取视频的转写。

    返回 {"ok", "title", "bvid", "source", "segments", "text", "chars", "duration"}
        segments: [{"t": 秒 或 None, "text": 一句}]
        duration: 最后一句出现的时间（秒），没有时间戳时为 0

    缓存用 v2 文件名（带时间戳 + 句读）；旧格式的 <bvid>.txt 不再读取，
    否则改完之后会一直命中旧的无句读文本。
    """
    u = _norm(url)
    bvid = _bvid(u)
    if not bvid:
        return {"ok": False, "error": "目前只支持 B 站视频（BV 号 / b23 短链）"}

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cache = OUT_DIR / f"{bvid}.v2.txt"
    if cache.is_file() and not force:
        segs = _parse_timestamped(cache.read_text(encoding="utf-8", errors="ignore"))
        if segs:
            meta = _load_meta(bvid)
            return _pack(meta.get("title") or bvid, bvid, meta.get("source") or "cache", segs)

    try:
        aid, cid, title = _bili_meta(bvid)
    except Exception as exc:
        return {"ok": False, "error": f"取视频信息失败：{exc}"}
    if not cid:
        return {"ok": False, "error": "没拿到 cid（视频可能已失效）"}

    # 1) 官方字幕（带时间戳）
    segs = _bili_subtitle(bvid, aid, cid)
    source = "subtitle"
    if not segs:
        # 2) 下载音轨 → 本地 ASR
        audio = OUT_DIR / f"{bvid}.m4a"
        wav = OUT_DIR / f"{bvid}.wav"
        if not _bili_audio(bvid, cid, audio):
            return {"ok": False, "error": "音轨下载失败（可能需要登录/被风控）"}
        if not _to_wav(audio, wav):
            return {"ok": False, "error": "音轨转 wav 失败（ffmpeg 不可用？）"}
        segs = _asr(wav, OUT_DIR / f"{bvid}.asr.txt")
        source = "asr"
        for f in (audio, wav):
            try:
                f.unlink()
            except Exception:
                pass

    if not segs:
        return {"ok": False, "error": "转写结果为空（视频可能没有语音）"}

    cache.write_text(render_segments(segs), encoding="utf-8")
    _save_meta(bvid, {"title": title, "source": source, "url": u, "fmt": "v2"})
    return _pack(title, bvid, source, segs)


def _meta_file() -> Path:
    return OUT_DIR / "_meta.json"


def _load_meta(bvid: str) -> dict:
    try:
        return (json.loads(_meta_file().read_text(encoding="utf-8")) or {}).get(bvid) or {}
    except Exception:
        return {}


def _save_meta(bvid: str, data: dict) -> None:
    try:
        all_meta = json.loads(_meta_file().read_text(encoding="utf-8")) if _meta_file().is_file() else {}
    except Exception:
        all_meta = {}
    all_meta[bvid] = data
    try:
        json_store.save(_meta_file(), all_meta)
    except Exception:
        pass


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("用法: video_text.py <B站视频链接>")
        raise SystemExit(2)
    r = get_text(sys.argv[1], force=True)
    print("ok:", r.get("ok"), "| source:", r.get("source"), "| chars:", r.get("chars"), "|", r.get("error") or "")
    if r.get("ok"):
        print("标题:", r.get("title"))
        print("正文开头:", r["text"][:200])
