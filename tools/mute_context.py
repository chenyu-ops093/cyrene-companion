"""别让「说太多次的话题」继续占上下文。

伙伴的判断
    「是不是上下文占太多小时候的事了」

实测（真实会话）
    提示词 10684 字符里，「小时候」出现 3 次：
      <summary> 1 次
      <history> 2 次   ← 她自己昨晚说的那句，还在
    模型照着这几行写，自然又说一遍。

做法
    1. 先在 context_builder 里算一次"消音话题"
    2. history：含消音话题的 **她说过的话** 不再放进去（他的话保留）
    3. summary：含消音话题的句子删掉
    这样上下文里就不再反复出现同一个话题。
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

CTX = Path(__file__).resolve().parents[1] / "context_builder.py"


def main() -> int:
    t = CTX.read_text(encoding="utf-8")
    if "MUTE_WORDS" in t:
        print("   已经改过")
        return 0

    # 1) 取消音词
    old_sum = '''        summary_block = ""
        if summary_text.strip():
            summary_block = f"\\n<summary>\\n{summary_text}\\n</summary>\\n"'''
    new_sum = '''        summary_block = ""
        # 消音话题：说过太多次的，就别再让它占上下文
        MUTE_WORDS: list[str] = []
        try:
            import topic_mute as _tmx

            for _m in _tmx.muted(owner or "local"):
                MUTE_WORDS.extend(_tmx.TOPICS.get(_m, ()))
        except Exception:
            MUTE_WORDS = []
        if summary_text.strip():
            if MUTE_WORDS:
                _sents = [s for s in summary_text.splitlines() if not any(w in s for w in MUTE_WORDS)]
                summary_text = "\\n".join(_sents).strip()
            if summary_text.strip():
                summary_block = f"\\n<summary>\\n{summary_text}\\n</summary>\\n"'''
    assert old_sum in t, "找不到 summary 段"
    t = t.replace(old_sum, new_sum, 1)

    # 2) history 过滤
    old_hist = '''            history_block += f"{role}: {msg.get('content', '')}\\n"'''
    new_hist = '''            _content = str(msg.get("content", ""))
            # 她说过、且含消音话题的那几行 → 不放进上下文（他的话保留）
            if MUTE_WORDS and role != "user" and any(w in _content for w in MUTE_WORDS):
                continue
            history_block += f"{role}: {_content}\\n"'''
    assert old_hist in t, "找不到 history 行"
    t = t.replace(old_hist, new_hist, 1)

    CTX.write_text(t, encoding="utf-8")
    print("   已接：summary/history 过滤消音话题")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
