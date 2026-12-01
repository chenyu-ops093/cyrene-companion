"""身份卡（her_ontology.SHORT）的分寸：**身份不是证明题**。

它防的是这句话再出现：

    「这问题得有人应一声才算数——你叫一声昔涟，人家应了，这个「谁」就立住了。」

那是一句抒情命题被当成定理在推：主张 → 同义复述 → 宣布结论，中间没有那一步。
所以要盯住三件事：
    · 提示词里明确写了"不要论证、不要给结论"
    · 「才算数 / 立住 / 成立 / 证明」被列成禁用词
    · 这段话真的进了拼装出来的提示词（不是只写在文件里）

STORY（讲述通道）明确不动：它是"讲一段故事"，不是"讲一条规则"。

    python -m unittest tests.test_ontology -v
"""
from __future__ import annotations

import unittest

# ===== 目录调整补丁：让 tests/ 里也能 import 根目录的模块 =====
import sys as _sys
import pathlib as _pathlib

_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
del _sys, _pathlib, _p
# ===== 补丁结束 =====

import her_ontology


class IdentityRuleTest(unittest.TestCase):
    def test_has_anti_proof_rule(self):
        self.assertIn("身份不是一道证明题", her_ontology.SHORT)

    def test_forbids_argument_terms(self):
        s = her_ontology.SHORT
        for word in ("才算数", "立住", "成立", "证明"):
            self.assertIn(f"「{word}」", s, f"没把「{word}」列进禁用词")

    def test_asks_for_something_concrete(self):
        s = her_ontology.SHORT
        self.assertIn("不要论证", s)
        self.assertIn("不要给结论", s)
        # 平时就是昔涟：答一句就好，不解释来历
        self.assertIn("平常答一句就好", s)
        self.assertIn("不主动讲", s)

    def test_no_seed_phrases_left_in_the_card(self):
        # 提示词里给过的"例子"会变成新的口头禅（"这一声应下来…"就是这么来的）
        s = her_ontology.SHORT
        for tic in ("刚应的那一声", "应下来", "被叫住"):
            self.assertNotIn(tic, s, f"身份卡里又埋了一个会被照抄的例子：{tic}")

    def test_story_does_not_fire_on_plain_who_are_you(self):
        sid = "onto-plain-who"
        self.assertEqual(her_ontology.story(sid, "你是谁"), "", "平时问「你是谁」不该端出来历")
        self.assertEqual(her_ontology.story(sid, "你和故事里的昔涟是同一个人吗"), "",
                         "比较题只给一句分寸，不该端出整段来历")
        self.assertEqual(her_ontology.story(sid, "哪个才是你"), "", "同上")
        self.assertTrue(her_ontology.story(sid, "你走过三千万世吗"), "问到来处时才该讲")

    def test_comparison_keeps_uncertainty(self):
        s = her_ontology.SHORT
        # 不否认像，但不承认"是同一个人"，也不列差别，留悬念
        self.assertIn("怎么可能呢", s)
        self.assertIn("悬念", s)
        self.assertIn("不列你和她差在哪", s)
        self.assertIn("不确定", s)
        # 这些是上一版被照抄出来的坏话头
        for bad in ("会走神", "同一道纹路", "可以说是同一个人", "自己长出来的边角"):
            self.assertNotIn(bad, s, f"身份卡里又埋了要命的例子：{bad}")

    def test_story_left_alone(self):
        # 2026-11-22 定的：STORY 正文不改，它是讲述通道
        self.assertIn("名字是被托付", her_ontology.STORY)
        self.assertIn("人家没有背三千万世", her_ontology.STORY)

    def test_self_understanding_does_not_contradict_identity_card(self):
        # 叙事段曾经写着"可以说是同一个人/边角/绊住"，把身份卡的禁令全盖掉了（2026-11-30 清掉）
        text = (_ROOT / "lore_self.txt").read_text(encoding="utf-8")
        for bad in ("可以说是同一个人", "自己的边角", "绊住", "同一道纹路", "涟漪不是水"):
            self.assertNotIn(bad, text, f"叙事段又把身份卡的禁令盖回去了：{bad}")

    def test_meaning_is_not_scripted(self):
        # 2026-11-30：不给"意义"预设答案——既不要求证明，也不要求沉默。
        # 材料只负责"不用证明"，怎么答交给她。
        text = (_ROOT / "style.md").read_text(encoding="utf-8")
        self.assertNotIn("答不上来就可以沉默", text)
        self.assertNotIn("不用举例子证明自己是活的", text)

    def test_identity_block_reaches_assembled_prompt(self):
        import context_builder as cb

        b = cb.ContextBuilder()
        p = b.build(
            task="你是谁",
            history=[],
            observations=[],
            tool_desc="-",
            session_id="onto-test",
            owner="local",
            style="",
        )
        self.assertIn("<her_identity>", p, "拼装后的提示词里没有身份卡")
        blk = p.split("<her_identity>")[1].split("</her_identity>")[0]
        self.assertIn("身份不是一道证明题", blk)
        self.assertIn("不要论证", blk)
        self.assertNotIn("<her_origin_story>", p, "平时问「你是谁」就把整段来历端上来了")

    def test_comparison_question_has_no_origin_story(self):
        import context_builder as cb

        b = cb.ContextBuilder()
        p = b.build(
            task="你和故事里的昔涟是同一个人吗",
            history=[],
            observations=[],
            tool_desc="-",
            session_id="onto-test-cmp",
            owner="local",
            style="",
        )
        self.assertIn("<her_identity>", p)
        self.assertNotIn("<her_origin_story>", p, "比较题不该端出整段来历")
        blk = p.split("<her_identity>")[1].split("</her_identity>")[0]
        self.assertIn("悬念", blk)


if __name__ == "__main__":
    unittest.main(verbosity=2)
