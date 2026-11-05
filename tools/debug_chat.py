"""调试入口：在终端里随便问，看「回答 + 延时 + 走了哪条路径」。

特点
    · **不写数据库**：不污染她和你的记忆（用完即弃的会话）
    · 每轮打印：首块延迟 / 总耗时 / 输出模式 / 工具 / 思考开关 / 各阶段耗时
    · 支持模拟群里、访客、无历史，方便复现问题

用法
    python debug_chat.py
    python debug_chat.py "昔涟喜欢吃什么呀"      # 只问一句就退出
    python debug_chat.py --group "昔涟好棒"      # 按群聊方式问

聊天中的命令
    /new        清空上下文
    /group      切换群聊模式（owner 变成访客）
    /local      切回私聊
    /nohist     不把上一轮带进上下文（隔离测试）
    /owner xxx  临时指定 owner
    /q          退出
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

import os

os.environ.setdefault("XILIAN_CHEAP", "1")  # 测试用：不润色、不思考门

import sys
import time
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import os

os.environ.setdefault("XILIAN_NO_WRITE", "1")  # 默认不写记忆，--write 可关

import trace_log
from simple_agent.agent import react

# 调试时 trace 写到独立文件（不污染正式的 trace.jsonl）
DEBUG_TRACE = Path(__file__).resolve().parents[1] / "logs" / "debug_trace.jsonl"
try:
    DEBUG_TRACE.parent.mkdir(exist_ok=True)
    trace_log.TRACE_PATH = DEBUG_TRACE
except Exception:
    pass

GROUP_SID = "qq_g<群号>_debug"


class State:
    def __init__(self) -> None:
        self.history: list[dict] = []
        self.group = False
        self.use_history = True
        self.owner = "test:qa"
        self.sid = "debug-session"
        self.guest = False
        self.show_trace = False
        self.tag = time.strftime("%H%M%S") + f"-{os.getpid() % 1000:03d}"
        self.last_trace: list[dict] = []

    def apply(self) -> None:
        if self.group:
            self.sid = GROUP_SID
            self.owner = "qq:debug"
        elif self.guest:
            # 每次启动一个新的访客身份：计数/记忆不会跨调试累积
            self.sid = "debug-guest"
            self.owner = f"qq:guest-debug-{self.tag}"
        else:
            self.sid = "debug-session"
            self.owner = "test:qa"


def stage_summary(trace: list[dict]) -> str:
    """从 trace 里挤出一句"各阶段耗时"。"""
    bits: list[str] = []
    for e in trace:
        ev = e.get("event")
        if ev == "retrieval":
            bits.append(f"检索{e.get('latency_ms', 0)}ms")
        elif ev == "self_think":
            bits.append("想" if e.get("think") else "不想")
        elif "decision" in e:
            d = e.get("decision") or {}
            if d.get("type") == "tool":
                bits.append(f"决策{e.get('latency_ms', 0)}ms→{d.get('tool')}")
            elif d.get("type") == "final":
                bits.append(f"决策{e.get('latency_ms', 0)}ms")
        elif e.get("tool"):
            bits.append(f"工具{e.get('latency_ms', 0)}ms")
        elif ev == "polish_done":
            bits.append(f"润色{e.get('latency_ms', 0)}ms")
        elif ev == "output_mode":
            bits.append(f"mode={e.get('mode')}")
    return " | ".join(bits)



def print_trace(events: list[dict]) -> None:
    """把一轮 trace 按事件逐行打出来（只挑有用的字段）。"""
    if not events:
        print("  （这一轮没有 trace）")
        return
    print("  ── trace ──")
    for i, e in enumerate(events, 1):
        ev = e.get("event")
        if "decision" in e:
            d = e.get("decision") or {}
            tail = f"type={d.get('type')} tool={d.get('tool') or '-'} {e.get('latency_ms', 0)}ms"
            print(f"   {i:>2}. step{e.get('step')}          {tail}")
            continue
        if e.get("tool"):
            print(f"   {i:>2}. tool            {e.get('tool')} {e.get('latency_ms', 0)}ms ok={e.get('observation', {}).get('ok')}")
            continue
        keep = {
            k: v
            for k, v in e.items()
            if k in ("mode", "chars", "think", "why", "memory_hits", "lore_hits",
                     "latency_ms", "status", "steps", "tools_called", "elapsed_ms",
                     "political_block", "level", "kind")
            and v not in (None, "")
        }
        print(f"   {i:>2}. {str(ev or '?'):<15} {keep}")

def ask(st: State, text: str) -> None:
    t0 = time.time()
    r = react(
        text,
        history=list(st.history) if st.use_history else [],
        session_id=st.sid,
        owner=st.owner,
    )
    first = None
    chunks: list[str] = []
    for ch in r["answer_stream"]:
        if first is None:
            first = time.time() - t0
        chunks.append(str(ch))
    total = time.time() - t0
    answer = "".join(chunks).strip()

    tools = [e.get("tool") for e in r["trace"] if e.get("tool")]
    print()
    print(f"  她（首块 {first:.2f}s / 总 {total:.2f}s）：")
    print(f"    {answer}")
    print(f"  · 路径：{stage_summary(r['trace'])}")
    if tools:
        print(f"  · 工具：{', '.join(tools)}")
    print(f"  · {'群聊' if st.group else '私聊'} · owner={st.owner} · 上下文 {len(st.history)} 条"
          f"{'' if st.use_history else '（已关闭）'}")

    st.history.append({"role": "user", "content": text})
    st.history.append({"role": "assistant", "content": answer})
    st.last_trace = r["trace"]
    if st.show_trace:
        print_trace(r["trace"])


def main() -> int:
    argv = sys.argv[1:]
    group = "--group" in argv
    want_trace = "--trace" in argv
    want_guest = "--guest" in argv
    argv = [a for a in argv if a not in ("--group", "--trace", "--guest")]

    st = State()
    st.group = group
    st.guest = want_guest
    st.show_trace = want_trace
    st.apply()

    if argv:
        ask(st, " ".join(argv))
        return 0

    print("=" * 56)
    print("  昔涟 · 调试入口（不写数据库，随时退出）")
    print("  /new 清空  /group 群聊  /guest 访客  /local 私聊  /nohist 关上下文  /reset 清越界计数")
    print("  /trace 开关 trace 输出  /show 再看一遍上轮 trace  /q 退出")
    print("=" * 56)
    while True:
        try:
            line = input("\n你> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        if line in ("/q", "/quit", "exit"):
            break
        if line == "/new":
            st.history.clear()
            print("  （上下文已清空）")
            continue
        if line == "/group":
            st.group = True
            st.apply()
            print("  （切到群聊模式：按访客对待）")
            continue
        if line == "/guest":
            st.guest = True
            st.group = False
            st.apply()
            print("  （访客模式：她读不到你的私事，也写不进记忆）")
            continue
        if line == "/local":
            st.group = False
            st.guest = False
            st.apply()
            print("  （切回私聊）")
            continue
        if line == "/trace":
            st.show_trace = not st.show_trace
            print(f"  （trace 输出：{'开' if st.show_trace else '关'}）")
            continue
        if line == "/show":
            print_trace(st.last_trace)
            continue
        if line == "/reset":
            try:
                import boundary as _bb

                _bb.reset_count(st.owner)
                print(f"  （{st.owner} 的越界计数已清零）")
            except Exception as _e:
                print(f"  清零失败：{_e}")
            continue
        if line == "/nohist":
            st.use_history = not st.use_history
            print(f"  （上下文：{'开' if st.use_history else '关'}）")
            continue
        if line.startswith("/owner "):
            st.owner = line.split(" ", 1)[1].strip() or "local"
            print(f"  （owner = {st.owner}）")
            continue
        if line.startswith("/"):
            print("  看不懂这个命令，/q 退出")
            continue
        ask(st, line)
    print("  再见。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
