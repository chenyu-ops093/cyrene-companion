"""在终端里和昔涟聊天（不需要浏览器、不需要 Streamlit）。

用法：
    python chat_cli.py                  # 进入聊天（默认沿用最近一条会话）
    python chat_cli.py --new            # 新开一条会话
    python chat_cli.py --list           # 列出所有会话
    python chat_cli.py --session <id>   # 指定会话（id 可用 --list 查）
    python chat_cli.py --trace          # 每轮结束后显示执行轨迹
    python chat_cli.py "你好呀"          # 只说一句就退出（方便写脚本）

聊天中的命令：
    /new  /list  /use <id>  /clear  /trace  /help  /quit

说明：用的是桌面版同一套大脑与同一份数据库（owner = local），
      所以这里聊的内容，和桌面版/小程序是同一个"她"的记忆。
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

import argparse
import re
import sys
import time

for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import chat_service
import config
import text_utils
import trace_log
from memory_rag import rag
from session_store import store

OWNER = "local"

# 只在真正的终端里上色（被管道/重定向时输出干净文本）
USE_COLOR = bool(getattr(sys.stdout, "isatty", lambda: False)())
BOLD = "\033[1m" if USE_COLOR else ""
DIM = "\033[2m" if USE_COLOR else ""
PINK = "\033[38;5;211m" if USE_COLOR else ""
RESET = "\033[0m" if USE_COLOR else ""

STICKER_RE = re.compile(r"\[([a-zA-Z_][a-zA-Z_ ]{0,19})\]")


def quiet_logs() -> None:
    """把项目日志从 stdout 挪到 stderr —— 否则总结/工具的日志会插进聊天内容里。"""
    import logging

    logger = logging.getLogger("xilian")
    for handler in logger.handlers:
        if isinstance(handler, logging.StreamHandler) and getattr(handler, "stream", None) is sys.stdout:
            handler.setStream(sys.stderr) if hasattr(handler, "setStream") else None
            try:
                handler.stream = sys.stderr
            except Exception:
                pass
    # 兜底：退出时把队列里的日志刷出去
    logging.raiseExceptions = False


def say(text: str = "") -> None:
    print(text)


def prompt_prefix() -> None:
    """打印「昔涟 >」但不换行，方便后面流式输出。"""
    sys.stdout.write(f"{PINK}昔涟 >{RESET} ")
    sys.stdout.flush()


def list_sessions() -> list[dict]:
    return store.list_sessions(owner=OWNER)


def pick_session(prefer_last: bool = True, session_id: str | None = None) -> str:
    if session_id:
        if store.session_exists(session_id, owner=OWNER):
            return session_id
        say(f"{DIM}找不到会话 {session_id}，改用最近的会话。{RESET}")

    sessions = list_sessions()
    if sessions and prefer_last:
        return sessions[0]["id"]

    new_id = store.create_session(title="终端会话", owner=OWNER)
    say(f"{DIM}（已新建会话 {new_id}）{RESET}")
    return new_id


def print_sessions() -> None:
    sessions = list_sessions()
    if not sessions:
        say("（还没有任何会话）")
        return
    say(f"{BOLD}会话列表：{RESET}")
    for item in sessions:
        mark = "★" if item.get("message_count") else " "
        say(f"   {mark} {item['id']}   {item['message_count']:>3} 条   {item.get('title') or '未命名'}")


def show_trace(events: list[dict]) -> None:
    if not events:
        say(f"{DIM}（这一轮没有轨迹）{RESET}")
        return
    say(f"{DIM}── 执行轨迹 ──{RESET}")
    for event in events:
        name = event.get("event") or f"step{event.get('step')}"
        extra = []
        if event.get("tool"):
            extra.append(f"工具={event['tool']}")
        if event.get("memory_hits") is not None:
            extra.append(f"记忆命中={event.get('memory_hits')} 设定={event.get('lore_hits')}")
        if event.get("mode"):
            extra.append(f"模式={event['mode']}")
        if event.get("status"):
            extra.append(f"状态={event['status']}")
        if event.get("elapsed_ms") is not None:
            extra.append(f"{event['elapsed_ms']}ms")
        tail = "  (" + " · ".join(extra) + ")" if extra else ""
        say(f"{DIM}   - {name}{tail}{RESET}")


def one_turn(prompt: str, session_id: str) -> tuple[str, list[dict]]:
    """跑一轮对话，流式打印回答；返回 (完整文本, 轨迹)。"""
    full = ""
    trace: list[dict] = []
    started = time.time()

    for event in chat_service.stream_turn(prompt, session_id=session_id, owner=OWNER):
        kind = event.get("type")
        if kind == "delta":
            chunk = event.get("text") or ""
            full += chunk
            sys.stdout.write(chunk)
            sys.stdout.flush()
        elif kind == "done":
            full = event.get("text") or full
            trace = event.get("trace") or []
        elif kind == "error":
            sys.stdout.write(f"\n{PINK}［出错］{event.get('message')}{RESET}")
            sys.stdout.flush()

    elapsed = int((time.time() - started) * 1000)
    say()

    # 表情暗号在终端里显示不出来，给个文字提示
    codes = STICKER_RE.findall(full)
    known = set(text_utils.available_sticker_codes())
    shown = [c for c in codes if c.lower() in known]
    if shown:
        say(f"{DIM}   （表情：{'、'.join(shown)}）{RESET}")

    meta = f"{DIM}   （{elapsed}ms"
    tools = [e.get("tool") for e in trace if e.get("tool")]
    if tools:
        meta += " · 工具：" + "、".join(dict.fromkeys(str(t) for t in tools))
    hits = [e for e in trace if e.get("event") == "retrieval"]
    if hits and hits[0].get("memory_hits"):
        meta += f" · 记忆命中 {hits[0]['memory_hits']} 条"
    say(meta + f"）{RESET}")
    return full, trace


def repl(session_id: str, show_trace_each_turn: bool = False) -> None:
    last_trace: list[dict] = []
    while True:
        try:
            line = input(f"{BOLD}你 >{RESET} ").strip()
        except (EOFError, KeyboardInterrupt):
            say("\n下次再聊呀，伙伴♪")
            return

        if not line:
            continue

        if line.startswith("/"):
            command, _, arg = line[1:].partition(" ")
            command = command.strip().lower()
            if command in ("quit", "exit", "q"):
                say("下次再聊呀，伙伴♪")
                return
            if command == "help":
                say("/new  /list  /use <id>  /clear  /trace  /quit")
            elif command == "new":
                session_id = pick_session(prefer_last=False)
                say(f"{DIM}已切到新会话 {session_id}{RESET}")
            elif command == "list":
                print_sessions()
            elif command == "use":
                target = arg.strip()
                if target and store.session_exists(target, owner=OWNER):
                    session_id = target
                    say(f"{DIM}已切到会话 {session_id}{RESET}")
                else:
                    say(f"{DIM}没有这个会话（用 /list 看看有哪些）{RESET}")
            elif command == "clear":
                removed = store.clear_messages(session_id)
                say(f"{DIM}已清空 {removed} 条消息（会话保留）{RESET}")
            elif command == "trace":
                show_trace(last_trace)
            else:
                say(f"{DIM}没这个命令：/{command}（输入 /help 看用法）{RESET}")
            continue

        prompt_prefix()
        _, last_trace = one_turn(line, session_id)
        if show_trace_each_turn:
            show_trace(last_trace)


def main() -> int:
    parser = argparse.ArgumentParser(description="在终端里和昔涟聊天")
    parser.add_argument("message", nargs="*", help="只说一句就退出")
    parser.add_argument("--new", action="store_true", help="新开一条会话")
    parser.add_argument("--list", action="store_true", help="列出会话")
    parser.add_argument("--session", default=None, help="指定会话 id")
    parser.add_argument("--trace", action="store_true", help="显示执行轨迹")
    args = parser.parse_args()

    quiet_logs()

    if args.list:
        print_sessions()
        return 0

    session_id = pick_session(prefer_last=not args.new, session_id=args.session)

    # 只说一句
    if args.message:
        prompt = " ".join(args.message)
        say(f"{BOLD}你 >{RESET} {prompt}")
        prompt_prefix()
        _, trace = one_turn(prompt, session_id)
        if args.trace:
            show_trace(trace)
        return 0

    # 交互模式
    counts = rag.counts()
    memory_note = (
        f"长期记忆 {counts['memory']} 条"
        if config.long_term_memory_enabled()
        else "长期记忆：关闭"
    )
    say(f"{PINK}{BOLD}昔涟{RESET} {DIM}· 终端模式{RESET}")
    say(f"{DIM}   会话 {session_id} · {memory_note} · 数据 {config.SESSION_DB.name}{RESET}")
    say(f"{DIM}   输入 /help 看命令，/quit 退出{RESET}")
    say()

    if args.trace:
        # 进入前先打一次已有轨迹，方便查看
        show_trace(trace_log.read_events(session_id=session_id, limit=10))
        say()

    repl(session_id, show_trace_each_turn=args.trace)
    return 0


if __name__ == "__main__":
    sys.exit(main())
