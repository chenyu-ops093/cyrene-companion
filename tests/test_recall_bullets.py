"""记性题的三个零件：问法识别、自述抽取、重叠判断。"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import context_builder as cbm
from simple_agent.agent import _overlap2


class RecallAskTest(unittest.TestCase):
    def test_ask_phrasings(self):
        for q in (
            "你还记得我刚才跟你说过什么吗？",
            "你记得我今天说过什么吗？",
            "记得我前面说的吗",
            "我刚才说的事你还记得吧",
            "我说过什么来着",
            "之前说的话你忘了？",
        ):
            self.assertTrue(cbm._RECALL_ASK_RE.search(q), q)

    def test_normal_talk_not_matched(self):
        for q in ("今天有点累", "你在干嘛呀", "记得早点睡", "帮我记住买牛奶"):
            self.assertFalse(cbm._RECALL_ASK_RE.search(q), q)


class RecallBulletsTest(unittest.TestCase):
    def _hist(self, *texts):
        h = []
        for t in texts:
            h += [{"role": "user", "content": t}, {"role": "assistant", "content": "嗯"}]
        return h

    def test_picks_state_sentences(self):
        h = self._hist(
            "今天开会开了三个小时，脑子都木了",
            "昨天看的电影很好看",
            "我最近胃口不太好，吃什么都觉得没味道",
            "帮我推荐首歌",
        )
        got = cbm.recall_bullets(h)
        self.assertEqual(len(got), 2)
        self.assertTrue(any("脑子都木" in x for x in got))
        self.assertTrue(any("胃口" in x for x in got))

    def test_skips_the_recall_question_itself(self):
        h = self._hist("今天忙得头昏脑胀", "你还记得我刚才说过的吗")
        got = cbm.recall_bullets(h)
        self.assertEqual(len(got), 1)
        self.assertIn("头昏", got[0])

    def test_mute_words_filtered(self):
        h = self._hist("今天忙得头昏脑胀", "小时候的事我想再听听")
        got = cbm.recall_bullets(h, mute_words=("小时候",))
        # 被消音的那句不能带出来；剩下的照常返回
        self.assertFalse(any("小时候" in x for x in got))
        self.assertEqual(got, ["今天忙得头昏脑胀"])


class OverlapTest(unittest.TestCase):
    def test_overlap_counts_shared_bigrams(self):
        self.assertGreaterEqual(_overlap2("你说今天先不聊工作了", "今天先不聊工作了。"), 5)
        self.assertEqual(_overlap2("今天天气很好", "换工作的事再说"), 0)
        self.assertEqual(_overlap2("", "任何"), 0)


if __name__ == "__main__":
    unittest.main()
