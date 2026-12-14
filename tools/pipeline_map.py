"""打印「她说话时会碰到什么」的清单（命令行版，见 docs/说话链路.md）。"""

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

HARD = [
    ("政治站队", "问立场/站队", "一句中性话", "agent.py 开头 safety.classify", "常开"),
    ("辱骂兜底", "骂她/性侮辱", "脚本话术", "boundary.classify_abuse + refuse", "默认关(XILIAN_INPUT_GUARD=1)"),
    ("时间/天气直答", "短问句", "模板", "agent._direct_tool_reply", "默认关(XILIAN_DIRECT_TOOLS=1)"),
    ("越界截断", "30 分钟内被她标 5 次", "这个人家真的不聊了。", "boundary.should_cutoff", "常开"),
]

HINT = [
    ("歌词参考", "点歌/问第一句/接下一句", "库里的原文（引号内不许改）", "lyrics.answer → _ly_hint"),
    ("群里点歌", "群里说唱一下", "提示：别当众唱整段", "_group_sing_note"),
    ("越界档位", "今天第 N 次越界", "第2次轻点/第3次明确/第4次冷", "boundary.notice"),
    ("重复点破", "一小时反复问同一句", "你刚问过啦", "boundary.repeat_notice"),
    ("话题消音", "某话题 24h 内 ≥2 次", "这轮别再提", "topic_mute.hint"),
    ("承诺提醒", "有未完成的事+语境合适", "你还欠他一件事", "promise_limit / promise_cleanup"),
    ("记忆回访", "7~30 天前的事", "想起他那天说…", "memory_recall.hint"),
    ("书后提问", "今天读了新章+你说过话", "顺带问一句", "book_ask.hint"),
    ("情绪提示", "句中有情绪词", "先接住，别讲道理", "_EMOTION_WORDS → _emo_early"),
    ("近况", "14 天内有他做过的事", "<partner_recent>", "partner_life.render"),
]

REWRITE = [
    ("群聊/访客脱敏", "去掉伙伴/私事", "guest_mode.scrub_answer"),
    ("话题消音", "删含消音话题的句子", "topic_mute.scrub"),
    ("歌词核对", "引号改字 → 换回原文", "lyrics.all_lines_text 校验"),
    ("书里的引文", "库外引文 → 改说「大意是」", "quote_guard.guard"),
    ("来历清洗", "删越界说法", "_clean_lore_answer"),
    ("补表情暗号", "没带 [xxx] 就补", "ensure_sticker"),
    ("改冷", "第 3 档起太软就重写", "_cold_rewrite"),
]

TOOLS = [
    ("get_time", "时间"), ("get_weather", "天气"), ("save_favorite", "收东西"),
    ("search_web", "搜网页"), ("read_page", "读网页"), ("draw_fortune", "抽签"),
    ("search_music", "找歌"), ("listen_music", "听歌"), ("read_video", "看视频"),
    ("save_reading_note", "读书笔记"), ("decode_text", "解码"),
    ("calculator", "算数"), ("read_file", "读本地文件"),
    ("search_video", "找视频"), ("start_focus", "专注"),
]


def _table(title: str, rows, cols) -> None:
    print(f"\n== {title} ==")
    for r in rows:
        print("  · " + " | ".join(str(x) for x in r))


def main() -> int:
    print("她说话时会碰到的东西（详版：docs/说话链路.md）")
    print("\n流程：安全 → 直答 → 歌词/群聊 → 检索 → 想不想 → 决策 → 出口改写 → 记账")
    _table("会抢答的（不进模型）", HARD, 5)
    _table("会插话的（进提示词）", HINT, 4)
    _table("会改她的话的", REWRITE, 3)
    _table("她可以调的工具", TOOLS, 2)
    print("\n查某一轮为什么那样答：")
    print("  python debug_chat.py --trace \"你那句话\"")
    print("  看 trace 里的 lyrics_hint / boundary_count / topic_muted / recall_pick / output_mode")
    print("  python dump_prompt.py   # 看完整提示词")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
