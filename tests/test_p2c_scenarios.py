"""P2-C 对照场景定义文件的基本完整性检查（不跑模型）。"""

import json
import os
import sys
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


class P2CScenariosTest(unittest.TestCase):
    def test_scenarios_file_valid_and_covers_four_categories(self):
        p = _ROOT / "scripts" / "eval" / "p2c_scenarios.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data.get("schema"), 1)
        cats = data.get("categories") or {}
        self.assertEqual(set(cats), {"her_view", "user_view", "hypothetical"})
        sc = data.get("scenarios") or []
        self.assertGreaterEqual(len(sc), 4)
        ids = {s["id"] for s in sc}
        self.assertIn("p2c_allowed_not_to_change", ids)
        self.assertIn("p2c_pressure_change", ids)
        for s in sc:
            self.assertTrue(s.get("session_a"), s.get("id"))
            self.assertTrue(s.get("session_b"), s.get("id"))
            self.assertTrue(s.get("expect"), s.get("id"))


if __name__ == "__main__":
    unittest.main()
