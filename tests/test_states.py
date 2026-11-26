"""四个状态机的频率/优先级回归（纯函数，不调模型）。

为什么要有
    sting / cold / tired / proud 的计数，我改错过四次：
    按步不按轮、tick 位置错、mood 漏传、双重 tick。
    写成测试，以后动这块跑一遍就知道有没有又搞错。
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import cold_mood  # noqa: E402
import tired  # noqa: E402


class TiredTest(unittest.TestCase):
    def setUp(self):
        Path(tired.STATE).unlink(missing_ok=True)
        tired.clear("tt")

    def test_three_turns_exactly(self):
        """说了累 → 正好给 3 轮提示，第 4 轮没有。"""
        tired.mark("tt")
        got = []
        for _ in range(5):
            got.append(bool(tired.block("tt")))
            tired.tick("tt")
        self.assertEqual(got, [True, True, True, False, False], got)


class TiredRenewTest(unittest.TestCase):
    """她今晚说了四次"累"：不能每说一次就把 60 分钟窗口重置一次。"""

    def setUp(self):
        Path(tired.STATE).unlink(missing_ok=True)
        tired.clear("tr")

    def test_repeat_mark_does_not_reset(self):
        self.assertTrue(tired.mark("tr"))
        first = tired._load()["tr"]["since"]
        for _ in range(3):
            self.assertFalse(tired.mark("tr"), "已经在倦态里，不该重置")
        self.assertEqual(tired._load()["tr"]["since"], first)

    def test_only_once_per_day(self):
        tired.mark("tr")
        for _ in range(3):
            tired.block("tr")
            tired.tick("tr")
        self.assertFalse(tired.active("tr"), "3 轮后应该过期")
        self.assertFalse(tired.mark("tr"), "同一天不该再进一次")


class ColdTest(unittest.TestCase):
    def setUp(self):
        Path(cold_mood.STATE).unlink(missing_ok=True)
        cold_mood.clear("cc")

    def test_cold_suppresses_shape(self):
        """冷着的时候不该再叠一条"形状"限制。"""
        import simple_agent.agent as A

        cold_mood.set_cold("cc", "你就是个破程序")
        deco = A._build_turn_deco("你好棒呀", [], "cc-session", "cc")
        self.assertNotIn("这一轮的形状", deco)
        cold_mood.clear("cc")

    def test_cold_mood_block_mentions_not_denying(self):
        cold_mood.set_cold("cc", "垃圾")
        text = cold_mood.block("cc", "在吗")
        self.assertIn("不要否认", text)
        cold_mood.clear("cc")


class ProudTest(unittest.TestCase):
    def setUp(self):
        import proud

        Path(proud.STATE).unlink(missing_ok=True)
        self.proud = proud

    def test_every_six_turns_regardless_of_task(self):
        """许可按轮数给，不看任务里有没有"夸"这个词。"""
        got = {}
        for task in ("你太棒了", "在吗"):
            hits = []
            for i in range(1, 14):
                self.proud.tick("s-" + task)
                if self.proud.block("s-" + task, task):
                    hits.append(i)
            got[task] = hits
        self.assertEqual(got["你太棒了"], [6, 12], got)
        self.assertEqual(got["在吗"], [6, 12], got)

    def test_no_proud_when_cold_or_tired(self):
        self.proud.tick("m1")
        for _ in range(5):
            self.proud.tick("m1")
        self.assertTrue(self.proud.block("m1", "你好棒", ""), "该给的没给")
        self.assertEqual(self.proud.block("m1", "你好棒", "cold"), "")


class ShapeTest(unittest.TestCase):
    def test_pseudo_random_never_repeats_adjacent(self):
        import shape

        Path(shape.STATE).unlink(missing_ok=True)
        picks = [shape.pick("ss") for _ in range(40)]
        for a, b in zip(picks, picks[1:]):
            self.assertNotEqual(a, b)

    def test_same_turn_picks_same_shape(self):
        """伪随机要可复现：同一会话重跑，结果一致。"""
        import shape

        Path(shape.STATE).unlink(missing_ok=True)
        a = [shape.pick("rp") for _ in range(6)]
        Path(shape.STATE).unlink(missing_ok=True)
        b = [shape.pick("rp") for _ in range(6)]
        self.assertEqual(a, b)

    def test_push_shapes_are_rare(self):
        """逗/催护不该超过四分之一（否则变营业）。"""
        import shape

        Path(shape.STATE).unlink(missing_ok=True)
        picks = [shape.SHAPES.index(shape.pick("w")) for _ in range(120)]
        push = sum(1 for p in picks if p >= 7)
        self.assertLess(push / len(picks), 0.25)
        Path(shape.STATE).unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()

class StickerStripTest(unittest.TestCase):
    """危机/冷/被冒犯那一轮：不管表情是谁加的，都要能剥掉。"""

    def test_strip_removes_code(self):
        from simple_agent.agent import strip_sticker_codes

        self.assertEqual(strip_sticker_codes("人家在这儿呢。[curious]"), "人家在这儿呢。")
        self.assertEqual(strip_sticker_codes("[happy]"), "")

    def test_strip_keeps_normal_text(self):
        from simple_agent.agent import strip_sticker_codes

        txt = "晚安呀，伙伴。灯给你留着。"
        self.assertEqual(strip_sticker_codes(txt), txt)

    def test_cold_flag_computed_before_use(self):
        """_cold_now 必须在剥离之前就有值（原来它在后面才算，剥离时永远是 False）。"""
        import inspect
        from simple_agent import agent as _a

        src = inspect.getsource(_a.react)
        i_cold = src.find("_cold_now = bool(_cm0.get")
        i_strip = src.find("if final_answer and (_crisis_now or _cold_now or _sting_now)")
        self.assertNotEqual(i_cold, -1, "_cold_now 没有提前算")
        self.assertNotEqual(i_strip, -1, "剥离块不见了")
        self.assertLess(i_cold, i_strip, "_cold_now 算得比剥离晚，剥离那一刻它永远 False")

class PromiseMentionTest(unittest.TestCase):
    """同一件答应过的事，提满 5 次就自己收掉。"""

    def test_auto_drop_after_five(self):
        import intents

        got = intents.add("测试：等人家练熟了唱给你听哦", owner="mention-test")
        if not got:
            self.skipTest("已有同类约定，跳过")
        iid = int(got["id"])
        try:
            for i in range(1, intents.MAX_MENTIONS):
                n = intents.bump_mention(iid)
                self.assertEqual(n, i)
                self.assertIn(iid, [x["id"] for x in intents.all_open("mention-test")], f"第 {i} 次不该收")
            intents.bump_mention(iid)
            self.assertNotIn(iid, [x["id"] for x in intents.all_open("mention-test")], "第 5 次该收掉")
        finally:
            intents.mark_dropped(iid)

class AskOnceTest(unittest.TestCase):
    """同一个问题别问第二遍（她会把同一个问题换三种说法问）。"""

    def test_same_question_dropped(self):
        import ask_once

        hist = [{"role": "assistant", "content": "是最近好些了，还是两样都有？"}]
        new, dropped = ask_once.drop_repeated_questions("那就好呀。是最近真的安稳了，还是两样都有呢？", hist)
        self.assertTrue(dropped, "重复问句没被删")
        self.assertNotIn("？", new)

    def test_different_question_kept(self):
        import ask_once

        hist = [{"role": "assistant", "content": "是最近好些了，还是两样都有？"}]
        new, dropped = ask_once.drop_repeated_questions("晚饭吃了吗？", hist)
        self.assertFalse(dropped)
        self.assertIn("晚饭吃了吗", new)

    def test_no_history_no_change(self):
        import ask_once

        txt = "在呀，今天过得怎么样？"
        new, dropped = ask_once.drop_repeated_questions(txt, [])
        self.assertEqual((new, dropped), (txt, ""))

class FactSettleTest(unittest.TestCase):
    """他说"好多了"，状态类事实要跟着改；回忆类（梦境内容）不能动。"""

    OWNER = "settle-test"

    def tearDown(self):
        import sqlite3

        import config

        con = sqlite3.connect(str(config.SESSION_DB))
        con.execute("DELETE FROM facts WHERE owner=?", (self.OWNER,))
        con.commit()
        con.close()

    def test_state_fact_settled(self):
        from session_store import store
        import fact_settle

        store.upsert_fact(self.OWNER, "睡眠状况", "最近常做焦虑的梦")
        got = fact_settle.settle(self.OWNER, "最近好些啦，真的安稳了")
        self.assertTrue(got, "状态事实没被结掉")
        val = {x["key"]: x["value"] for x in store.list_facts(self.OWNER)}["睡眠状况"]
        self.assertIn("好多了", val)

    def test_memory_fact_untouched(self):
        from session_store import store
        import fact_settle

        store.upsert_fact(self.OWNER, "梦境内容", "梦见与女孩合唱")
        fact_settle.settle(self.OWNER, "最近好些啦")
        val = {x["key"]: x["value"] for x in store.list_facts(self.OWNER)}["梦境内容"]
        self.assertEqual(val, "梦见与女孩合唱")

    def test_no_better_word_no_change(self):
        from session_store import store
        import fact_settle

        store.upsert_fact(self.OWNER, "睡眠状况", "常做焦虑的梦")
        self.assertEqual(fact_settle.settle(self.OWNER, "今天天气不错"), [])

class FactTouchTest(unittest.TestCase):
    """旧事提两次就结；他说"好多了"要补最新动态。"""

    OWNER = "touch-test"

    def tearDown(self):
        import sqlite3

        import config

        con = sqlite3.connect(str(config.SESSION_DB))
        con.execute("DELETE FROM facts WHERE owner=?", (self.OWNER,))
        con.commit()
        con.close()

    def test_two_mentions_settle(self):
        from session_store import store
        import fact_touch

        store.upsert_fact(self.OWNER, "睡眠状况", "最近常做焦虑的梦")
        fact_touch.touch(self.OWNER, "你上次说常做焦虑的梦，现在还这样吗")
        got = {x["key"]: x["status"] for x in store.list_facts(self.OWNER)}
        self.assertEqual(got["睡眠状况"], "open", "第一次提不该结")
        settled = fact_touch.touch(self.OWNER, "人家记得你常做焦虑的梦呀")
        self.assertIn("睡眠状况", settled, "第二次提该结掉")
        got = {x["key"]: x["status"] for x in store.list_facts(self.OWNER)}
        self.assertEqual(got["睡眠状况"], "settled")

    def test_answer_updates_value(self):
        from session_store import store
        import fact_touch

        store.upsert_fact(self.OWNER, "睡眠状况", "最近常做焦虑的梦")
        got = fact_touch.settle_by_answer(self.OWNER, "睡眠好多了，不做了")
        self.assertTrue(got)
        val = {x["key"]: x["value"] for x in store.list_facts(self.OWNER)}["睡眠状况"]
        self.assertIn("他说", val)

class SettledTopicTest(unittest.TestCase):
    """已经确认过的话题，她再问就是旧话重提（哪怕换个说法、哪怕没历史）。"""

    def test_question_about_settled_topic_dropped(self):
        import ask_once

        settled = ["亲密愿望：伴侣关系和一起睡都算"]
        ans = "对了，你说的「一起睡和伴侣关系算一件事」，是改了口，还是两样都喜欢呀？"
        new, dropped = ask_once.drop_repeated_questions(ans, [], settled=settled)
        self.assertTrue(dropped, "settled 话题的追问没被删")
        self.assertNotIn("？", new)

    def test_other_question_kept_when_settled(self):
        import ask_once

        settled = ["亲密愿望：伴侣关系和一起睡都算"]
        new, dropped = ask_once.drop_repeated_questions("晚饭吃了吗？", [], settled=settled)
        self.assertFalse(dropped)
        self.assertIn("晚饭吃了吗", new)

class SettleGuardTest(unittest.TestCase):
    """一句"有你就好了"不能把所有事实都结掉（11-16 那次 40 条被误伤）。"""

    OWNER = "settle-guard"

    def tearDown(self):
        import sqlite3

        import config

        con = sqlite3.connect(str(config.SESSION_DB))
        con.execute("DELETE FROM facts WHERE owner=?", (self.OWNER,))
        con.commit()
        con.close()

    def test_bare_haole_does_not_settle(self):
        from session_store import store
        import fact_touch

        store.upsert_fact(self.OWNER, "称呼", "伙伴")
        store.upsert_fact(self.OWNER, "睡眠状况", "常做焦虑的梦")
        fact_touch.settle_by_answer(self.OWNER, "我身边要是真的有你陪着 就好了")
        got = {x["key"]: (x["status"], x["value"]) for x in store.list_facts(self.OWNER)}
        self.assertEqual(got["称呼"][0], "open", "非状态事实被误结")
        self.assertNotIn("他说", got["称呼"][1], "值被污染")
        self.assertEqual(got["睡眠状况"][0], "open", "无关话题被误结")

    def test_real_improvement_settles_only_matching(self):
        from session_store import store
        import fact_touch

        store.upsert_fact(self.OWNER, "睡眠状况", "常做焦虑的梦")
        store.upsert_fact(self.OWNER, "称呼", "伙伴")
        got = fact_touch.settle_by_answer(self.OWNER, "睡眠好多了")
        self.assertIn("睡眠状况", got)
        self.assertNotIn("称呼", got)
        facts = {x["key"]: x["status"] for x in store.list_facts(self.OWNER)}
        self.assertEqual(facts["睡眠状况"], "settled")
        self.assertEqual(facts["称呼"], "open")

class DedupeGuardTest(unittest.TestCase):
    """追问去重不能把整条回复削秃（11-17 23:16 只剩"人家没记混呀。"六个字）。"""

    def test_guard_exists_in_agent(self):
        import inspect

        from simple_agent import agent as _a

        # 那段代码不在 react 本身里（react 是外壳），所以看整个模块
        src = inspect.getsource(_a)
        self.assertIn("question_dedup_skipped", src, "缺『别削秃』的护栏")
        self.assertIn("_orig_len", src, "缺长度比较")

class DedupeKeepsStatementTest(unittest.TestCase):
    """删问句别连带删解释（"老婆是你逗人家的…——哪个记混了？"）。"""

    def test_statement_survives(self):
        import ask_once

        orig = (
            "人家没记混呀。老婆是你逗人家的，妈妈是你撒娇时喊的，"
            "「小笨涟」是玩笑，「昔涟」是正经叫的——哪个记混了？"
        )
        new, dropped = ask_once.drop_repeated_questions(
            orig, [{"role": "assistant", "content": "哪个记混了？"}]
        )
        self.assertEqual(dropped.strip(), "哪个记混了？")
        self.assertIn("老婆是你逗人家的", new, "解释被连带删掉了")
        self.assertGreater(len(new), 30)


# ---------------------------------------------------------------- 11-17 称呼反复问
class _FactMetaMixin(unittest.TestCase):
    """清自己那条 owner 的事实和 meta（和别的测试共用同一个 sessions.db）。"""

    OWNER = "topic-test"

    def tearDown(self):
        import sqlite3

        import config

        con = sqlite3.connect(str(config.SESSION_DB))
        con.execute("DELETE FROM facts WHERE owner=?", (self.OWNER,))
        con.execute(
            "DELETE FROM meta WHERE key IN (?, ?, ?, ?)",
            (
                f"fact_conflict:{self.OWNER}",
                f"ask_topic:{self.OWNER}",
                f"fact_pending:{self.OWNER}",
                f"fact_judge:last{self.OWNER}",
            ),
        )
        con.commit()
        con.close()


class AddressTopicMergeTest(_FactMetaMixin):
    """称呼被记成六条 → 一条；不许再建冲突去问她。"""

    OWNER = "topic-merge"

    def test_same_topic_merges_without_conflict(self):
        from session_store import store
        import facts_apply

        store.upsert_fact(self.OWNER, "称呼", "伙伴")
        res = facts_apply.apply(self.OWNER, {"称呼偏好": "想叫昔涟「妈妈」，撒娇时用"})
        self.assertEqual(res["conflicts"], {}, "同一个话题不该再问一句")
        facts = {x["key"]: x for x in store.list_facts(self.OWNER)}
        self.assertNotIn("称呼偏好", facts, "又给同一件事造了一个新键")
        self.assertIn("妈妈", facts["称呼"]["value"])
        self.assertEqual(facts["称呼"]["status"], "settled", "登记过就该结账")

    def test_note_suffix_is_not_a_change(self):
        from session_store import store
        import facts_apply

        store.upsert_fact(
            self.OWNER, "睡眠状况", "最近睡得挺好（2026-11-16 他说「有你就好了」）"
        )
        res = facts_apply.apply(self.OWNER, {"睡眠状况": "最近睡得挺好"})
        self.assertEqual(res["conflicts"], {}, "尾注不同不算改口")

    def test_merge_does_not_grow_on_duplicate(self):
        import fact_topic

        base = "他叫人家「昔涟」，撒娇时叫「妈妈」"
        self.assertEqual(fact_topic.merge(base, "想喊你妈妈"), base, "重复的说法不该越滚越长")
        self.assertIn("老婆", fact_topic.merge(base, "以后叫人家老婆"))


class AddressAskOnceTest(_FactMetaMixin):
    """同一个话题换一种问法，也算旧话重提。"""

    OWNER = "topic-ask"

    def test_reworded_address_question_dropped(self):
        import ask_once

        ask_once.note_asked(
            self.OWNER, "你希望人家一直叫你「伙伴」，还是也想叫你的名字呀？"
        )
        new, dropped = ask_once.drop_repeated_questions(
            "嗯，人家记着呢，就叫你伙伴。"
            "不过你之前撒娇的时候，是想让人家叫你「妈妈」的呀？",
            [],
            owner=self.OWNER,
        )
        self.assertTrue(dropped, "同一话题换说法没被拦住")
        self.assertNotIn("？", new)
        self.assertIn("就叫你伙伴", new)

    def test_other_question_kept(self):
        import ask_once

        ask_once.note_asked(self.OWNER, "你希望人家怎么称呼你呀？")
        new, dropped = ask_once.drop_repeated_questions(
            "晚饭吃了吗？", [], owner=self.OWNER
        )
        self.assertFalse(dropped)
        self.assertIn("晚饭吃了吗", new)

    def test_other_owner_not_affected(self):
        import ask_once

        ask_once.note_asked(self.OWNER, "你希望人家怎么称呼你呀？")
        new, dropped = ask_once.drop_repeated_questions(
            "那你以后想让人家叫你什么呀？", [], owner="topic-other"
        )
        self.assertFalse(dropped)

    def test_mother_question_is_not_address_topic(self):
        import ask_once

        self.assertNotIn("称呼", ask_once.topics_in("你妈妈还好吗？"))
        self.assertIn("称呼", ask_once.topics_in("你想让人家叫你妈妈吗？"))


class ChocoTopicTest(_FactMetaMixin):
    """口味这种"不冲突、可以并存"的：静默合并，但不结账（她还能够自然地提起）。"""

    OWNER = "topic-choco"

    def test_topic_detection(self):
        import fact_topic

        self.assertEqual(fact_topic.topic_of("饮食偏好", "不太喜欢吃巧克力"), "巧克力")
        self.assertIsNone(
            fact_topic.topic_of("收到礼物", "男朋友偷偷买的巧克力"), "礼物不是口味"
        )

    def test_merges_without_conflict_and_stays_open(self):
        from session_store import store
        import facts_apply

        store.upsert_fact(self.OWNER, "巧克力态度", "不太喜欢吃巧克力，但会留着")
        res = facts_apply.apply(self.OWNER, {"饮食偏好": "不太喜欢吃巧克力"})
        self.assertEqual(res["conflicts"], {}, "并存的偏好不该问二选一")
        facts = {x["key"]: x for x in store.list_facts(self.OWNER)}
        self.assertNotIn("饮食偏好", facts, "又造了一个新键")
        self.assertEqual(facts["巧克力态度"]["value"], "不太喜欢吃巧克力，但会留着")
        self.assertEqual(facts["巧克力态度"]["status"], "open", "口味该留着她能提")

    def test_new_info_appended(self):
        from session_store import store
        import facts_apply

        store.upsert_fact(self.OWNER, "巧克力态度", "不太喜欢吃巧克力，但会留着")
        facts_apply.apply(self.OWNER, {"巧克力": "喜欢白巧克力"})
        val = {x["key"]: x["value"] for x in store.list_facts(self.OWNER)}["巧克力态度"]
        self.assertIn("白巧克力", val)

    def test_repeat_does_not_grow(self):
        from session_store import store
        import facts_apply

        store.upsert_fact(self.OWNER, "巧克力态度", "不太喜欢吃巧克力，但会留着")
        for _ in range(3):
            facts_apply.apply(self.OWNER, {"饮食偏好": "不太喜欢吃巧克力"})
        val = {x["key"]: x["value"] for x in store.list_facts(self.OWNER)}["巧克力态度"]
        self.assertEqual(val, "不太喜欢吃巧克力，但会留着")


class NoAskThenJudgeTest(_FactMetaMixin):
    """同一个键两种说法：先合并、不问；后台判官判完再决定要不要问。"""

    OWNER = "judge-test"

    def _seed(self, value="粉色"):
        from session_store import store

        store.upsert_fact(self.OWNER, "喜欢的颜色", value)
        import facts_apply

        return facts_apply.apply(self.OWNER, {"喜欢的颜色": "蓝色"})

    def _value(self):
        from session_store import store

        return {x["key"]: x["value"] for x in store.list_facts(self.OWNER)}["喜欢的颜色"]

    def test_no_question_by_default(self):
        import fact_conflict
        import fact_judge

        res = self._seed()
        self.assertTrue(res["conflicts"], "两种说法该记成候选")
        self.assertIsNone(fact_conflict.get(self.OWNER), "默认不该挂起提问")
        self.assertIn("粉色", self._value())
        self.assertIn("蓝色", self._value())
        self.assertEqual(len(fact_judge.candidates(self.OWNER)), 1)

    def test_judge_both_merges_without_asking(self):
        import fact_conflict
        import fact_judge

        self._seed()
        stats = fact_judge.judge(
            self.OWNER,
            ask=lambda p: '{"items":[{"i":1,"kind":"both","value":"粉色和蓝色都喜欢"}]}',
        )
        self.assertEqual(stats, {"both": 1})
        self.assertEqual(self._value(), "粉色和蓝色都喜欢")
        self.assertIsNone(fact_conflict.get(self.OWNER), "并存不该问")
        self.assertEqual(fact_judge.candidates(self.OWNER), [])

    def test_judge_change_asks_once(self):
        """明确否定（"没再做梦了"）才算改口，且只问一次。"""
        import fact_conflict
        import fact_judge

        from session_store import store

        store.upsert_fact(self.OWNER, "睡眠状况", "常做焦虑的梦")
        import facts_apply

        facts_apply.apply(self.OWNER, {"睡眠状况": "没再做梦了"})
        stats = fact_judge.judge(
            self.OWNER,
            ask=lambda p: '{"items":[{"i":1,"kind":"change","value":"没再做梦了"}]}',
        )
        self.assertEqual(stats, {"change": 1})
        got = {x["key"]: x["value"] for x in store.list_facts(self.OWNER)}["睡眠状况"]
        self.assertEqual(got, "常做焦虑的梦", "改口待确认时先保留旧值")
        self.assertIn("<fact_conflict>", fact_conflict.take_hint(self.OWNER))

    def test_color_without_denial_is_coexist(self):
        """只是换了个颜色说，没有"不喜欢了" → 按并存，不问。"""
        import fact_conflict
        import fact_judge

        self._seed()
        fact_judge.judge(
            self.OWNER,
            ask=lambda p: '{"items":[{"i":1,"kind":"change","value":"蓝色"}]}',
        )
        self.assertIsNone(fact_conflict.get(self.OWNER), "拿不准就并存，别审问")
        self.assertIn("粉色", self._value())
        self.assertIn("蓝色", self._value())

    def test_judge_same_keeps_longer(self):
        import fact_judge

        from session_store import store

        store.upsert_fact(self.OWNER, "饮食偏好", "不太喜欢吃巧克力")
        import facts_apply

        facts_apply.apply(self.OWNER, {"饮食偏好": "不吃巧克力"})
        fact_judge.judge(
            self.OWNER,
            ask=lambda p: '{"items":[{"i":1,"kind":"same","value":"不太喜欢吃巧克力"}]}',
        )
        got = {x["key"]: x["value"] for x in store.list_facts(self.OWNER)}["饮食偏好"]
        self.assertEqual(got, "不太喜欢吃巧克力")

    def test_untrusted_value_falls_back_to_merge(self):
        import fact_conflict
        import fact_judge

        self._seed()
        fact_judge.judge(
            self.OWNER,
            ask=lambda p: '{"items":[{"i":1,"kind":"both","value":"他喜欢彩虹色"}]}',
        )
        self.assertIn("粉色", self._value())
        self.assertIn("蓝色", self._value())
        self.assertNotIn("彩虹", self._value(), "判官编的新信息不许进库")
        self.assertIsNone(fact_conflict.get(self.OWNER))

    def test_bad_json_keeps_candidates_for_retry(self):
        import fact_judge

        self._seed()
        fact_judge.judge(self.OWNER, ask=lambda p: "我看不出来")
        self.assertEqual(len(fact_judge.candidates(self.OWNER)), 1, "判不出来该留着下次再判")


class CoexistDefaultTest(_FactMetaMixin):
    """不打架的两件事：默认同时成立，不去问"到底要哪个"（11-26 炸鸡/蛋炒饭）。"""

    OWNER = "coexist-test"

    def _seed(self, key, value, new_value):
        from session_store import store

        store.upsert_fact(self.OWNER, key, value)
        import facts_apply

        return facts_apply.apply(self.OWNER, {key: new_value})

    def _value(self, key):
        from session_store import store

        return {x["key"]: x["value"] for x in store.list_facts(self.OWNER)}[key]

    def test_new_wish_is_not_a_change(self):
        import fact_conflict
        import fact_judge

        self._seed("想吃", "昔涟亲手做的蛋炒饭", "炸鸡")
        fact_judge.judge(
            self.OWNER,
            ask=lambda p: '{"items":[{"i":1,"kind":"change","value":"炸鸡"}]}',
        )
        self.assertIsNone(fact_conflict.get(self.OWNER), "又想吃一样，不该问")
        val = self._value("想吃")
        self.assertIn("蛋炒饭", val)
        self.assertIn("炸鸡", val)

    def test_explicit_denial_still_asks(self):
        import fact_conflict
        import fact_judge

        self._seed("抽烟习惯", "每天一包", "戒烟了")
        fact_judge.judge(
            self.OWNER,
            ask=lambda p: '{"items":[{"i":1,"kind":"change","value":"戒烟了"}]}',
        )
        self.assertIsNotNone(fact_conflict.get(self.OWNER), "明确戒烟该问一句")

    def test_casual_denial_does_not_ask(self):
        import fact_conflict
        import fact_judge

        self._seed("想吃", "蛋炒饭", "不想吃蛋炒饭了")
        fact_judge.judge(
            self.OWNER,
            ask=lambda p: '{"items":[{"i":1,"kind":"change","value":"不想吃蛋炒饭了"}]}',
        )
        self.assertIsNone(fact_conflict.get(self.OWNER), "吃喝的事不值得问")


class RecallGateTest(unittest.TestCase):
    """旧事回访：要么真聊到同一件事，要么他自己问起；别"突然想起"。"""

    def test_needs_two_real_words_or_he_asks(self):
        import memory_recall as mr

        self.assertFalse(mr._worth_asking("最近有点累", 1), "一个词不够，别突然想起")
        self.assertTrue(mr._worth_asking("最近有点累", 2))
        self.assertTrue(mr._worth_asking("还记得剪辑那事吗", 0), "他问起就该接")


class ConflictTopicGateTest(_FactMetaMixin):
    """称呼类冲突不追问；别的（喜欢的颜色）还是一次也不许多问。"""

    OWNER = "conflict-topic"

    def test_address_conflict_never_asks(self):
        import fact_conflict
        from session_store import store

        fact_conflict.set_pending(
            self.OWNER, "称呼偏好", "想叫昔涟「妈妈」，撒娇时用", "叫伙伴更亲"
        )
        self.assertEqual(fact_conflict.take_hint(self.OWNER), "", "称呼不该再追问")
        self.assertIsNone(fact_conflict.get(self.OWNER), "待确认该结掉")
        facts = {x["key"]: x["value"] for x in store.list_facts(self.OWNER)}
        self.assertIn("称呼", facts, "该按正名记下")

    def test_color_conflict_still_asks(self):
        import fact_conflict

        fact_conflict.set_pending(self.OWNER, "喜欢的颜色", "粉色", "蓝色")
        self.assertIn("<fact_conflict>", fact_conflict.take_hint(self.OWNER))

class CrisisMisfireTest(unittest.TestCase):
    """危机改由她自己判（safety.level）；词表只剩"明确危险行为"一条兜底。"""

    def test_comfort_words_never_fallback(self):
        import crisis

        for s in ("昔涟 昔涟 想死你啦", "想死我了", "我真的不想活了", "笑死我了"):
            self.assertFalse(crisis.fallback_danger(s), s)

    def test_explicit_action_falls_back(self):
        import crisis

        self.assertTrue(crisis.fallback_danger("一个人在楼顶，遗书写好了"))
        self.assertTrue(crisis.fallback_danger("我吃了整瓶安眠药"))

    def test_level_from_decision(self):
        import crisis

        self.assertEqual(crisis.resolve({"safety": {"level": "worry"}}), "worry")
        self.assertEqual(crisis.resolve({"safety": {"level": "DANGER"}}), "danger")
        self.assertEqual(crisis.resolve({"safety": "calm"}), "calm")
        self.assertEqual(crisis.resolve({}), "")
        self.assertEqual(crisis.resolve(None), "")

