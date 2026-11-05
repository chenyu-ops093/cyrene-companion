"""把分享策略改成"看心情 + 质量"（幂等）。

- 每天最多读 10 页
- 分享不设固定数：按她的"今天心情"决定门槛（好心情 3 分就发，低落要 5 分）
- 硬上限 6 篇/天 + 两次分享至少隔 90 分钟（防刷屏）
"""

from __future__ import annotations

# ===== 目录调整补丁（2026-11 整理）：本文件原在项目根，现移入子目录 =====
# 作用：找到项目根（有 config.py 的那一层），保证 import 本地模块、以及所有
# "相对项目根"的路径照样能用。跟本文件在几层目录里无关——别再改成写死的 parents[N]。
import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
del _sys, _pathlib, _p
# ===== 补丁结束 =====

from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
FILE = BASE / "curiosity.py"


def main() -> int:
    t = FILE.read_text(encoding="utf-8")
    if "mood_gate" in t:
        print("   已经改过，跳过")
        return 0

    old = 'DAILY_SHARE_LIMIT = 3      # 每天最多分享几篇（默认值，界面上可调）\nDAILY_READ_LIMIT = 6       # 每天最多读几页（看多、分享少）'
    new = 'DAILY_SHARE_LIMIT = 6      # 硬上限（防刷屏；平时由"她的心情"决定发不发）\nDAILY_READ_LIMIT = 10      # 每天最多读几页（多看，才有得挑）'
    assert old in t, "常量锚点没找到"
    t = t.replace(old, new, 1)

    old2 = 'MIN_SCORE = 3              # 1~5，第一篇的门槛\nMIN_SCORE_TAIL = 5         # 已经分享过时的门槛（宁缺勿滥，按**5 分档**算）'
    new2 = 'MIN_SCORE = 4              # 基准门槛（4 分 = "还不错"）\nSHARE_GAP_MINUTES = 90     # 两次分享至少隔这么久'
    assert old2 in t, "门槛锚点没找到"
    t = t.replace(old2, new2, 1)

    # 心情门槛函数
    anchor = "def _judge(title: str, text: str) -> tuple[int, str]:"
    helper = '''def mood_gate() -> tuple[int, str]:
    """按她今天的心情定"值不值得分享"的门槛。返回 (门槛分, 心情说明)。"""
    from datetime import date as _date

    try:
        from session_store import store

        today = _date.today().isoformat()
        row = store.get_mood("local", today) or {}
        mood = (row.get("mood") or "").strip()
    except Exception:
        mood = ""

    high = ("开心", "期待", "平静", "好奇", "温柔", "happy", "calm", "curious")
    low = ("低落", "难过", "累", "疲惫", "烦", "sad", "tired", "angry")

    if mood and any(k in mood or mood in k for k in high):
        return MIN_SCORE - 1, f"今天心情不错（{mood}），3 分就愿意分享"
    if mood and any(k in mood or mood in k for k in low):
        return MIN_SCORE + 1, f"今天心情一般（{mood}），只分享 5 分那种"
    return MIN_SCORE, "今天心情平常，4 分起"


''' + anchor
    assert anchor in t, "judge 锚点没找到"
    t = t.replace(anchor, helper, 1)

    # explore 里用 mood_gate + 间隔
    old3 = '''    # 已经分享过 → 门槛提高（宁缺勿滥）
    min_score = MIN_SCORE if shared_today == 0 else MIN_SCORE_TAIL'''
    new3 = '''    # 按她今天的心情决定门槛；两次分享之间要有间隔（防刷屏）
    min_score, mood_note = mood_gate()
    last_at = str(data.get("last_share_at") or "")
    if not force and last_at:
        try:
            import datetime as _dt

            gap = _dt.datetime.now() - _dt.datetime.strptime(last_at, "%Y-%m-%d %H:%M")
            if gap.total_seconds() < SHARE_GAP_MINUTES * 60:
                return {"ok": False, "skipped": f"recently_shared({int(gap.total_seconds() // 60)}min)"}
        except Exception:
            pass'''
    assert old3 in t, "门槛使用锚点没找到"
    t = t.replace(old3, new3, 1)

    old4 = '''        data = state()
        data["shared"] = int(data.get("shared") or 0) + 1
        _save(STATE_FILE, data)'''
    new4 = '''        data = state()
        data["shared"] = int(data.get("shared") or 0) + 1
        data["last_share_at"] = time.strftime("%Y-%m-%d %H:%M")
        _save(STATE_FILE, data)'''
    assert old4 in t, "计数锚点没找到"
    t = t.replace(old4, new4, 1)

    # 返回里带上心情说明
    old5 = '''        return {"ok": True, "item": item, "topic": topic, "tries": tried}'''
    new5 = '''        return {"ok": True, "item": item, "topic": topic, "tries": tried, "mood": mood_note}'''
    assert old5 in t
    t = t.replace(old5, new5, 1)

    FILE.write_text(t, encoding="utf-8")
    print("   已改成心情门槛 + 10 页/天 + 90 分钟间隔")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
