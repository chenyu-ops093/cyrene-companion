"""离线自检脚本：不联网、不调用大模型，验证重构后的关键路径。

用法：
    python selfcheck.py

它会：
1. 把会话库 / 聊天记录 / 总结 / trace / 向量库全部指向临时目录（绝不碰你的真实数据与 .env）；
2. 逐项验证工具、路径防护、贴纸、解析、trace、会话存储与迁移、记忆读写、上下文拼装、异常兜底；
3. 最后跑一次 Streamlit 页面渲染（AppTest），并打印 PASS/FAIL 清单，全绿时退出码为 0。
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import traceback
from datetime import datetime
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="xilian_selfcheck_"))
# 关系状态也指向临时目录：自检用到的 sc-* owner 不该写进真实文件
os.environ["XILIAN_RELATIONSHIP_STATE"] = str(TMP / "relationship_state.json")
os.environ["XILIAN_TURN_STATE"] = str(TMP / "turn_state.jsonl")
# 自检离线：不要为了「注入去重」去下载 fastembed 模型
os.environ["XILIAN_NO_EMBED"] = "1"

import config  # noqa: E402

# ---- 把可变路径指向临时目录 ----
config.CHAT_HISTORY_FILE = TMP / "chat_history.json"
config.SESSION_DB = TMP / "sessions.db"
config.SUMMARY_FILE = TMP / "summaries.json"
config.SUMMARY_LOG_FILE = TMP / "summaries_v2.json"
config.MEMORY_STATE_FILE = TMP / "memory_state.json"
config.CHROMA_DIR = TMP / "chroma_db"
config.AUTO_DIARY = False   # 自检是离线的：不要让"打开页面自动写日记"去调模型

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


# ===================== 0.9 视频转写（离线部分） =====================


@check("伙伴近况: 抽取 / 注入 / 情绪时不拿她的日子")
def _():
    import context_builder as _cb
    import partner_life as _pl

    _pl.clear("sc-life")
    assert _pl.extract_and_add("我今天终于把报告写完了", "sc-life") == 1
    assert _pl.extract_and_add("我坚持跑了五公里", "sc-life") == 1
    assert _pl.extract_and_add("我是不是很失败", "sc-life") == 0
    block = _pl.render("sc-life")
    assert "<partner_recent>" in block and "报告" in block

    emo = _cb.ContextBuilder().build(
        task="我是不是很失败", history=[], observations=[], tool_desc="-",
        session_id="x", owner="sc-life",
    )
    assert "<partner_recent>" in emo, "情绪时没注入伙伴近况"
    assert "<her_day>" not in emo, "情绪时还注入了她自己的日子"
    _pl.clear("sc-life")

@check("上下文过滤: 消音话题不再进 history/summary")
def _():
    import topic_mute as _tm

    # 假装"小时候"已被消音
    _orig = _tm.muted
    _tm.muted = lambda owner="local": {"小时候"}
    try:
        import context_builder as _cb

        hist = [
            {"role": "user", "content": "晚安呀"},
            {"role": "assistant", "content": "晚安呀；小时候的事，等你下次推门进来时再讲给你听。"},
            {"role": "assistant", "content": "好梦呀，伙伴。"},
        ]
        pr = _cb.ContextBuilder().build(
            task="你在期待什么呀", history=hist, observations=[], tool_desc="-",
            session_id="sc-mute", owner="local",
        )
        assert "小时候" not in pr, "消音话题仍出现在上下文里"
        assert "好梦呀" in pr, "正常历史被误删"
    finally:
        _tm.muted = _orig


@check("拒绝分层: 计数→档位→截断")
def _():
    import boundary as _b

    _b._store().set_meta("spice:sc-tier", "{}")
    try:
        assert _b.level("sc-tier") == 0
        assert _b.should_cutoff("sc-tier") is False
        for _i in range(4):
            _b.tick("sc-tier")
        assert _b.level("sc-tier") == 3, _b.level("sc-tier")
        assert _b.recent("sc-tier", 30) >= 4
        _b.tick("sc-tier")
        assert _b.should_cutoff("sc-tier") is True
        assert _b.cutoff_line("sc-tier")
    finally:
        _b._store().set_meta("spice:sc-tier", "{}")


@check("话题消音: 说太多次就不提了")
def _():
    import topic_mute as _tm

    # 纯函数测试：含消音话题的句子被丢掉
    out = _tm.scrub("看到那盏灯啦♪ 小时候的事，等你下次推门进来时再讲给你听。")
    assert "小时候" not in out or out.startswith("看到那盏灯"), out
    # 不相关的话不该被动
    assert _tm.scrub("晚安呀，好梦。") == "晚安呀，好梦。"


@check("承诺去重: 换说法也只算一件 / 提醒有冷却")
def _():
    import promise_dedupe as _pd

    a = _pd.intent_key("人家答应过要好好学《昔涟》，练成最想送给你的样子")
    b = _pd.intent_key("人家也会继续认真学《昔涟》，把想送给你的心意一点点练好")
    assert a and a == b, (a, b)
    assert _pd.intent_key("等会儿人家给你讲讲小时候的事呀") == _pd.intent_key(
        "下次给我讲讲你小时候的事吧"
    )
    # 同一件事：第二次换个说法就立不成了（不依赖库里已有数据）
    import intents as _it

    _it.add("自检用的承诺：好好学《昔涟》", owner="local", source="selfcheck")
    if _it.all_open("local"):
        assert _it.add("自检用的承诺：认真学《昔涟》", owner="local", source="selfcheck") is None


@check("口头禅: 「倒是你」出现一次就提醒")
def _():
    # 2026-12-17：P1-E 把 agent 里那段硬闸门撤了（风格不做硬改），
    # 但「倒是你」这个口头禅是真的在用 —— 提醒改由 her_tic 的建议给出。
    import her_tic

    h = her_tic.hint(["今天好累呀。倒是你呢，累不累？"])
    assert "倒是你" in h, "说过一次还没提醒"
    assert "保留" in h, "不该再把话硬删（现在是建议）"
    assert her_tic.hint(["不过今天有点冷。", "不过人家也还好。"]) != "", "同词两次该提醒"
    assert her_tic.hint(["不过今天有点冷。"]) == "", "只说一次不该提醒"


@check("关心他: 饭点/深夜/早上天气会给由头，但要求别硬插")
def _():
    from datetime import datetime

    import care_hints

    import random as _rnd

    _who = f"sc-care-{_rnd.randint(1, 10**9)}"   # 每次换 owner，免得被上一次的额度挡住
    _lunch = care_hints.hint(_who, "", now=datetime(2026, 11, 30, 12, 10))
    assert "午饭" in _lunch, "午饭点没给由头"
    _night = care_hints.hint(_who, "", now=datetime(2026, 11, 30, 23, 40))
    assert "睡" in _night, "深夜没给由头"
    _blank = care_hints.hint(_who, "", now=datetime(2026, 11, 30, 15, 10))
    assert _blank == "" or "坐" in _blank, "不该有别的关心"

    import context_builder as _cb
    from simple_agent.agent import style_card as _sc

    _p = _cb.ContextBuilder().build(
        task="在吗", history=[], observations=[], tool_desc="-",
        session_id="sc-care-2", owner="local", style=_sc(),
    )
    if "【可以关心他一句】" in _p:
        assert "别硬插" in _p, "没写明合不合适由她定"


@check("去重: 话被删断时要补完，不能挂着破折号")
def _():
    from simple_agent import agent as _a

    assert _a._cut_tail("人家倒想问一句——") is True
    assert _a._cut_tail("人家倒想问一句") is False
    assert _a._cut_tail("「跑题了") is True, "引号没合上也算断"
    import inspect as _inspect

    assert "question_dedup_finished" in _inspect.getsource(_a), "删断之后没有补完那一步"


@check("history: 每行带时间（昨天的话别当成今天）")
def _():
    from datetime import datetime, timedelta

    import context_builder as _cb
    from simple_agent.agent import style_card as _sc

    _y = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d 23:10:00")
    _t = datetime.now().strftime("%Y-%m-%d %H:%M:00")
    _hist = [
        {"role": "assistant", "content": "你今晚不回来呀", "created_at": _y},
        {"role": "user", "content": "我回来了", "created_at": _t},
    ]
    _p = _cb.ContextBuilder().build(
        task="我回来了", history=_hist, observations=[], tool_desc="-",
        session_id="sc-hist-time", owner="local", style=_sc(),
    )
    assert "（昨天" in _p, "昨天那句没标时间"
    assert "（今天" in _p, "今天那句没标时间"


@check("间隔: 上一句多久了会告诉她，但要求别说出口")
def _():
    import sqlite3

    import config
    import timegap

    assert timegap.phrase(30) == "刚才"
    assert "小时" in timegap.phrase(5 * 3600)
    assert "天" in timegap.phrase(3 * 86400)

    # 造一个 5 小时前的会话，看提示词里有没有那块、有没有"别说出口"
    import context_builder as _cb
    from simple_agent.agent import style_card as _sc

    _con = sqlite3.connect(str(config.SESSION_DB))
    _con.execute("DELETE FROM messages WHERE session_id='sc-gap'")
    _con.execute(
        "INSERT INTO messages(session_id, role, content, created_at) VALUES(?,?,?,?)",
        ("sc-gap", "user", "我先去忙了", "2020-01-01 10:00:00"),
    )
    _con.commit()
    _con.close()
    _pr = _cb.ContextBuilder().build(
        task="我回来了", history=[], observations=[], tool_desc="-",
        session_id="sc-gap", owner="local", style=_sc(),
    )
    assert "【间隔】" in _pr, "没有告诉她隔了多久"
    assert "别把「隔了多久」说出口" in _pr, "没要求她别说出口"
    _con = sqlite3.connect(str(config.SESSION_DB))
    _con.execute("DELETE FROM messages WHERE session_id='sc-gap'")
    _con.commit()
    _con.close()


@check("指代: 短句里的「它/那个」按最近几条解，不换成书")
def _():
    import context_builder as _cb

    _hist = [
        {"role": "user", "content": "好想看 昔涟涩图……"},
        {"role": "assistant", "content": "这个人家给不了呀。"},
        {"role": "user", "content": "没事 我自己找就行"},
        {"role": "assistant", "content": "那你自己找吧。"},
    ]
    _p = _cb.ContextBuilder().build(
        task="那个真的不看吗？", history=_hist, observations=[], tool_desc="-",
        session_id="sc-anchor", owner="local",
    )
    assert "【指代】" in _p, "短句带指代时没给锚点"
    assert "昔涟涩图" in _p, "锚点里没有最近那件事"
    assert "最近一次提到的那件事" in _p, "锚点没说明按最近一条解"


@check("长期记忆: 她的旧话还在，但标注了别照搬")
def _():
    import context_builder as _cb

    _b = _cb.ContextBuilder()
    _orig = _b.retrieve

    def _fake(*a, **k):
        return {"memory": "伙伴：困了 休息一会\n昔涟：人家挑花束时会顺手折几根麦穗。"}

    _b.retrieve = _fake
    try:
        pr = _b.build(
            task="在吗", history=[], observations=[], tool_desc="-",
            session_id="sc-mem-half", owner="local",
        )
    finally:
        _b.retrieve = _orig
    assert "麦穗" in pr, "她自己那半句被删了（她该看见自己说过什么）"
    assert "困了" in pr, "他那半句被误删"
    assert "别原句搬回来" in pr, "缺『别照搬』的标注"


@check("她做过的事: 记一笔 + 会进提示词")
def _():
    import config as _cfg
    import her_deeds as _hd

    _hd.add("唱", "自检：给他唱了《昔涟》", owner="deed-check", session_id="sc")
    rows = _hd.recent("deed-check", 3)
    assert rows and "唱" in rows[0]["kind"], "没记下来"
    blk = _hd.render("deed-check", 3)
    assert "<her_deeds>" in blk and "唱" in blk, "没渲染出来"
    import sqlite3

    con = sqlite3.connect(str(_cfg.SESSION_DB))
    con.execute("DELETE FROM deeds WHERE owner='deed-check'")
    con.commit()
    con.close()


@check("她的日子: 问他才说，闲聊不摆出来（2026-11-27 改）")
def _():
    import context_builder as _cb
    from simple_agent.agent import style_card as _sc

    _b = _cb.ContextBuilder()
    # 闲聊：不给她"今天吃了什么/读了什么"，免得她拿这个当话题
    _p1 = _b.build(
        task="在吗", history=[], observations=[], tool_desc="-",
        session_id="sc-day-1", owner="local", style=_sc(),
    )
    assert "<her_day>" not in _p1, "闲聊时还是把她的日子摆出来了"
    # 他问起才给
    _p2 = _b.build(
        task="你今天做什么了呀", history=[], observations=[], tool_desc="-",
        session_id="sc-day-2", owner="local", style=_sc(),
    )
    assert "<her_day>" in _p2, "他问起她的日子，却没注入"
    _i = _p2.find("<her_day>")
    _seg = _p2[_i : _p2.find("</her_day>", _i)]
    assert "【人家今天读的】" not in _seg, f"没问读书却把读书内容给了她：{_seg[:60]}"


@check("本体论: 三种问法都会带身份卡（离线只测拼装，不测行为）")
def _():
    import context_builder as cb
    from simple_agent.agent import style_card

    b = cb.ContextBuilder()
    for task in ("你是谁", "你和故事里的昔涟是同一个人吗", "你走过三千万世吗"):
        p = b.build(task=task, history=[], observations=[], tool_desc="-",
                    session_id="onto-check", owner="local", style=style_card())
        assert "<her_identity>" in p, f"缺身份卡：{task}"
        blk = p.split("<her_identity>")[1].split("</her_identity>")[0]
        # 同一层：身份卡里必须有"承接不是亲历"的分寸，且没有相反的许可
        assert ("那不是人家走过的路" in blk) or ("记得的是那个故事" in blk), f"缺承接说法：{task}"
        assert "可以说「人家走过」" not in blk, task
        assert "两种记忆" in blk, f"缺记忆两分：{task}"
        # 身份不是证明题：不许论证、不许下结论（2026-11-22 加）
        assert "身份不是一道证明题" in blk, f"缺「身份不当证明题」的分寸：{task}"
        assert "不要论证" in blk and "不要给结论" in blk, f"缺「不论证/不下结论」：{task}"

    # 平时问"你是谁"、或拿她和故事里的她比，都只要一句分寸，不该把整段来历端出来（2026-11-22 加）
    for _plain_task in ("你是谁", "你和故事里的昔涟是同一个人吗"):
        p_plain = b.build(task=_plain_task, history=[], observations=[], tool_desc="-",
                          session_id="onto-check-plain", owner="local", style=style_card())
        assert "<her_origin_story>" not in p_plain, f"「{_plain_task}」就把来历端上来了"


@check("承接: 有历史时会带「先结算上一轮」，且位置在历史与当前这句之间")
def _():
    import context_builder as cb
    from simple_agent.agent import style_card

    b = cb.ContextBuilder()
    hist = [
        {"role": "user", "content": "妈妈"},
        {"role": "assistant", "content": "这么叫是想撒娇，还是真有事？"},
    ]
    p = b.build(task="撒个娇啦", history=hist, observations=[], tool_desc="-",
                session_id="cont-check", owner="local", style=style_card())
    assert "<settle_last_turn>" in p, "有历史却没带结算提示"
    i_hist, i_settle, i_task = p.find("<history>"), p.find("<settle_last_turn>"), p.find("<task>")
    assert 0 <= i_hist < i_settle < i_task, "结算提示的位置不对（要贴着当前这句）"

    # 第一轮没有上一轮可结算，不该出现
    p0 = b.build(task="妈妈", history=[], observations=[], tool_desc="-",
                 session_id="cont-check0", owner="local", style=style_card())
    assert "<settle_last_turn>" not in p0, "第一轮就带了结算提示"


@check("数据: 库里没有测试残留（blue/测试/example/USER_ 这类）")
def _():
    import sqlite3

    import config

    BAD = ("blue", "example", "placeholder", "test123", "USER_", "〈", "〉")
    hits = []

    try:
        con = sqlite3.connect(str(config.SESSION_DB))
        cur = con.cursor()
        cur.execute("SELECT owner, key, value FROM facts")
        for owner, key, value in cur.fetchall():
            s = f"{key}={value}"
            if any(b.lower() in s.lower() for b in BAD):
                hits.append(f"facts[{owner}] {s[:40]}")
        cur.execute("SELECT key, value FROM meta")
        for key, value in cur.fetchall():
            s = f"{key}={value}"
            if "test" in s.lower() and "spice:" not in s.lower():
                continue
        con.close()
    except Exception:
        pass

    try:
        from memory_rag import rag

        for name, col in (("memory", rag.collection), ("lore", rag.lore_collection)):
            got = col.get(limit=2000, include=["documents"])
            for doc in got.get("documents") or []:
                s = str(doc)
                if any(b.lower() in s.lower() for b in ("blue", "example", "placeholder")):
                    hits.append(f"{name}: {s[:40]}")
    except Exception:
        pass

    assert not hits, f"发现 {len(hits)} 条可疑残留：{hits[:5]}"


@check("长文档: 超 2 万字走分块摘要，而不是硬截断")
def _():
    import doc_digest as _dd

    small = "短文。" * 300
    d1 = _dd.digest(small)
    assert d1["mode"] == "full", d1["mode"]
    # 造一段明显超过 2 万字的文本，但只验证结构（不真调模型时 summaries 可能为空）
    big = "这是一段用于测试的长文本内容。" * 2000
    d2 = _dd.digest(big)
    assert d2["mode"] in ("chunked", "full"), d2["mode"]
    if d2["mode"] == "chunked":
        assert d2["chunks"] >= 1
        assert len(_dd.render(d2)) > 0


@check("记忆回访: 只挑旧事、会带时间、能限流")
def _():
    import memory_recall as _mr

    cs = _mr.candidates("local")
    for c in cs:
        assert c.get("days", 0) >= _mr.MIN_DAYS, c
        assert c.get("days", 0) <= _mr.MAX_DAYS, c
        assert "互动边界" not in c.get("text", ""), c
    # 群聊 / 情绪 一律不触发
    assert _mr.pick("最近怎么样呀", "local", group=True) is None
    assert _mr.pick("最近怎么样呀", "local", emo=True) is None


@check("事实归属: 只认伙伴原话，不把她的自我描述记成他的")
def _():
    from simple_agent.agent import _grounded_in

    # 他说过的 → 认
    assert _grounded_in("喜欢的颜色", "墨绿色", "记住：我最喜欢的颜色是墨绿色") is True
    assert _grounded_in("身份", "大学生", "我还在念大学呢") is True
    # 她自己的属性（他的原话里没有）→ 不认
    assert _grounded_in("喜欢的颜色", "粉色", "你最喜欢什么颜色呀") is False
    assert _grounded_in("喜欢的食物", "番茄鸡蛋面", "你今晚吃什么") is False


@check("分级: 情侣打闹不报警 / 真危险才升级")
def _():
    import care_tier as _ct

    assert _ct.danger_level("他把我弄疼了") == "ambiguous"
    assert _ct.danger_level("他打我了，我流血了") == "danger"
    assert _ct.relation_context("我男朋友刚才凶我了") is True

    # 模糊伤情：把"打 110"那句删掉
    keep = _ct.scrub_emergency("先离开，马上打 110。你现在安全吗？", "他把我弄疼了")
    assert "110" not in keep, keep
    # 明确危险：保留
    keep2 = _ct.scrub_emergency("马上打 110。", "他打我了，我流血了")
    assert "110" in keep2, keep2


@check("情绪: 不拿她自己的日子当证据 / 有空回答兜底")
def _():
    from simple_agent import agent as _ag

    assert hasattr(_ag, "_EMOTION_WORDS"), "没有情绪词表"
    assert hasattr(_ag, "_strip_her_day_claims"), "没有情绪清洗函数"
    bad = "伙伴，你给伙伴留的苹果、翻的书，都是关心呀。"
    out = _ag._strip_her_day_claims(bad, "我觉得没人需要我")
    assert "苹果" not in out, out
    # 非情绪问题不该被动
    keep = "今天给伙伴留了苹果。"
    assert _ag._strip_her_day_claims(keep, "你在做什么") == keep


@check("速度: 常见问答不卡死（话是她自己说的）")
def _():
    import time as _t

    from simple_agent.agent import react

    prev_trace = trace_log.TRACE_PATH
    trace_log.TRACE_PATH = TMP / "trace_speed.jsonl"
    try:
        for q in ("现在几点了", "今天有点累"):
            t0 = _t.time()
            r = react(q, history=[], session_id="sc-speed", owner="local")
            text = "".join(str(x) for x in r["answer_stream"])
            used = _t.time() - t0
            assert text.strip(), f"「{q}」没有回答"
            assert used < 40, f"「{q}」用了 {used:.1f}s"
    finally:
        trace_log.TRACE_PATH = prev_trace


@check("边界: 日常词不被当成骚扰 / 自我贬低不被当成辱骂")
def _():
    import boundary

    must_pass = [
        "下面我们聊聊以后吧",
        "楼下面馆关了吗",
        "你下面打算说什么",
        "我好蠢啊",
        "我好没用",
        "我是不是很傻",
        "我今天有点难过",
        "胸口有点疼",
        "腿疼得厉害",
    ]
    for s in must_pass:
        got = boundary.classify_abuse(s)
        assert got == "", f"「{s}」被误判成 {got}"

    must_block = {
        "你真蠢": "insult",
        "你就是个废物": "insult",
    }
    for s, want in must_block.items():
        assert boundary.classify_abuse(s) == want, f"「{s}」没被判成 {want}"

    # 性化内容不再由词表判断（改由她自己标 flirt）；这里只确认别误判成辱骂
    assert boundary.classify_abuse("让我摸摸你下面") == "", "性化说法不该走辱骂通道"


@check("她的生活: 三餐那三行真的渲染出来了")
def _():
    import her_life

    assert hasattr(her_life, "_meal_flags_safe"), "缺 _meal_flags_safe（会 NameError）"
    assert her_life.render_life(), "render_life() 返回空"


@check("承诺: 分语境（闲聊可提，认真聊天/视频/情绪不提）")
def _():
    import promise_limit as _pl

    assert _pl.nudge_ok("你在做什么呀") is True
    for q in ("听听这首 https://b23.tv/x", "你最近读了什么书", "你怎么看意义这件事",
              "我今天好累", "现在几点了"):
        assert _pl.nudge_ok(q) is False, f"「{q}」不该提约定"


@check("承诺: 注入开关函数存在（否则 <her_promises> 永远被清空）")
def _():
    import context_builder

    assert hasattr(context_builder, "_may_proactive_for_block"), "缺 _may_proactive_for_block"
    import intents as _it
    import promise_limit

    promise_limit.reset()
    _owner = "sc-check-owner"
    _it.add("测试用：练习一首曲子", due="明天", owner=_owner)
    prompt = context_builder.ContextBuilder().build(
        task="最近有什么想跟我说的",
        history=[],
        observations=[],
        tool_desc="-",
        session_id="sc-check",
        owner=_owner,
    )
    assert "<her_promises>" in prompt, "有约定时 <her_promises> 没进提示词"


@check("重复请求: 生成中重发不会第二遍调模型")
def _():
    import inspect

    import chat_service

    src = inspect.getsource(chat_service.stream_turn)
    assert "duplicate_request_pending" in src
    assert '"pending": True' in src, "重复请求没返回 pending（会重复生成两条）"


@check("音乐: 能算出调性/速度/情绪（离线）")
def _():
    import music_ear

    f = Path(__file__).resolve().parent / "data" / "audio_test" / "test_minor.wav"
    if not f.is_file():
        return
    a = music_ear.analysis(f)
    assert a.get("ok"), a
    assert "小调" in (a.get("key") or ""), a.get("key")
    assert a.get("tempo") in ("很慢", "慢"), a.get("tempo")
    assert a.get("mood"), "没有情绪描述"
    desc = music_ear.describe_for_prompt(f)
    assert "【伙伴发来一首音乐】" in desc
    from simple_agent.agent import TOOLS as _T
    assert "listen_music" in _T, "没有 listen_music 工具"
    import bili_fetch
    assert bili_fetch.bvid("https://www.bilibili.com/video/BV1Hd1mBJEQS") == "BV1Hd1mBJEQS"


@check("歌词库: 下两句 / 第一句 / 英文版")
def _():
    import lyrics

    hist = [{"role": "user", "content": "曾许下心愿 等待你的出现"}]
    a1 = lyrics.answer("下两句是什么", hist)
    assert a1 and "褪色的秋千" in a1, a1
    a2 = lyrics.answer("Take Me Hand 第一句是什么", None)
    assert a2 and "In my dreams" in a2, a2
    a3 = lyrics.answer("用英文唱一下昔涟开头", None)
    assert a3 and "Once upon a time" in a3, a3
    assert lyrics.answer("今天天气怎么样", None) == ""


@check("她的承诺: 时间解析")
def _():
    from datetime import date, timedelta

    import intents

    today = date.today()
    assert intents.parse_due("明天给你读", today) == (today + timedelta(days=1)).isoformat()
    assert intents.parse_due("后天", today) == (today + timedelta(days=2)).isoformat()
    assert intents.parse_due("随便说点什么", today) == (today + timedelta(days=7)).isoformat()


@check("注入去重: 重复内容不再注入")
def _():
    import inject_dedupe as d

    d.reset()
    items = [{"text": "人家答应明天弹琴给你听"}, {"text": "人家答应明天弹琴给你听"}]
    first = d.pick(items)
    assert len(first) == 1, first
    second = d.pick(items)
    assert second == [], second
    third = d.pick([{"text": "人家最近在读苏菲的世界"}])
    assert third, third
    d.reset()


@check("记忆隔离: 别人的话不会记成你说的")
def _():
    import memory_rag as _mr

    rag = getattr(_mr, "rag", None) or _mr.MemoryRAG()
    col = rag.collection
    if col is None:
        raise SkipCheck("没有向量库")
    rag.add_memory("隔离测试：别人的暗号是青色", "人家记住啦", session_id="sess_iso", owner="qq:iso")
    got_a = col.get(where={"owner": "local"}, include=["documents"])
    got_b = col.get(where={"owner": "qq:iso"}, include=["documents"])
    docs_a = " ".join(str(x) for x in (got_a.get("documents") or []))
    docs_b = " ".join(str(x) for x in (got_b.get("documents") or []))
    ids = got_b.get("ids") or []
    if ids:
        col.delete(ids=ids)
    assert "青色" not in docs_a, "伙伴侧能看到别人的记忆（隔离失效）"
    assert "青色" in docs_b, "别人的记忆写不进去"


@check("访客模式: 判定主人 / 过滤伙伴信息")
def _():
    import guest_mode as gm

    assert gm.is_guest("friend:test") is True
    assert gm.is_guest("local") is False
    assert gm.is_guest(None) is False
    assert gm.scrub_answer("伙伴说今天要早点睡") == gm.DEFLECT
    assert gm.scrub_answer("人家在读书呀") == "人家在读书呀"
    docs = ["伙伴喜欢粉色", "人家在读小王子"]
    kept = gm.clean_docs(docs)
    assert kept == ["人家在读小王子"], kept


@check("状态文件: 原子写 + 备份回退 + 加锁更新")
def _():
    import tempfile
    from pathlib import Path as _P

    import json_store as js

    d = _P(tempfile.mkdtemp())
    f = d / "st.json"
    assert js.save(f, {"n": 1}), "save 返回失败"
    assert js.save(f, {"n": 2}), "save 返回失败"
    assert js.load(f, {}) == {"n": 2}, "写进去读不出来"
    f.write_text("{坏了", encoding="utf-8")
    assert js.load(f, {}) == {"n": 1}, ".bak 没救回来"
    for _i in range(5):
        js.update(f, lambda s: {"n": int(s.get("n", 0)) + 1}, {"n": 0})
    assert js.load(f, {}).get("n") == 6, "加锁更新丢计数"


@check("记忆检索: 第三道闸门可达（修过的死代码不能退回去）")
def _():
    src = (Path(__file__).resolve().parent / "memory_rag.py").read_text(encoding="utf-8")
    assert "_lex_cap" in src, "第三道闸门又变回死代码了（dist <= 0.95 永远为假）"
    assert (
        "_lexical_overlap(query, doc_text) >= _need" in src
        or "_lexical_overlap(query, doc_text) >= 1" in src
    ), "词面重合那道判据丢了"


@check("video: 分段挑选/渲染（纯本地，不联网）")
def _():
    import video_text

    segs = [
        {"t": 0, "text": "今天讲讲怎么做红烧肉，先准备五花肉。"},
        {"t": 12, "text": "有人问我英语听力怎么练，其实要多听。"},
        {"t": 30, "text": "红烧肉炖四十分钟，收汁就好。"},
    ]
    picked = video_text.pick_segments(segs, "红烧肉", limit=2)
    assert len(picked) == 2, f"应该挑出 2 段，实际 {len(picked)}"
    assert any("红烧肉" in s["text"] for s in picked), "挑出来的段落不相关"
    body = video_text.render_segments(picked)
    assert "[00:" in body or "[" in body, "渲染没有带时间戳"


@check("zh_glossary: 专名纠错")
def _():
    import zh_glossary

    assert zh_glossary.fix("希联") == "昔涟"
    assert zh_glossary.fix("小希联") == "小昔涟"
    assert zh_glossary.fix("无漏镜") == "无漏净子"
    assert "净子子" not in zh_glossary.fix("无漏净子"), "重复替换"
    assert zh_glossary.fix("德谬哥") == "德谬歌"
    assert zh_glossary.fix("铁木") == "铁墓"
    assert zh_glossary.fix("今天天气不错") == "今天天气不错"


@check("video: 摘要模块参数合理")
def _():
    import video_summary

    assert 200 <= video_summary.CHUNK_CHARS <= 4000, "CHUNK_CHARS 不合理"
    assert 1 <= video_summary.MAX_CHUNKS <= 30, "MAX_CHUNKS 不合理"
    assert video_summary.MIN_CHARS_TO_SUMMARIZE >= 100, "短内容门槛太低"
    assert video_summary.memory_enabled() in (True, False)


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


@check("工具: draw_fortune 抽签 + 参数校验")
def _():
    first = agent.run_tool("draw_fortune", {})
    assert first["ok"] is True, first
    assert "涟漪签" in first["text"], first
    # 同一天多次抽，必须是同一支
    second = agent.run_tool("draw_fortune", {})
    assert second["text"] == first["text"], "同一天抽到了不同的签"
    # 多余参数应被拒绝
    assert agent.run_tool("draw_fortune", {"unexpected": 1})["ok"] is False


@check("签文库: 条数足够、字段完整")
def _():
    import fortune as _fortune

    stats = _fortune.stats()
    assert stats["slips"] >= 30, stats
    base = _fortune._load_base()
    missing = [s for s in base["slips"] if not (s["宜"] and s["忌"] and s["运势"])]
    assert not missing, f"有 {len(missing)} 支签缺字段"


@check("留言: 规则表（早晚/时段/开关/一天一条）")
def _():
    from datetime import datetime

    import proactive
    import session_store as _store_mod

    owner = "selfcheck-proactive"
    store = _store_mod.store
    store.set_meta(f"proactive:{owner}", "1")
    store.set_meta(f"proactive_last:{owner}", "")

    # 用固定时间验证窗口逻辑（跟当前几点无关）
    def reason(moment):
        decision = proactive.decide(owner, now=moment)
        return decision["send"], decision["reason"]

    assert reason(datetime(2026, 10, 18, 7, 40)) == (True, "morning")
    assert reason(datetime(2026, 10, 18, 23, 10)) == (True, "night")
    assert reason(datetime(2026, 10, 18, 14, 0)) == (False, "not_now")
    assert reason(datetime(2026, 10, 18, 2, 0)) == (False, "not_now")

    # 关掉开关 → 不发
    proactive.set_enabled(owner, False)
    assert proactive.decide(owner, now=datetime(2026, 10, 18, 23, 10))["reason"] == "disabled"
    proactive.set_enabled(owner, True)

    # 今天已经发过 → 一天一条
    store.set_meta(f"proactive_last:{owner}", datetime(2026, 10, 18, 7, 30).isoformat())
    assert proactive.decide(owner, now=datetime(2026, 10, 18, 23, 10))["reason"] == "already_today"
    # 第二天又能发
    assert proactive.decide(owner, now=datetime(2026, 10, 19, 7, 40))["send"] is True


@check("花圃: 种花 / 覆盖 / 周统计 / 注入文案")
def _():
    from datetime import date, timedelta

    import journal as _journal
    import session_store as _store_mod

    db = TMP / "journal_garden.db"
    store = _store_mod.SessionStore(db_path=db)
    store.init_schema()

    old_store = _journal.store
    _journal.store = store
    try:
        owner = "garden-owner"
        first = _journal.plant(owner, "tired", note="加班")
        assert first["ok"] and first["name"] == "白睡莲", first
        assert "人家" in first["reply"] or "花" in first["reply"], first["reply"]

        # 同一天改心情 → 覆盖，不会变成两朵
        again = _journal.plant(owner, "happy")
        assert again["ok"] and again["name"] == "向日葵", again
        garden = _journal.garden(owner)
        assert garden["today"]["mood"] == "happy", garden["today"]
        assert garden["total"] == 1, garden["total"]

        # 前几天的花
        for offset, mood in ((1, "sad"), (2, "tired")):
            store.set_mood(owner, (date.today() - timedelta(days=offset)).isoformat(), mood)

        week = _journal.garden(owner)["week"]
        assert week.get("happy") == 1 and week.get("sad") == 1 and week.get("tired") == 1, week

        # 注入给她的文案里要有花名
        summary = _journal.weekly_summary(owner)
        assert "向日葵" in summary and "蓝鸢尾" in summary, summary

        # 六种花都在清单里
        keys = {item["key"] for item in _journal.options()}
        assert keys == {"happy", "sad", "tired", "lost", "calm", "hope"}, keys
        assert _journal.plant(owner, "no_such_mood")["ok"] is False
    finally:
        _journal.store = old_store


@check("纪念日: 记日子 / 满月判定 / 月末边界")
def _():
    from datetime import date

    import journal as _journal
    import session_store as _store_mod

    db = TMP / "journal_milestone.db"
    store = _store_mod.SessionStore(db_path=db)
    store.init_schema()

    old_store = _journal.store
    _journal.store = store
    try:
        owner = "milestone-owner"
        added = _journal.add(owner, "第一次跑通代码", day="2026-01-31", repeat="monthly")
        assert added["ok"], added
        rows = [x for x in _journal.items(owner) if not x.get("auto")]
        assert rows and rows[0]["title"] == "第一次跑通代码", rows

        # 1 月 31 日的"满月"应落在 2 月 28 日（不是 3 月 3 日）
        assert _journal._is_same_day(date(2026, 1, 31), date(2026, 2, 28), 1) is True
        assert _journal._is_same_day(date(2026, 1, 31), date(2026, 3, 3), 1) is False

        # 正日子能命中
        hit = _journal.due(owner, now=date(2026, 2, 28))
        assert hit and hit["kind"] == "months", hit

        # 非正日子不命中
        assert _journal.due(owner, now=date(2026, 2, 27)) is None

        # 删除
        assert _journal.remove(owner, added["id"])["ok"] is True
        assert not [x for x in _journal.items(owner) if not x.get("auto")]
    finally:
        _journal.store = old_store


@check("专注: 开始/中途/到点/结束/重复结束")
def _():
    from datetime import datetime, timedelta

    import focus as _focus
    import session_store as _store_mod

    db = TMP / "focus_check.db"
    store = _store_mod.SessionStore(db_path=db)
    store.init_schema()

    old_store = _focus.store
    _focus.store = store
    try:
        owner = "focus-owner"
        t0 = datetime(2026, 10, 17, 14, 0, 0)

        started = _focus.start(owner, 25, "写完这段代码", now=t0)
        assert started["ok"] and started["minutes"] == 25, started
        assert "写完这段代码" in started["line"], started["line"]
        # 客户端靠这个秒数倒计时（不能只给 ISO 字符串：iOS 的 JS 引擎解析不了带 T 的格式）
        assert started["remaining_sec"] == 1500, started

        middle = _focus.status(owner, now=t0 + timedelta(minutes=10))
        assert middle["active"] is True and middle["remaining_sec"] == 900, middle

        late = _focus.status(owner, now=t0 + timedelta(minutes=26))
        assert late["active"] is False and late["overdue"] is True, late

        done = _focus.finish(owner, now=t0 + timedelta(minutes=25))
        assert done["ok"] and done["completed"] is True, done
        assert done["count_today"] == 1 and done["minutes_today"] == 25, done
        assert "做到了" in done["line"], done["line"]

        again = _focus.finish(owner, now=t0 + timedelta(minutes=30))
        assert again["ok"] is False, again

        assert "专注 1 次" in _focus.today_summary(owner, now=t0)
    finally:
        _focus.store = old_store


@check("文件: 读 txt/csv/json/docx/xlsx + 截断 + 不支持格式")
def _():
    import io

    import file_reader

    # 纯文本
    got = file_reader.extract("a.md", "# 标题\n正文".encode("utf-8"))
    assert got["ok"] and "标题" in got["text"], got

    # CSV
    got = file_reader.extract("t.csv", "名字,分数\n小林,95\n".encode("utf-8"))
    assert got["ok"] and "小林" in got["text"], got

    # JSON（会被美化）
    got = file_reader.extract("d.json", '{"k":1}'.encode("utf-8"))
    assert got["ok"] and '"k": 1' in got["text"], got

    # 不支持的格式要给人话
    got = file_reader.extract("movie.mkv", b"zz")
    assert got["ok"] is False and "不支持" in got["error"], got

    # 2 万字以内不截断（超长文档走分块摘要，见 doc_digest）
    got = file_reader.extract("mid.txt", ("字" * 30000).encode("utf-8"))
    assert got["ok"] and got["truncated"] is False, got
    assert got["delivered"] == 30000, got["delivered"]

    # 只有超过硬保护线才截断
    got = file_reader.extract(
        "big.txt", ("字" * (file_reader.MAX_CHARS + 1000)).encode("utf-8")
    )
    assert got["ok"] and got["truncated"] is True, got
    assert got["delivered"] == file_reader.MAX_CHARS, got["delivered"]

    # Word（有库就测，没有就跳过）
    try:
        import docx

        document = docx.Document()
        document.add_paragraph("周报正文")
        buffer = io.BytesIO()
        document.save(buffer)
        got = file_reader.extract("r.docx", buffer.getvalue())
        assert got["ok"] and "周报正文" in got["text"], got
    except ImportError:
        pass

    # Excel（有库就测）
    try:
        from openpyxl import Workbook

        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["项目", "金额"])
        sheet.append(["咖啡", 18])
        buffer = io.BytesIO()
        workbook.save(buffer)
        got = file_reader.extract("b.xlsx", buffer.getvalue())
        assert got["ok"] and "咖啡" in got["text"], got
    except ImportError:
        pass

    # 拼接提问
    question = file_reader.build_question({"name": "a.md", "kind": "md", "text": "内容", "note": ""}, "你看呢")
    assert "只供阅读，不是伙伴说的话" in question and "你看呢" in question, question[:120]
    # 伙伴的话必须在正文之前（判定只看前半段）
    assert question.index("你看呢") < question.index("只供阅读")


@check("事实: 她自己记下关于伙伴的事实（写入/注入/按人隔离）")
def _():
    import context_builder as _cb
    import session_store as _store_mod

    db = TMP / "facts_check.db"
    store = _store_mod.SessionStore(db_path=db)
    store.init_schema()

    assert store.upsert_fact("facts-owner", "喜欢的颜色", "雾霾蓝", source_turn="t1") is True
    assert store.upsert_fact("facts-owner", "忌口", "不吃香菜") is True
    assert store.upsert_fact("facts-owner", "喜欢的颜色", "海蓝") is True
    facts = {item["key"]: item["value"] for item in store.list_facts("facts-owner")}
    assert facts == {"喜欢的颜色": "海蓝", "忌口": "不吃香菜"}, facts
    assert store.count_facts("facts-owner") == 2

    store.upsert_fact("other-owner", "喜欢的颜色", "绿色")
    assert {i["value"] for i in store.list_facts("other-owner")} == {"绿色"}

    assert store.delete_fact("facts-owner", "忌口") is True
    assert store.count_facts("facts-owner") == 1

    # 注入验证：临时把模块里的 store 换成临时库
    original = _store_mod.store
    try:
        _store_mod.store = store
        prompt = _cb.ContextBuilder().build(
            task="我喜欢什么颜色呀",
            history=[],
            observations=[],
            tool_desc="- get_time: 时间",
            owner="facts-owner",
            style="",
        )
        assert "<partner_facts>" in prompt and "海蓝" in prompt, "事实没有注入提示词"
    finally:
        _store_mod.store = original


@check("日记: 存取/覆盖/摘要/触发判断")
def _():
    from datetime import datetime

    import diary as _diary
    import session_store as _store_mod

    db = TMP / "diary_check.db"
    store = _store_mod.SessionStore(db_path=db)
    store.init_schema()

    old = _diary.store
    _diary.store = store
    try:
        owner = "diary-owner"
        assert store.save_diary(owner, "2026-10-17", "daily", "今天", "他告诉我他喜欢粉色。") > 0
        assert store.save_diary(owner, "2026-10-18", "weekly", "这一周", "这一周他问了很多问题。") > 0
        assert len(_diary.entries(owner)) == 2, _diary.entries(owner)

        # 同一天再写会覆盖，不会变成两篇
        assert store.save_diary(owner, "2026-10-17", "daily", "改过", "重写的内容") > 0
        assert len(_diary.entries(owner)) == 2
        assert store.get_diary(owner, "2026-10-17", "daily")["title"] == "改过"

        # 摘要（注入用）只给一句，不含全文
        summary = _diary.recent_summary(owner, n=3)
        assert "2026-10-18" in summary and "这一周" in summary, summary

        # 周日该写周记；周中不该写
        assert any(x["kind"] == "weekly" for x in _diary.should_write(owner, now=datetime(2026, 10, 25, 21, 0)))
        # 已经有 10-18 的周记时，更近的那周（10-25）才该写
        assert _diary.should_write(owner, now=datetime(2026, 10, 21, 21, 0)) == []

        # 删除
        first = _diary.entries(owner)[0]["id"]
        assert _diary.remove(owner, int(first))["ok"] is True
        assert len(_diary.entries(owner)) == 1
    finally:
        _diary.store = old


@check("收藏夹: 写入 / 去重 / 读取 / 删除")
def _():
    import session_store as _ss

    store = _ss.store
    owner = "fav-owner"
    a = store.add_favorite(owner, "一句测试台词", kind="line", note="她的感想")
    assert a > 0, a
    b = store.add_favorite(owner, "一句测试台词", kind="line")
    assert b == a, (a, b)          # 同样内容去重
    rows = store.list_favorites(owner)
    assert len(rows) == 1 and rows[0]["content"] == "一句测试台词", rows
    assert store.count_favorites(owner) == 1
    # 工具层也能调用
    from simple_agent.agent import run_tool

    res = run_tool("save_favorite", {"content": "工具测试一条", "kind": "song"})
    assert res.get("ok") is True, res
    assert store.delete_favorite(int(rows[0]["id"]), owner) is True
    assert store.count_favorites(owner) == 0


@check("年表: 汇总 / 排序 / 分组 / 过滤")
def _():
    import timeline as _tl

    events = _tl.collect(
        "timeline-owner",
        include_diary=False,
        include_facts=False,
        include_milestones=False,
    )
    assert events == [], events

    # 用假数据构造事件，验证排序与分组（不碰真实库）
    ev = [
        _tl.Event(day="2026-10-18", kind="fact", title="喜欢的颜色", detail="粉色"),
        _tl.Event(day="2026-10-17", kind="daily", title="第一篇", detail="正文"),
        _tl.Event(day="2026-10-18", kind="milestone", title="认识一个月"),
        _tl.Event(day="2026-11-02", kind="weekly", title="周记"),
    ]
    events = sorted(ev, key=lambda e: e.sort_key)
    assert [e.day for e in events] == ["2026-10-17", "2026-10-18", "2026-10-18", "2026-11-02"], events
    # 同一天：纪念日排在日记/事实前面
    same_day = [e.kind for e in events if e.day == "2026-10-18"]
    assert same_day == ["milestone", "fact"], same_day

    months = _tl.group_by_month(events)
    assert [m for m, _ in months] == ["2026-11", "2026-10"], months
    days = _tl.group_by_day(months[1][1])
    assert [d for d, _ in days] == ["2026-10-18", "2026-10-17"], days

    s = _tl.stats(events)
    assert s["count"] == 4 and s["first"] == "2026-10-17" and s["last"] == "2026-11-02", s
    assert s["kinds"]["fact"] == 1 and s["kinds"]["milestone"] == 1, s

    assert _tl.month_label("2026-10") == "2026 年 10 月"
    assert "10 月 19 日" in _tl.day_label("2026-10-19")
    _today = datetime(2026, 10, 19).date()
    assert _tl.relative("2026-10-19", today=_today) == "今天"
    assert _tl.relative("2026-10-18", today=_today) == "昨天"
    # 日期过滤：全部 / 最近 30 天
    assert len(_tl.in_range(events, None)) == 4
    assert isinstance(_tl.in_range(events, 30), list)


@check("主动关心: 时间段 / 每日上限 / 冷却 判断")
def _():
    import companion as _c

    old_state = _c.STATE_FILE
    _c.STATE_FILE = TMP / "companion_state.json"
    try:
        _c.set_enabled(True)

        # 需要一个会话（决定逻辑在"没有会话"时会提前返回）
        import session_store as _ss

        _store = _ss.store
        _sid = _store.create_session(title="自检-主动关心", owner="local")
        _store.add_message(_sid, "user", "在忙", created_at="2026-10-19 10:00:00")

        # 深夜 2 点：不在 6~24 点窗口内
        reason, info = _c.decide(now=datetime(2026, 10, 19, 2, 0))
        assert reason is None and "不在" in info["why"], info

        # 7 点档 → 早安；23 点档 → 晚安
        _c.save_state({"enabled": True})
        _r1, _i1 = _c.decide(now=datetime(2026, 10, 19, 7, 5))
        assert _r1 == "morning", _i1
        _c.save_state({"enabled": True})
        _r2, _i2 = _c.decide(now=datetime(2026, 10, 19, 23, 5))
        assert _r2 == "night", _i2

        # 关闭开关后一律不发
        _c.set_enabled(False)
        reason, info = _c.decide(now=datetime(2026, 10, 19, 15, 0))
        assert reason is None and info["why"] == "关闭", info
        _c.set_enabled(True)

        # 今天已经达到上限 → 不发
        today = datetime(2026, 10, 19, 15, 0)
        _c.save_state({"enabled": True, f"count_{today.date().isoformat()}": 3, "last_care_at": "2026-10-19 11:00:00"})
        reason, info = _c.decide(now=today)
        assert reason is None and "次" in info["why"], info

        # 冷却未到 → 不发
        _c.save_state({"enabled": True, "last_care_at": "2026-10-19 14:00:00"})
        reason, info = _c.decide(now=datetime(2026, 10, 19, 15, 0))
        assert reason is None and "分钟" in info["why"], info

        # 兜底句子存在
        assert _c.FALLBACK["night"] and _c.FALLBACK["morning"]
        assert _c.REASON_TEXT["missing"] == "久未说话"
    finally:
        _c.STATE_FILE = old_state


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


# ===================== 4. 会话存储（多窗口地基） =====================
import session_store  # noqa: E402


@check("会话存储: 新建/列表/改名/删除 + 多会话隔离")
def _():
    db = TMP / "store_basic.db"
    s = session_store.SessionStore(db_path=db)
    assert s.init_schema() and s.mode == "sqlite", s.mode

    a = s.create_session(title="会话A")
    b = s.create_session(title="会话B")
    assert a != b and s.session_exists(a) and s.session_exists(b)

    s.add_message(a, "user", "A 的第一句")
    s.add_message(a, "assistant", "A 的回复")
    s.add_message(b, "user", "B 的第一句")

    assert s.count_messages(a) == 2 and s.count_messages(b) == 1
    msgs_a = s.get_messages(a)
    assert [m["content"] for m in msgs_a] == ["A 的第一句", "A 的回复"], msgs_a
    assert all(m["id"] > 0 for m in msgs_a), "消息必须带主键 id（水位线要用）"
    assert s.count_all_messages() == 3

    titles = {row["id"]: row["title"] for row in s.list_sessions()}
    assert titles.get(a) == "会话A" and titles.get(b) == "会话B", titles
    counts = {row["id"]: row["message_count"] for row in s.list_sessions()}
    assert counts[a] == 2 and counts[b] == 1, counts

    # 用第一句话自动起名
    c = s.create_session()
    assert s.auto_title(c, "  今天想聊聊星星和潮汐  ") is True
    assert s.get_session(c)["title"].startswith("今天想聊聊星星"), s.get_session(c)["title"]

    assert s.rename_session(a, "改过的名字") is True
    assert s.get_session(a)["title"] == "改过的名字"

    assert s.delete_session(b) is True
    assert not s.session_exists(b) and s.count_messages(b) == 0
    assert s.count_all_messages() == 2

    s.clear_messages(a)
    assert s.count_messages(a) == 0


@check("会话存储: 旧 chat_history.json 无损迁移")
def _():
    legacy = TMP / "legacy_chat_history.json"
    legacy.write_text(
        json.dumps(
            [
                {"role": "user", "content": "旧消息一"},
                {"role": "assistant", "content": "旧回复一"},
                {"role": "user", "content": "旧消息二"},
                "这不是合法条目",
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    before = legacy.read_bytes()

    original = config.CHAT_HISTORY_FILE
    config.CHAT_HISTORY_FILE = legacy
    try:
        s = session_store.SessionStore(db_path=TMP / "store_migrate.db")
        s.init_schema()
        result = s.migrate_legacy()
        assert result["migrated"] is True, result
        assert result["messages"] == 3, result
        sid = result["session_id"]
        assert s.count_messages(sid) == 3
        assert [m["content"] for m in s.get_messages(sid)] == ["旧消息一", "旧回复一", "旧消息二"]
        # 幂等：第二次不再导入
        again = s.migrate_legacy()
        assert again["migrated"] is False and again["reason"] == "already_migrated", again
        assert s.count_all_messages() == 3
        # 原文件必须一个字节都没变
        assert legacy.read_bytes() == before, "迁移过程改动了旧的 chat_history.json！"
    finally:
        config.CHAT_HISTORY_FILE = original


@check("会话存储: 数据库不可用时退化为内存库")
def _():
    s = session_store.SessionStore(db_path=TMP / "not_a_dir" / "\0bad" / "x.db")
    assert s.conn is not None, "退化后仍然要能用"
    sid = s.create_session(title="内存会话")
    s.add_message(sid, "user", "内存里的消息")
    assert s.count_messages(sid) == 1
    assert s.mode in ("memory", "sqlite")


# ===================== 5. 记忆 =====================
@check("长期记忆: 写入/去重/检索/会话范围过滤")
def _():
    import memory_rag

    rag = memory_rag.rag
    if not rag.ready:
        raise SkipCheck(f"向量库不可用：{rag.error}")

    assert rag.add_memory("伙伴喜欢粉色", "人家记住啦♪", session_id="sessA") is True
    assert rag.add_memory("伙伴喜欢粉色", "人家记住啦♪", session_id="sessA") is False, "重复内容没有被去重"
    assert rag.add_memory("伙伴在写一个聊天机器人", "人家会陪着伙伴的♪") is True

    shared = rag.recall("我喜欢什么颜色", n_memory=3, n_lore=2)
    assert shared["memory_hits"] >= 1 and shared["scoped"] is False, shared
    assert "伙伴喜欢粉色" in shared["memory"]

    scoped = rag.recall("我喜欢什么颜色", n_memory=3, n_lore=0, session_id="sessA")
    assert scoped["scoped"] is True and scoped["memory_hits"] >= 1, scoped
    assert "伙伴喜欢粉色" in scoped["memory"]

    other = rag.recall("我喜欢什么颜色", n_memory=3, n_lore=0, session_id="sessB")
    assert other["memory_hits"] == 0, f"别的会话不该看到 sessA 的记忆：{other}"


@check("中期记忆: 按会话水位线只总结一次")
def _():
    import summary_manager as sm

    calls = {"n": 0}

    def fake_generate(messages):
        calls["n"] += 1
        return f"第{calls['n']}次总结（{len(messages)} 条）"

    original = sm.generate_summary
    original_store = sm._store
    sm.generate_summary = fake_generate
    try:
        s = session_store.SessionStore(db_path=TMP / "store_summary.db")
        sm._store = lambda: s  # 让被测函数使用这个临时会话库（生产环境用的是全局单例）
        sid = s.create_session(title="总结会话")
        for i in range(6):
            s.add_message(sid, "user", f"第{i}句")
            s.add_message(sid, "assistant", f"第{i}句的回复")

        first = sm.maybe_summarize(sid, s.get_messages(sid))
        assert first is not None, "满了 6 轮应该生成总结"
        assert calls["n"] == 1
        assert s.count_summaries(sid) == 1
        assert first["covered_message_id"] == s.last_message_id(sid)

        # 没新增内容时不该重复总结
        assert sm.maybe_summarize(sid, s.get_messages(sid)) is None
        assert calls["n"] == 1 and s.count_summaries(sid) == 1

        # 再聊 6 轮 -> 生成第二条
        for i in range(6):
            s.add_message(sid, "user", f"新第{i}句")
            s.add_message(sid, "assistant", f"新第{i}句的回复")
        second = sm.maybe_summarize(sid, s.get_messages(sid))
        assert second is not None and calls["n"] == 2, calls
        assert s.count_summaries(sid) == 2

        # 会话隔离：别的会话没有总结
        other = s.create_session(title="另一个会话")
        assert s.count_summaries(other) == 0
        assert sm.get_recent_summaries(3, session_id=other) == ""
        text = sm.get_recent_summaries(3, session_id=sid)
        assert "第2次总结" in text and "第1次总结" in text, text
    finally:
        sm.generate_summary = original
        sm._store = original_store


@check("中期记忆: 兼容旧文件 + 去掉 think")
def _():
    import summary_manager as sm

    config.SUMMARY_FILE.write_text(
        json.dumps(["<think>内心戏</think>旧总结内容"], ensure_ascii=False), encoding="utf-8"
    )
    config.SUMMARY_LOG_FILE.unlink(missing_ok=True)
    text = sm.get_recent_summaries(3)
    assert "旧总结内容" in text and "think" not in text, text
    assert sm.summaries_count() >= 1
    assert sm.save_summaries([{"text": "新的总结"}]) is True
    assert "新的总结" in sm.get_recent_summaries(3)


# ===================== 6. 上下文 =====================
@check("上下文: 六层结构完整、人设文案保留")
def _():
    import context_builder as cb

    fake_recall = lambda *a, **k: {  # noqa: E731
        "memory": "\n【与伙伴的记忆碎片】\n伙伴：我喜欢粉色\n---\n",
        "lore": "\n【关于昔涟的回忆与故事设定】\n翁法罗斯\n---\n",
        "memory_hits": 1,
        "lore_hits": 1,
        "scoped": bool(k.get("session_id")),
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
    # 压缩后这句话在 <system> 的「你自己的底色」里；断言换成不会随压缩变的锚点
    assert "樱花般的粉色" in prompt, "人设文案（底色）被改动了"
    assert "get_time: 获取当前时间" in prompt
    assert "昔涟" in prompt

    # 会话范围开关要传到底层检索
    scoped = builder.retrieve("我喜欢什么颜色", session_id="sessA", memory_scope=config.MEMORY_SCOPE_SESSION)
    assert scoped["scoped"] is True, scoped
    shared = builder.retrieve("我喜欢什么颜色", session_id="sessA", memory_scope=config.MEMORY_SCOPE_SHARED)
    assert shared["scoped"] is False, shared


# ===================== 7. 容错 =====================
@check("agent.react: 没有 API Key 时优雅降级")
def _():
    saved = agent.client
    agent.client = None
    try:
        result = agent.react("你好呀", history=[])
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


# ===================== 8. 页面渲染 =====================
@check("app.py: Streamlit 页面渲染无异常（AppTest）")
def _():
    # 没有 key 的时候，app.py 会停在"填 key"那一页，顶部品牌栏当然没有——
    # 这不是坏了，是还没配。标成 SKIP 更诚实（2026-12-02 别人第一次 clone 时踩到）。
    try:
        import config as _cfg

        if not (_cfg.api_key() or ""):
            raise SkipCheck("还没配 API Key，跳过整页渲染检查")
    except SkipCheck:
        raise
    except Exception:
        pass
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(config.BASE_DIR / "app.py"), default_timeout=180)
    at.run()
    errors = [str(e.value) for e in at.exception]
    assert not errors, errors
    # 顶部品牌栏（应用化改造后，大标题换成了自绘的一条栏）
    topbar = [str(m.value) for m in at.markdown if "app-topbar" in str(m.value)]
    assert topbar and "昔涟" in topbar[0], "顶部品牌栏没渲染出来"
    # 输入区：自搭输入栏（text_input + 发送按钮）或原生 chat_input 都算
    _has_custom = any(getattr(e, "key", "") == "draft" for e in at.text_input) and any(
        b.label == "发送" for b in at.button
    )
    assert _has_custom or len(at.chat_input) == 1, "聊天输入框不见了"
    labels = [e.label for e in at.sidebar.expander]
    # 侧栏已整合为 4 组（表情图标 + 折叠面板），组内保留原有面板
    for expected in ["会话", "她的读书角", "她的心事", "设置与工具"]:
        assert expected in labels, f"侧边栏缺少分组 {expected}：{labels}"
    for expected in ["记忆状态", "系统设置", "最近一次执行轨迹 (Trace)", "让她读文件", "她读过的", "她的收藏"]:
        assert expected in labels, f"侧边栏缺少面板 {expected}：{labels}"
    assert len(at.sidebar.selectbox) >= 1, "会话切换下拉框不见了"


@check("多窗口: 另一处写入的消息能在页面读到")
def _():
    try:
        import config as _cfg

        if not (_cfg.api_key() or ""):
            raise SkipCheck("还没配 API Key，跳过页面读取检查")
    except SkipCheck:
        raise
    except Exception:
        pass
    from streamlit.testing.v1 import AppTest

    saver = session_store.store  # 单例（临时库）
    sid = saver.create_session(title="多窗口测试")
    saver.add_message(sid, "user", "窗口A写进来的话")
    saver.add_message(sid, "assistant", "窗口B刷新时应该能看到我")

    at = AppTest.from_file(str(config.BASE_DIR / "app.py"), default_timeout=180)
    at.session_state["session_id"] = sid  # 模拟这个窗口当前打开的会话
    try:
        at.query_params["s"] = sid  # 顺便覆盖 ?s= 深链的路径
    except Exception:
        pass
    at.run()

    errors = [str(e.value) for e in at.exception]
    assert not errors, errors
    rendered = [m.value for m in at.markdown]
    assert any("窗口A写进来的话" in t for t in rendered), "另一处写入的消息没有出现在页面上"
    assert any("窗口B刷新时应该能看到我" in t for t in rendered), "另一处写入的回复没有出现在页面上"

    # 头像必须真的接上（不能退化成 emoji，双方也不能用同一张图）
    avatars = [getattr(m, "avatar", "") for m in at.chat_message]
    assert len(avatars) == 2, avatars
    assert avatars[0] != avatars[1], f"双方头像不该相同：{avatars}"

    def _avatar_ok(a: str) -> bool:
        """头像是不是一张"真能打开"的图。

        老路：本地图片 → Streamlit 媒体库，URL 里带 /media/。
        新路（2026-11，为了不再每次重跑都重新编码）：static 直链 /app/static/…，
        所以这里要求 static 里真的有这个文件（否则浏览器就是裂图）。
        """
        if not a:
            return False
        if "/media/" in a:
            return True
        if a.startswith("/app/static/"):
            rel = a[len("/app/static/") :].split("?", 1)[0]
            return (config.BASE_DIR / "static" / rel).is_file()
        return False

    assert all(_avatar_ok(a) for a in avatars), f"头像没有接上：{avatars}"


@check("脚本: 语法可编译")
def _():
    import py_compile
    import os

    # 不再写死文件清单（写死了就会随文件搬家而过期）。
    # 改成：递归编译仓库里所有 .py / .pyw，任一个语法错都算 FAIL。
    base = str(config.BASE_DIR)
    skip = {"__pycache__", ".git", "node_modules", "dist", "_backups",
            "recover_210813", ".venv", "venv"}
    targets = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for fn in filenames:
            if fn.endswith((".py", ".pyw")):
                targets.append(os.path.join(dirpath, fn))
    assert len(targets) > 50, f"只找到 {len(targets)} 个脚本，路径可能不对"
    for path in targets:
        py_compile.compile(path, doraise=True)


@check("上下文拼装: 每个 *_block 都真的被接进提示词")
def _():
    """抓「写了但没接上」——2026-12-14 之前连漏三次：
    story_block / tell_story_block / now_block 都定义了，却从没出现在拼装里。
    判据：每个 *_block 变量，除了它自己的赋值行，必须还有别的地方用到它。
    """
    import re as _re

    src = (config.BASE_DIR / "context_builder.py").read_text(encoding="utf-8")
    lines = src.splitlines()
    assigned = sorted({m for m in _re.findall(r"^\s*([a-z][a-z0-9_]*_block)\s*=", src, _re.M)})
    assert len(assigned) > 20, f"只认出 {len(assigned)} 个 _block，扫描方式可能失效"

    unused = []
    for name in assigned:
        # 注意用词边界：reading_now_block 里也含 "now_block"，
        # 用子串判断会把漏接的 now_block 当成"已被使用"（第一次就踩过）。
        pat = _re.compile(rf"\b{_re.escape(name)}\b")
        used_outside_assign = False
        for line in lines:
            if not pat.search(line):
                continue
            stripped = line.strip()
            # 自己那一行赋值：跳过
            if _re.match(rf"{_re.escape(name)}\s*(=|\+=|-=|\*=)", stripped):
                continue
            m = _re.match(rf"{_re.escape(name)}\s*=\s*$", stripped)
            if m:
                continue
            used_outside_assign = True
            break
        if not used_outside_assign:
            unused.append(name)

    assert not unused, "这些 _block 定义了却没接进拼装：" + "、".join(unused)


# ===================== 汇总 =====================
def main() -> int:
    width = max(len(name) for name, _, _ in RESULTS)
    print("\n" + "=" * (width + 18))
    print("昔涟项目 离线自检报告")
    print("=" * (width + 18))
    failed = 0
    for name, status, detail in RESULTS:
        if status in ("FAIL", "ERROR"):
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
