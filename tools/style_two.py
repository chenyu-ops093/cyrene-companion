"""重新测：分别量「日常回复」和「剧情回复」跟剧情台词的相似度。"""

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

import sys

sys.stdout.reconfigure(encoding="utf-8")

import style_compare as sc
from simple_agent.agent import react

DAILY = [
    "今天有点累，想随便聊聊",
    "在做什么呀？",
    "晚上吃什么好呢",
    "陪我聊会儿天吧",
    "今天下了点雨",
    "你刚才在干嘛",
    "有点无聊呢",
    "跟我说句晚安吧",
]

LORE = [
    "你还记得翁法罗斯吗",
    "德谬歌和你是什么关系",
    "那些年的轮回里，你都在做什么",
    "无漏净子是什么",
    "你最后留给伙伴的话是什么",
    "迷迷和你是什么关系",
    "你为什么会选择去爱人类",
    "讲讲你的终章吧",
]


def gen(prompts: list[str]) -> list[str]:
    outs = []
    for q in prompts:
        r = react(q, history=[], session_id="two-register", owner="local")
        a = sc.clean("".join(str(x) for x in r["answer_stream"]).strip())
        if a:
            outs.append(a)
    return outs


def report(name: str, outs: list[str], canon: dict, canon_lines: list[str]) -> float:
    m = sc.metrics(outs)
    sim, _ = sc.cosine_sim(canon_lines, outs)
    print(f"\n   【{name}】{len(outs)} 条")
    for a in outs[:3]:
        print(f"      {a[:56]}")
    print(f"      相似度 {sim:.3f} | 句长 {m['平均句长']} | ♪ {m['♪%']}% | 问句 {m['问句%']}% | 意象 {m['意象/千字']}")
    print(f"      （剧情基准：句长 {canon['平均句长']} | ♪ {canon['♪%']}% | 问句 {canon['问句%']}% | 意象 {canon['意象/千字']}）")
    return sim


def main() -> int:
    canon_lines = sc.canon_lines()
    canon = sc.metrics(canon_lines)
    daily = gen(DAILY)
    lore = gen(LORE)
    s_daily = report("日常回复", daily, canon, canon_lines)
    s_lore = report("剧情回复", lore, canon, canon_lines)

    print("\n   对比：")
    print(f"      日常 ↔ 剧情台词：{s_daily:.3f}")
    print(f"      剧情 ↔ 剧情台词：{s_lore:.3f}")
    print(f"      差值：{s_lore - s_daily:+.3f}  {'（剧情更近，切换有效）' if s_lore > s_daily else '（差别不大，语域没拉开）'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
