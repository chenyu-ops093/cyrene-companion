"""一轮的「三段对照」落盘：输入指纹 / 原话 / 终稿 / 改写链。

为什么要有这个
    trace 记的是「事件」，不是「因果」。她说的话在出口要过 8 道改写
    （见 agent.py「出口处理」那一节），但只有 2 道留痕。结果是：终稿怪的时候，
    你分不清是**她**说错了，还是**管道**把她改坏了 —— 而归因总是偏向"人设没写好"，
    于是去改语气卡，越改越糟。

落什么
    logs/turns/<turn_id>.json
        prompt_digest  她这一轮看到的提示词：总字数 + 各 <块> 的字数 + 哪些块是空的
        draft          模型第一次生成的原话（JSON 里的 answer）
        polished       第二遍润色的稿（没走这条路就是空）
        final          真正发出去的那段
        stages         8 道改写各自：触发了吗 / 前后字数 / 为什么

什么时候落（环境变量 XILIAN_TURN_DUMP）
    0   全关
    1   抽样 1% + 出错必存（默认；一天几十轮也够定位）
    2   全量（调试用，注意体积）
    另外：字数改动 ≥40% 的轮次由调用方强制落盘 —— 那正是"被改写伤到"的形态。

不做的事
    · 非缓冲路径（_need_buf=False）不落盘：那条路上压根没有改写，终稿≈原话。
    · 不改任何回复内容；写盘失败一律吞掉（和 trace 一样是旁路）。
    · 全文各截 4000 字，避免一条 dump 就几十 KB。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

_DIR = Path(__file__).resolve().parent / "logs" / "turns"
_KEEP_FILES = 400          # 超过就删最旧的
_TEXT_CAP = 4000           # 每段文本最多存这么多字
_ENV = "XILIAN_TURN_DUMP"

_TAG = re.compile(r"<([a-z][a-z0-9_]*)>")


# ---------------------------------------------------------------- 开关
def mode() -> int:
    """0 关 / 1 抽样（默认）/ 2 全量。"""
    raw = (os.getenv(_ENV, "1") or "1").strip().lower()
    if raw in ("0", "off", "false", "no"):
        return 0
    if raw in ("2", "all", "full", "on"):
        return 2
    return 1


def enabled() -> bool:
    return mode() > 0


def _sample(turn_id: str) -> bool:
    """按 turn_id 稳定抽样 1%（同一轮多次调用结果一致）。"""
    h = hashlib.sha1(str(turn_id or "").encode("utf-8")).hexdigest()
    return int(h[:4], 16) % 100 == 0


def should_keep(turn_id: str, force: bool = False) -> bool:
    m = mode()
    if m == 0:
        return False
    if force:
        return True
    if m >= 2:
        return True
    return _sample(turn_id)


# ---------------------------------------------------------------- 输入指纹
def digest(prompt: str) -> dict:
    """把提示词压成"每块多大、哪些块是空的"，不存正文。"""
    p = prompt or ""
    out: dict = {"chars": len(p), "blocks": [], "empty": []}
    try:
        for m in _TAG.finditer(p):
            name = m.group(1)
            close = f"</{name}>"
            end = p.find(close, m.end())
            inner = p[m.end(): end] if end > 0 else p[m.end(): m.end() + 8000]
            inner = inner.strip()
            out["blocks"].append({"name": name, "chars": len(inner)})
            if len(inner) < 6:
                out["empty"].append(name)
            if len(out["blocks"]) >= 40:
                break
    except Exception:
        pass
    return out


# ---------------------------------------------------------------- 落盘
def _safe(turn_id: str) -> str:
    return re.sub(r"[^0-9A-Za-z_.-]", "_", str(turn_id or "unknown"))[:80]


def _cut(text: str) -> str:
    t = str(text or "")
    return t if len(t) <= _TEXT_CAP else t[:_TEXT_CAP] + f"…（截断，共 {len(t)} 字）"


def _prune() -> None:
    try:
        files = sorted(_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime)
        for old in files[: max(0, len(files) - _KEEP_FILES)]:
            old.unlink()
    except Exception:
        pass


def maybe_dump(
    turn_id: str,
    *,
    prompt: str = "",
    draft: str = "",
    polished: str = "",
    final: str = "",
    stages: list | None = None,
    session_id=None,
    owner=None,
    mode_name: str = "",
    force: bool = False,
    extra: dict | None = None,
) -> str | None:
    """按抽样规则决定要不要落盘；返回落盘路径（没落就 None）。任何异常都不外抛。"""
    try:
        if not should_keep(turn_id, force=force):
            return None
        payload = {
            "turn_id": turn_id,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "session_id": session_id,
            "owner": owner,
            "mode": mode_name,
            "forced": bool(force),
            "prompt_digest": digest(prompt),
            "draft_chars": len(draft or ""),
            "draft": _cut(draft),
            "polished_chars": len(polished or ""),
            "polished": _cut(polished),
            "final_chars": len(final or ""),
            "final": _cut(final),
            "stages": stages or [],
        }
        if extra:
            payload["extra"] = extra
        _DIR.mkdir(parents=True, exist_ok=True)
        path = _DIR / f"{_safe(turn_id)}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        _prune()
        return str(path)
    except Exception:
        return None


# ---------------------------------------------------------------- 读回
def load(turn_id: str) -> dict | None:
    try:
        path = _DIR / f"{_safe(turn_id)}.json"
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def recent(n: int = 10) -> list:
    try:
        files = sorted(_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        out = []
        for path in files[: max(1, int(n))]:
            try:
                out.append(json.loads(path.read_text(encoding="utf-8")))
            except Exception:
                continue
        return out
    except Exception:
        return []
