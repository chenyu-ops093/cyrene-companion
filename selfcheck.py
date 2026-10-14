"""离线自检脚本：不联网、不调用大模型，验证重构后的关键路径。

用法：
    python selfcheck.py

它会：
1. 把聊天记录 / 总结 / trace / 向量库全部指向临时目录（绝不碰你的真实数据与 .env）；
2. 逐项验证工具、路径防护、贴纸、解析、trace、记忆读写、上下文拼装、异常兜底；
3. 最后打印一张 PASS/FAIL 清单，全绿时退出码为 0。
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="xilian_selfcheck_"))

import config  # noqa: E402

# ---- 把可变路径指向临时目录 ----
config.CHAT_HISTORY_FILE = TMP / "chat_history.json"
config.SUMMARY_FILE = TMP / "summaries.json"
config.SUMMARY_LOG_FILE = TMP / "summaries_v2.json"
config.MEMORY_STATE_FILE = TMP / "memory_state.json"
config.CHROMA_DIR = TMP / "chroma_db"

import trace_log  # noqa: E402

trace_log.TRACE_PATH = TMP / "trace.jsonl"

RESULTS: list[tuple[str, str, str]] = []


class SkipCheck(Exception):
    """环境不具备时跳过某一项（例如向量库不可用）。"""


def check(name: str):
    def deco(fn):
        try:
            fn()
            RESULTS.append((name, "PASS", ""))
        except SkipCheck as exc:
            RESULTS.append((name, "SKIP", str(exc)))
        except AssertionError as exc:
            RESULTS.append((name, "FAIL", str(exc)))
        except Exception as exc:  # noqa: BLE001
            RESULTS.append((name, "ERROR", f"{type(exc).__name__}: {exc}"))
        return fn

    return deco


# ===================== 1. 文本工具 =====================
import text_utils  # noqa: E402


@check("text_utils: 贴纸替换（含 surprise 别名）")
def _():
    html = text_utils.replace_stickers("好耶[happy]")
    assert "data:image/png;base64" in html, "happy 没有替换成图片"
    assert "[happy]" not in html
    html2 = text_utils.replace_stickers("惊喜[surprise]")
    assert "data:image/png;base64" in html2, "[surprise] 没有通过别名命中 superise.png"
    assert text_utils.replace_stickers("[nope_not_exist]") == "[nope_not_exist]"
    assert text_utils.strip_sticker_codes("你好[happy]") == "你好"


@check("text_utils: 思考块过滤 / JSON 解析")
def _():
    assert text_utils.strip_thinking("<think>内心戏</think>你好") == "你好"
    assert text_utils.strip_thinking("<think>没闭合") == ""
    obj = text_utils.parse_first_json_object('```json\n{"type":"final","answer":"好"}\n```')
    assert obj.get("answer") == "好", obj
    obj2 = text_utils.parse_first_json_object('前言 <think>x</think> {"type":"tool","tool":"get_time","args":{}} 尾巴')
    assert obj2.get("tool") == "get_time", obj2
    try:
        text_utils.parse_first_json_object("这里没有 JSON")
    except ValueError:
        pass
    else:
        raise AssertionError("没有 JSON 时应当抛 ValueError")


@check("text_utils: 流式思考块跨 chunk")
def _():
    stripper = text_utils.ThinkStripper()
    out = ""
    for piece in ["<thi", "nk>内心", "戏</thi", "nk>你", "好呀"]:
        out += stripper.feed(piece)
    out += stripper.flush()
    assert out == "你好呀", repr(out)


@check("text_utils: TTS 文本清洗")
def _():
    cleaned = text_utils.strip_markdown_for_tts("看这里[点人家听网易云 ♪](https://music.163.com/x) 好耶[happy]")
    assert "http" not in cleaned and "happy" not in cleaned and "点人家听网易云" in cleaned, cleaned


# ===================== 2. 工具 =====================
import simple_agent.agent as agent  # noqa: E402


@check("工具: calculator 安全求值")
def _():
    assert agent.calculator("23*17+9")["result"] == 400
    assert agent.calculator("(1+2)*3")["result"] == 9
    assert agent.calculator("9**9**9")["ok"] is False, "指数炸弹没有被拦住"
    assert agent.calculator("1/0")["ok"] is False
    assert agent.calculator("__import__('os')")["ok"] is False


@check("工具: read_file 目录穿越防护")
def _():
    assert agent.read_file("test.txt")["ok"] is True, "读不到 data/test.txt"
    for bad in ["../.env", "..\\..\\.env", "/etc/passwd", "C:/Windows/win.ini", "", ".."]:
        result = agent.read_file(bad)
        assert result.get("ok") is False, f"{bad!r} 居然被读取了：{result}"
    assert agent.read_file("nope.txt")["error"] == "file_not_found"


@check("工具: get_time 正常返回")
def _():
    result = agent.get_time()
    assert result["ok"] is True and len(result["time"]) == 19


@check("工具: run_tool 参数校验与未知工具")
def _():
    assert agent.run_tool("get_time", {})["ok"] is True
    assert agent.run_tool("get_time", {"unexpected": 1})["ok"] is False
    assert agent.run_tool("no_such_tool", {})["error"] == "unknown_tool"
    assert agent.run_tool("calculator", {"expression": "1+1"})["result"] == 2
    assert agent.run_tool("calculator", {})["error"] == "invalid_args"


# ===================== 3. trace =====================
@check("trace: 每轮都有记录")
def _():
    turn_id = trace_log.new_turn_id()
    trace_log.log_event({"event": "turn_start", "task": "自检"}, turn_id=turn_id)
    trace_log.log_event({"event": "turn_end", "status": "completed"}, turn_id=turn_id)
    lines = trace_log.TRACE_PATH.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2, lines
    records = [json.loads(x) for x in lines]
    assert all(r["turn_id"] == turn_id for r in records)
    assert records[0]["event"] == "turn_start" and records[1]["event"] == "turn_end"


# ===================== 4. 记忆 =====================
@check("长期记忆: 写入/去重/检索")
def _():
    import memory_rag

    rag = memory_rag.rag  # 用全局单例（路径已指向临时目录）
    if not rag.ready:
        raise SkipCheck(f"向量库不可用：{rag.error}")
    assert rag.add_memory("伙伴喜欢粉色", "人家记住啦♪") is True
    assert rag.add_memory("伙伴喜欢粉色", "人家记住啦♪") is False, "重复内容没有被去重"
    assert rag.counts()["memory"] == 1
    hit = rag.recall("我喜欢什么颜色", n_memory=3, n_lore=2)
    assert hit["memory_hits"] >= 1, hit
    assert "伙伴喜欢粉色" in hit["memory"]


@check("中期记忆: 兼容旧文件 + 去掉 think")
def _():
    import summary_manager as sm

    config.SUMMARY_FILE.write_text(
        json.dumps(["<think>内心戏</think>旧总结内容"], ensure_ascii=False), encoding="utf-8"
    )
    config.SUMMARY_LOG_FILE.unlink(missing_ok=True)
    text = sm.get_recent_summaries(3)
    assert "旧总结内容" in text and "think" not in text, text
    assert sm.summaries_count() == 1
    assert sm.save_summaries([{"text": "新的总结"}]) is True
    assert "新的总结" in sm.get_recent_summaries(3)
    assert sm.maybe_summarize([{"role": "user", "content": "hi"}], every=99) is None


# ===================== 5. 上下文 =====================
@check("上下文: 六层结构完整、人设文案保留")
def _():
    import context_builder as cb

    fake_recall = lambda *a, **k: {  # noqa: E731
        "memory": "\n【与伙伴的记忆碎片】\n伙伴：我喜欢粉色\n---\n",
        "lore": "\n【关于昔涟的回忆与故事设定】\n翁法罗斯\n---\n",
        "memory_hits": 1,
        "lore_hits": 1,
    }
    cb.rag.recall = fake_recall
    builder = cb.ContextBuilder()
    prompt = builder.build(
        task="我喜欢什么颜色",
        history=[{"role": "user", "content": "在吗"}],
        observations=[{"ok": True}],
        tool_desc="- get_time: 获取当前时间。",
    )
    for token in ["<system>", "</system>", "<summary>", "<long_term_memory>", "<lore>", "<history>", "<tool_observations>", "<task>"]:
        assert token in prompt, f"缺少 {token}"
    assert "{tool_desc}" not in prompt, "tool_desc 没有被替换"
    assert "你最喜欢的颜色是樱花般的粉色" in prompt, "人设文案被改动了"
    assert "get_time: 获取当前时间" in prompt
    assert "昔涟" in prompt


# ===================== 6. 容错 =====================
@check("agent.react: 没有 API Key 时优雅降级")
def _():
    saved = agent.client
    agent.client = None
    try:
        result = agent.react("现在几点了呀？", history=[])
    finally:
        agent.client = saved
    assert result["status"] == "error", result["status"]
    text = "".join(result["answer_stream"])
    assert text, "降级时也必须返回一段话"
    events = [r.get("event") for r in result["trace"]]
    assert "turn_start" in events and "turn_end" in events, events


@check("agent.react: 决策结构归一化")
def _():
    assert agent._normalize_decision({"type": "tool", "tool": "get_time", "args": {}})[0] == "tool"
    assert agent._normalize_decision({"action": "call", "tool_name": "get_time"})[1] == "get_time"
    assert agent._normalize_decision({"tool": "get_time"})[0] == "tool"
    assert agent._normalize_decision({"type": "final", "answer": "好呀"})[3] == "好呀"
    assert agent._normalize_decision({"content": "好呀"})[0] == "final"
    kind, name, args, _ = agent._normalize_decision(
        {"type": "tool", "tool": "calculator", "arguments": '{"expression": "1+1"}'}
    )
    assert kind == "tool" and args == {"expression": "1+1"}, args


@check("app.py / 其他脚本: 语法可编译")
def _():
    import py_compile

    for name in ["app.py", "config.py", "trace_log.py", "text_utils.py", "ui_styles.py",
                 "memory_rag.py", "summary_manager.py", "context_builder.py", "selfcheck.py",
                 "simple_agent/agent.py", "run_eval.py", "ingest_lore.py", "view_memory.py"]:
        py_compile.compile(str(config.BASE_DIR / name), doraise=True)


# ===================== 汇总 =====================
def main() -> int:
    width = max(len(name) for name, _, _ in RESULTS)
    print("\n" + "=" * (width + 18))
    print("昔涟项目 离线自检报告")
    print("=" * (width + 18))
    failed = 0
    for name, status, detail in RESULTS:
        if status == "FAIL":
            failed += 1
        print(f"{status:5} | {name.ljust(width)} | {detail}")
    total = len(RESULTS)
    print("-" * (width + 18))
    print(f"共 {total} 项；PASS {sum(1 for _, s, _ in RESULTS if s == 'PASS')}，"
          f"SKIP {sum(1 for _, s, _ in RESULTS if s == 'SKIP')}，FAIL/ERROR {failed}")
    print(f"临时目录：{TMP}")

    shutil.rmtree(TMP, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(2)
