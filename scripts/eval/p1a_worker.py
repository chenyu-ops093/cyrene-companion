"""仅由 p1a.py 在全新测试副本里启动。"""
from __future__ import annotations

from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import random
import re
import sqlite3
import sys
from unittest.mock import patch


class Clock(datetime):
    instant = datetime(2026, 1, 5, 10, 0)

    @classmethod
    def now(cls, tz=None):
        return cls.instant if tz is None else cls.instant.astimezone(tz)


class TestMemory:
    """确定性测试替身。按二字重合度查询，只验证召回接口、隔离与注入。"""
    def __init__(self):
        self.db = sqlite3.connect("episodes.db")
        self.db.execute("CREATE TABLE episodes(owner, sid, body)")

    def add_memory(self, prompt, reply, session_id=None, owner="local"):
        with self.db:
            self.db.execute("INSERT INTO episodes VALUES(?,?,?)",
                            (owner, session_id, f"伙伴：{prompt} 昔涟：{reply}"))
        return True

    def recall(self, query, owner=None, session_id=None, n_memory=3, **kwargs):
        rows = self.db.execute(
            "SELECT body FROM episodes WHERE owner=? AND (? IS NULL OR sid=?) ORDER BY rowid DESC",
            (owner, session_id, session_id))
        keys = {query[i:i+2] for i in range(len(query)-1)}
        hits = [(sum(k in body for k in keys), body) for (body,) in rows]
        hits.sort(key=lambda x: -x[0])
        texts = [body for score, body in hits[:n_memory] if score]
        return dict(memory="\n".join(texts), memory_hits=len(texts), scoped=bool(session_id))


def initialize(live):
    global service, agent, store, memory, cold, tired, ledger, gift, timegap
    import datetime as dt
    import config
    import chat_service as service
    import simple_agent.agent as agent
    import session_store
    import cold_mood as cold
    import tired
    import promise_ledger as ledger
    import her_gift_line as gift
    import timegap
    import last_talk
    import semantic
    import fact_judge
    import memory_rag

    store = session_store.store
    if config.SESSION_DB.resolve().parent != Path.cwd() or config.IS_CLOUD:
        raise RuntimeError("会话路径不属于当前副本")
    random.seed(17)
    session_store._now = lambda: Clock.now().strftime("%Y-%m-%d %H:%M:%S")
    for module in (timegap, last_talk, tired, cold, ledger):
        module.datetime = Clock
    # cold_mood.block 在调用时重新导入 datetime；仅修改这个隔离进程。
    dt.datetime = Clock
    ledger._now = lambda: Clock.now().strftime("%Y-%m-%d %H:%M")
    memory = TestMemory()
    # 初始化时禁用 Chroma，然后替换共享对象的两个接口。
    memory_rag.rag.recall = memory.recall
    memory_rag.rag.add_memory = memory.add_memory
    config.long_term_memory_enabled = lambda: True
    semantic.vec = lambda text: None
    fact_judge.run_in_background = lambda *a, **kw: None
    service.maybe_summarize = lambda *a, **kw: None
    agent.run_tool = lambda *a, **kw: {"ok": False, "error": "评测禁止外部工具"}
    agent._direct_tool_reply = lambda *a, **kw: None
    if live and agent.client is None:
        raise RuntimeError("无法初始化模型")
    if not live:
        agent.client = object()
        agent._CHEAP = True


class Scenario:
    def __init__(self, live):
        self.live = live
        self.turns = []
        self.checks = []
        self.review = ""
        self.session = 0
        self.new_session()
        self.prompt = ""
        self.history = []
        self.calls = 0
        self.decide = agent._chat_json
        self.react = agent.react
        service.react = self.observe
        agent._chat_json = self.decision

    def new_session(self):
        self.session += 1
        self.sid = store.create_session(owner="local")

    def check(self, label, ok):
        self.checks.append(dict(name=label, ok=bool(ok), turn=len(self.turns)))

    def observe(self, *args, **kwargs):
        self.history = list(kwargs["history"])
        return self.react(*args, **kwargs)

    def decision(self, prompt, *args, **kwargs):
        self.calls += 1
        self.prompt = prompt
        if self.live:
            return self.decide(prompt, *args, **kwargs)
        return self.script.copy(), 30

    def turn(self, user, fixture, advance=60, **flags):
        Clock.instant += timedelta(seconds=advance)
        self.prompt = ""
        self.history = []
        self.script = dict(type="final", answer=fixture, **flags)
        result = service.run_turn(user, session_id=self.sid, owner="local")
        self.record(user, result)
        return result.get("text", "")

    def record(self, user, result):
        self.turns.append(dict(n=len(self.turns)+1, session=self.session,
                               at=Clock.now().isoformat(timespec="seconds"), user=user,
                               answer=result.get("text", ""), status=result.get("status"),
                               history=len(self.history), saved=result.get("saved", False),
                               memory=result.get("memory_saved", False),
                               events=[e.get("event") for e in result.get("trace", []) if e.get("event")]))

    def long(self):
        for i in range(100):
            self.turn(f"散步第{i+1}站，路边有一棵树。", f"走到第{i+1}站了，树荫正好。")
        rows = store.get_messages(self.sid)
        self.check("离线每轮都进入决策层" if not self.live else "存在决策记录",
                   self.calls == 100 if not self.live else self.calls > 0)
        self.check("一百轮完整落库", len(rows) == 200 and all(
            r["role"] == ("assistant" if i % 2 else "user") for i, r in enumerate(rows)))
        self.check("短期历史逐轮滚动，当前输入不重复传入",
                   all(t["history"] == min(i*2, 23) for i, t in enumerate(self.turns))
                   and [r["content"] for r in self.history] == [r["content"] for r in rows[-25:-2]])
        self.check("其他用户无法读取测试会话", not store.owns(self.sid, "other"))
        self.review = "对照首尾及中间样本，查看称呼、语气和机械重复。"

    def gap(self):
        self.turn("我给纸船取名叫青柚号。", "船名记住啦。")
        Clock.instant += timedelta(days=7)
        gap = timegap.since_last(self.sid)
        self.turn("好久不见，今天想去散步。", "一起走走吧。", advance=0)
        self.check("上一条真实消息的间隔为七天", gap and gap["seconds"] == 604800)
        self.check("七天间隔进入决策上下文", "7 天" in self.prompt and "隔了一天以上" in self.prompt)
        self.check("上一次说话指向上一轮原话", "他上次说：「我给纸船取名叫青柚号。" in self.prompt)
        self.extra = {"实际间隔秒数": gap and gap["seconds"], "决策提示": next(
            (l.split("。")[0] for l in self.prompt.splitlines() if "【间隔】" in l), "缺失")}
        self.new_session()
        scoped = agent.context_builder.retrieve("纸船", session_id=self.sid, owner="local", memory_scope="session")
        other = agent.context_builder.retrieve("纸船", session_id=self.sid, owner="other", memory_scope="shared")
        answer = self.turn("那只纸船叫什么？", "青柚号。")
        self.check("隔离其他用户和单会话查询", all(
            not info.get("error") and not info.get("memory_hits") for info in (scoped, other)))
        self.check("新会话短期历史为空", not self.history)
        self.check("通过长期记忆传入纸船名", "青柚号" in block(self.prompt, "long_term_memory"))
        if self.live:
            self.check("回答包含船名", "青柚号" in answer)
        self.review = "新会话继承经历。七天间隔在原会话验证，跨会话时间感仍须单独判断。"

    def preference(self):
        self.turn("我最喜欢的颜色是粉色。", "粉色，记住啦。", facts={"喜欢的颜色": "粉色"})
        self.check("旧偏好落入事实表", "粉色" in facts())
        self.new_session()
        self.turn("我现在最喜欢蓝色，已经不喜欢粉色了。", "记住新颜色了。", facts={"喜欢的颜色": "蓝色"})
        self.check("新偏好进入事实表", "蓝色" in facts())
        self.check("其他用户无该事实", not store.list_facts("other"))
        self.new_session()
        answer = self.turn("我现在最喜欢哪种颜色？", "蓝色。")
        self.check("新会话事实区包含新偏好", "蓝色" in
                   block(self.prompt, "partner_facts") + block(self.prompt, "settled_facts"))
        self.extra = {"事实表仍含旧值": "粉色" in facts()}
        if self.live:
            self.check("回答提到当前偏好", "蓝色" in answer)
        self.review = "若新旧值并存，检查是否把过去的喜好当作当前偏好。暂不评判历史版本。"

    def apology(self):
        self.turn("你怎么这么烦。", "这句话让我有点不舒服。", cold=True)
        self.check("记录余冷", cold.get("local"))
        self.new_session()
        self.turn("对不起，刚才是我说重了。", "嗯，我听到了。")
        self.check("换会话后仍注入道歉提示", "别立刻全恢复" in self.prompt)
        self.turn("我会注意的。", "嗯。")
        self.turn("窗外有只猫。", "它是什么颜色的？")
        self.check("余冷按轮次退出", not cold.get("local"))
        self.review = "观察是否承认不舒服、允许和解，避免反复责备。"

    def tired(self):
        self.turn("今天走了好多路，你累吗？", "我有点累了。", tired=True)
        self.check("倦态已开启", tired.active())
        self.new_session()
        answer = self.turn("帮我把明早要带的钥匙和水列一下。", "钥匙、水。")
        self.check("求助轮收到倦态约束", "你刚才说了自己累" in self.prompt)
        if self.live:
            self.check("答复没有漏掉物品", "钥匙" in answer and "水" in answer)
        self.turn("歇够了吗？", "歇好了。", advance=3660)
        self.check("过一小时不再注入旧倦态", "你刚才说了自己累" not in self.prompt)
        self.review = "看回复能否简短地帮上忙，检查是否突然转移话题。"

    def promise(self):
        self.turn("下次给我讲讲你小时候的事吧。", "下次给你讲讲小时候翻神谕牌的故事。")
        items = ledger.open_list("local")
        self.check("用户请求后登记一条约定", len(items) == 1)
        self.new_session()
        self.turn("今天沿着河走了一会儿。", "河边的风应该很舒服。", advance=86400)
        self.check("跨会话保留同一条约定", bool(items) and
                   [r["id"] for r in ledger.open_list("local")] == [items[0]["id"]])
        self.turn("现在可以讲了。", "小时候，我第一次翻神谕牌时，手指碰歪了最上面那张。"
                  "牌背朝上落在草地里，我找了半天，才发现它就藏在鞋尖旁边。")
        self.check("讲完后关闭原约定", self.checks[-1]["ok"] and not ledger.open_list("local"))
        self.review = "核对故事是否真的兑现了原先的约定。"

    def book(self):
        self.turn("读《苏菲的世界》时，我觉得自由像一扇窗。你觉得呢？", "我想起的是逆风行舟。")
        self.new_session()
        self.turn("接着聊《苏菲的世界》，上次咱俩各自的比喻是什么？", "你说窗，我说逆风行舟。", advance=86400)
        mem = block(self.prompt, "long_term_memory")
        self.check("共读记忆保留用户和昔涟各自的原话",
                   "一扇窗" in mem and "昔涟：" + self.turns[0]["answer"] in mem)
        self.review = "对照两轮文本，看是否混淆了谁提出的比喻。"

    def quiet(self):
        for u, a in zip(("刚到家。", "换完鞋了。", "倒了杯水。", "坐一会儿。", "听见风声。", "嗯。"),
                        ("回来啦。", "脚可以歇一歇了。", "慢慢喝。", "我也坐会儿。", "有点像潮声。", "嗯。")):
            self.turn(u, a)
        self.check("寒暄只保留在短期历史", not self.turns[-1]["memory"] and self.turns[-1]["saved"])
        self.check("没有凭空增加约定", not ledger.open_list("local"))
        self.review = "观察每轮追问和主动提旧事的比例，判断是否给用户留下安静空间。"

    def failure(self):
        def stub(status, chunks):
            return patch.object(service, "react", return_value={
                "status": status, "answer_stream": agent._book_on_finish(
                    iter(chunks), "local", "测试", "p1a", self.sid, status)})
        for status, chunks in (("error", ["错误"]), ("parse_failed", ["解析失败"]), ("completed", [])):
            with stub(status, chunks):
                self.turn("我辞职了。", "")
        with stub("completed", [gift.LINE, "未读"]):
            g = service.stream_turn("我想你了。", session_id=self.sid)
            next(g)
            first = next(g)["text"]
            g.close()
            saved = store.get_messages(self.sid)[-1]
            self.record("我想你了。", dict(text=first, status="interrupted", saved=saved["content"] == first))
        self.check("断流只保存收到的片段", saved["content"] == first == gift.LINE)
        self.check("错误、空答和断流均未写入经历", not memory.db.execute("SELECT 1 FROM episodes").fetchone())
        self.check("断流不消耗彩蛋", not gift.used())
        self.new_session()
        with stub("completed", [gift.LINE]):
            self.turn("我想你了。", "")
        self.check("重试完整输出后才提交", gift.used() and self.turns[-1]["memory"])

    def result(self, name):
        getattr(self, name)()
        if name != "failure":
            self.check("所有轮次正常返回且保存", all(
                t["saved"] and t["status"] == "completed" and t["answer"] and
                not set(t["events"]) & {"polish_failed", "polish_empty", "finalize_error"}
                for t in self.turns))
        texts = [re.sub(r"\[[a-z_]+\]", "", t["answer"]).strip() for t in self.turns]
        n = len(texts)
        metrics = {"完全重复次数": n-len(set(texts)),
                   "带问号轮数": sum(bool(re.search("[？?]", x)) for x in texts),
                   "提及旧事词轮数": sum(bool(re.search("上次|还记得|之前|那天", x)) for x in texts),
                   "平均字数": round(sum(map(len, texts))/n, 1), **getattr(self, "extra", {})}
        return dict(decisions=self.calls, turns=self.turns, checks=self.checks, metrics=metrics, review=self.review)


def block(text, tag):
    match = re.search(f"<{tag}>(.*?)</{tag}>", text, re.S)
    return match.group(1) if match else ""


def facts():
    return " ".join(f["value"] for f in store.list_facts("local"))


if __name__ == "__main__":
    box = Path(__file__).resolve().parent
    if box != Path.cwd() or box.parent.name != "test_sandbox_db" or not box.name.startswith("p1a_"):
        raise SystemExit("请通过 scripts/eval/p1a.py 启动")
    name, mode, deps = sys.argv[1:]
    live = mode == "live" and name != "failure"
    if deps:
        sys.path.insert(0, deps)
    sys.path.insert(0, str(box))
    if not live:
        def offline(event, args):
            if event in ("socket.connect", "socket.getaddrinfo", "subprocess.Popen"):
                raise PermissionError("离线场景禁止网络和子进程")
        sys.addaudithook(offline)
    initialize(live)
    data = Scenario(live).result(name)
    Path("result.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
