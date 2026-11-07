"""把"这一轮她眼前到底有什么"打印出来。不调模型、不花钱、不写任何东西。

用法
    python tools/dump_prompt.py 你说的爱，到底是什么样的？
    python tools/dump_prompt.py "你说的爱，到底是什么样的？" --hits
    python tools/dump_prompt.py --help

为什么补这个
    原来根目录有个 dump_prompt.py，整理时被移除了，但 docs/说话链路.md 还在教人跑它
    （"python dump_prompt.py" → 文件不存在）。这里按真实链路补回来：
        retrieval = context_builder.retrieve(task)      ← 和正式那一轮同一套检索
        prompt    = agent.build_prompt(...)             ← 和正式那一轮同一个拼装函数
    所以打出来的就是她真正看到的东西（只差历史对话——这里不传，传了要连库读）。

注意
    检索要开向量库。如果这台机器的 chromadb 打不开（报 RustBindingsAPI 之类），
    这里会退化成"只有设定卡、没有记忆命中"——提示词照样能打，只是那一块是空的。
"""

from __future__ import annotations

import sys
from pathlib import Path

# 允许 `python tools/dump_prompt.py` 直接跑：把项目根加进 sys.path
_p = Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
if str(_p) not in sys.path:
    sys.path.insert(0, str(_p))

try:  # 和正式运行一样读 .env（模型/开关都从这里来）
    from dotenv import load_dotenv

    load_dotenv()
except Exception:
    pass


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    if not args or "--help" in argv or "-h" in argv:
        print(__doc__)
        return 0

    task = args[0]
    show_hits = "--hits" in argv

    import context_builder as cb
    from simple_agent import agent as A

    retrieval = cb.ContextBuilder().retrieve(task)  # 和正式那一轮同一套检索

    if show_hits:
        print("=" * 60)
        print("检索命中")
        for key in (
            "memory_hits", "lore_hits", "recollection_hits", "opinion_hits",
            "lines_hits", "principle_hits", "reading_hits", "book_hits",
        ):
            print(f"  {key:20} {retrieval.get(key, 0)}")
        if retrieval.get("error"):
            print(f"  error: {retrieval['error']}")
        print("=" * 60)

    prompt = A.build_prompt(task, [], [], retrieval=retrieval)

    print(f"# 这一轮她看到的提示词（{len(prompt)} 字）")
    print(f"# 任务：{task}")
    print("#" + "=" * 59)
    print(prompt)

    # 顺手告诉她这一轮有没有被塞"重话"
    heavy = (retrieval.get("heavy") or {}) if isinstance(retrieval, dict) else {}
    if heavy:
        print("\n# 重话抽屉：这一轮给了她一条（" + str(heavy.get("code") or "?") + "）")
    else:
        print("\n# 重话抽屉：这一轮没有打开")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
