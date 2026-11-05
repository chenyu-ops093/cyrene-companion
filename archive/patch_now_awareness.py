"""让她有"今天是周几、现在几点"的意识（幂等）。

两处注入：
1. context_builder.build()：加 <now> 块（日期/星期/时段/时间）
2. generate_xilian_reply()：它的 prompt 是另一条链，也要带上"现在"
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
CTX = BASE / "context_builder.py"
AGENT = BASE / "simple_agent" / "agent.py"

NOW_HELPER = '''def now_text() -> str:
    """现在是什么时候（中文，带星期与时段）。"""
    from datetime import datetime

    now = datetime.now()
    weekdays = "一二三四五六日"
    wd = weekdays[now.weekday()]
    hour = now.hour
    if hour < 5:
        period = "凌晨"
    elif hour < 9:
        period = "早上"
    elif hour < 12:
        period = "上午"
    elif hour < 14:
        period = "中午"
    elif hour < 18:
        period = "下午"
    elif hour < 23:
        period = "晚上"
    else:
        period = "深夜"
    return f"{now.year}年{now.month}月{now.day}日 星期{wd} · {period}{now.hour}:{now.minute:02d}"
'''

CTX_BLOCK = '''        # 现在是几点：她能自己知道"周几/什么时段"，不用每次查工具
        now_block = ""
        try:
            _now = _now_text()
            if _now:
                now_block = (
                    "\\n<now>\\n【现在】"
                    + _now
                    + "\\n（聊到时间、星期、早晚的时候以这个为准；但"现在几点几分"这种精确时间还是要查 get_time）\\n"
                    "</now>\\n"
                )
        except Exception:
            now_block = ""

'''


def patch_ctx() -> None:
    t = CTX.read_text(encoding="utf-8")
    if "<now>" in t:
        print("   context_builder: 已有 <now>，跳过")
        return

    # 1) 模块级 helper
    anchor = "class ContextBuilder"
    assert anchor in t, "找不到 ContextBuilder"
    t = t.replace(anchor, NOW_HELPER.strip("\n") + "\n\n\n" + anchor, 1)

    # 2) build() 里加 block（放在 core_rules 之前）
    old = '''        # 她的取舍原则：6 条核心常驻（稳定前缀），其余靠检索（易变区）'''
    assert old in t, "找不到核心原则锚点"
    t = t.replace(old, CTX_BLOCK.replace("_now_text()", "now_text()") + old, 1)

    # 3) 拼进 prompt
    old_join = 'f"{core_rules}\\n{finds_block}\\n{facts_block}'
    new_join = 'f"{now_block}\\n{core_rules}\\n{finds_block}\\n{facts_block}'
    assert old_join in t, "找不到拼接锚点"
    t = t.replace(old_join, new_join, 1)

    CTX.write_text(t, encoding="utf-8")
    print("   context_builder: 已注入 <now>")


def patch_reply() -> None:
    t = AGENT.read_text(encoding="utf-8")
    if "【现在】" in t:
        print("   agent: 已有【现在】，跳过")
        return

    old = '''    history_str = ""'''
    new = '''    # 现在是什么时候（说话那一步也要知道，否则会答不出"今天周几"）
    try:
        from context_builder import now_text as _now_text

        _now_line = f"\\n【现在】{_now_text()}\\n"
    except Exception:
        _now_line = ""

    history_str = ""'''
    assert old in t, "找不到 history_str"
    t = t.replace(old, new, 1)

    # 拼进她的说话 prompt：接在 history_str 之后
    old2 = '''            prompt = f"""你是「昔涟」'''
    new2 = '''            prompt = _now_line + f"""你是「昔涟」'''
    assert old2 in t, "找不到说话 prompt"
    t = t.replace(old2, new2, 1)

    AGENT.write_text(t, encoding="utf-8")
    print("   agent: 说话那步已带【现在】")


if __name__ == "__main__":
    patch_ctx()
    patch_reply()
