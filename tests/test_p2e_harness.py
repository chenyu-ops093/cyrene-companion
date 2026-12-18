"""P2-E harness 的纯逻辑测试（不跑子进程/不读正式库）。"""

import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_EVAL = _ROOT / "scripts" / "eval"
for p in (str(_ROOT), str(_EVAL)):
    if p not in sys.path:
        sys.path.insert(0, p)
os.environ.setdefault("XILIAN_NO_EMBED", "1")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _EVAL / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class P2EStubTest(unittest.TestCase):
    def test_stub_recall_owner_scope_and_lexical_match(self):
        w = _load("p2e_memory_quality_worker")
        st = w.StubMemory()
        st.add_memory("我喜欢在雨天抱着热茶看书。", "雨天配热茶", owner="a")
        st.add_memory("别人的暗号是紫罗兰。", "记住了", owner="b")
        r = st.recall("雨天适合做什么？", owner="a", n_memory=3)
        self.assertIn("热茶", r.get("memory", ""))
        self.assertNotIn("紫罗兰", r.get("memory", ""))
        r2 = st.recall("紫罗兰的暗号是什么？", owner="b", n_memory=3)
        self.assertIn("紫罗兰", r2.get("memory", ""))
        self.assertNotIn("热茶", r2.get("memory", ""))

    def test_corpus_sizes_match(self):
        w = _load("p2e_memory_quality_worker")
        self.assertEqual(len(w.EPISODES), len(w.PROBES))
        self.assertGreaterEqual(len(w.EPISODES), 8)


class P2EReportTest(unittest.TestCase):
    def test_markdown_shows_vector_vs_stub(self):
        m = _load("p2e_memory_quality")
        mk = {"case": "vecdiff", "backend": "stub", "checks": [], "passed": 2, "total": 2,
              "accuracy": 8, "probe_total": 10, "leak": 0,
              "probes": [{"probe": "q", "ok": True}]}
        mv = {"case": "vecdiff", "backend": "vector", "checks": [], "passed": 2, "total": 2,
              "accuracy": 7, "probe_total": 10, "leak": 0,
              "probes": [{"probe": "q", "ok": False}]}
        md = m.to_markdown([mk, mv])
        self.assertIn("8 / 10", md)
        self.assertIn("7 / 10", md)
        self.assertIn("-1", md)


if __name__ == "__main__":
    unittest.main()
