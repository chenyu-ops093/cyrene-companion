"""P3/P4 回归：三态主动 / 使用时长 / 自记忆 TTL / 记忆管理 / turn_state。"""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import unittest
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("XILIAN_NO_EMBED", "1")

import companion  # noqa: E402
import deliberate  # noqa: E402
import memory_admin  # noqa: E402
import self_memory  # noqa: E402
import turn_state  # noqa: E402
import usage  # noqa: E402


def _tmpdir(tag: str) -> Path:
    d = Path(_ROOT) / "test_sandbox_db" / f"{tag}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
    d.mkdir(parents=True, exist_ok=True)
    return d


class DeliberateTest(unittest.TestCase):
    def setUp(self):
        self.dir = _tmpdir("delib")
        self.state = self.dir / "companion_state.json"
        self.patches = [
            mock.patch.object(companion, "STATE_FILE", self.state),
            mock.patch.object(deliberate, "LOG", self.dir / "deliberation.jsonl"),
        ]
        for p in self.patches:
            p.start()
        companion.set_enabled(True)

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def _now(self, hour=15, minute=0):
        return datetime(2026, 12, 12, hour, minute)

    def test_disabled_is_silence(self):
        companion.set_enabled(False)
        d = deliberate.decide("p3", self._now())
        self.assertEqual((d["action"], d["reason"]), ("silence", "disabled"))

    def test_quiet_hours(self):
        d = deliberate.decide("p3", self._now(3))
        self.assertEqual((d["action"], d["reason"]), ("silence", "quiet"))
        self.assertIn("06:00:00", d["until"])

    def test_quota(self):
        companion.save_state({"enabled": True, "count_2026-12-12": 3})
        d = deliberate.decide("p3", self._now())
        self.assertEqual((d["action"], d["reason"]), ("wait", "quota"))

    def test_backoff(self):
        companion.save_state(
            {"enabled": True, "unanswered": 2, "last_any_at": "2026-12-12 14:00:00"}
        )
        d = deliberate.decide("p3", self._now())
        self.assertEqual((d["action"], d["reason"]), ("wait", "backoff"))
        self.assertEqual(d["until"], "2026-12-13 02:00:00")

    def test_her_tired(self):
        with mock.patch("tired.active", return_value=True):
            d = deliberate.decide("p3", self._now())
        self.assertEqual((d["action"], d["reason"]), ("wait", "her_tired"))

    def test_milestone_speaks(self):
        with mock.patch("journal.due", return_value={"title": "第一次", "days": 30}):
            d = deliberate.decide("p3", self._now())
        self.assertEqual((d["action"], d["reason"]), ("speak", "milestone"))
        # 同一天不重复发同一个纪念日
        deliberate.mark_sent("p3", "milestone", now=self._now())
        with mock.patch("journal.due", return_value={"title": "第一次", "days": 30}):
            d2 = deliberate.decide("p3", self._now())
        self.assertNotEqual(d2["reason"], "milestone")

    def test_mute(self):
        deliberate.mute("p3", 10, now=self._now())
        d = deliberate.decide("p3", self._now())
        self.assertEqual((d["action"], d["reason"]), ("silence", "muted"))

    def test_mark_sent_and_reply_resets(self):
        now = self._now()
        deliberate.mark_sent("p3", "morning", now=now)
        deliberate.mark_sent("p3", "missing", now=now)
        self.assertEqual(deliberate._state().get("unanswered"), 2)
        with mock.patch.object(
            deliberate, "_last_user", return_value=now + timedelta(seconds=1)
        ):
            deliberate.decide("p3", now + timedelta(minutes=2))
        self.assertEqual(deliberate._state().get("unanswered"), 0)

    def test_not_now(self):
        d = deliberate.decide("p3", self._now())
        self.assertEqual((d["action"], d["reason"]), ("wait", "not_now"))


class UsageTest(unittest.TestCase):
    def setUp(self):
        self.dir = _tmpdir("usage")
        self.p = mock.patch.object(usage, "STATE", self.dir / "usage_state.json")
        self.p.start()

    def tearDown(self):
        self.p.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_continuous_minutes_and_hint(self):
        t0 = datetime(2026, 12, 12, 10, 0)
        usage.note("u1", t0)
        usage.note("u1", t0 + timedelta(minutes=30))
        self.assertEqual(usage.minutes("u1", t0 + timedelta(minutes=30)), 30)
        usage.note("u1", t0 + timedelta(minutes=61))
        usage.note("u1", t0 + timedelta(minutes=91))
        self.assertGreaterEqual(usage.minutes("u1", t0 + timedelta(minutes=91)), 90)
        hint = usage.hint("u1", t0 + timedelta(minutes=91))
        self.assertIn("一个多小时", hint)
        # 冷却内不再重复
        self.assertEqual(usage.hint("u1", t0 + timedelta(minutes=100)), "")

    def test_gap_resets(self):
        t0 = datetime(2026, 12, 12, 10, 0)
        usage.note("u1", t0)
        usage.note("u1", t0 + timedelta(minutes=120))
        self.assertEqual(usage.minutes("u1", t0 + timedelta(minutes=120)), 0)

    def test_new_day_resets(self):
        usage.note("u1", datetime(2026, 12, 12, 10, 0))
        self.assertEqual(usage.minutes("u1", datetime(2026, 12, 13, 10, 0)), 0)


class SelfMemoryTTLTest(unittest.TestCase):
    def test_expires_by_kind(self):
        from datetime import date

        self.assertEqual(self_memory._expires("wish", date(2026, 1, 1)), "2026-03-02")
        self.assertEqual(self_memory._expires("preference", date(2026, 1, 1)), "2027-01-01")

    def test_expired(self):
        from datetime import date

        self.assertTrue(self_memory._expired({"expires_at": "2026-01-01"}, date(2026, 2, 1)))
        self.assertFalse(self_memory._expired({"expires_at": "2026-03-01"}, date(2026, 2, 1)))
        self.assertFalse(self_memory._expired({}, date(2026, 2, 1)))

    def test_owner_isolation(self):
        self.assertTrue(self_memory._owner_ok({}, "local"))
        self.assertFalse(self_memory._owner_ok({}, "qq_1"))
        self.assertTrue(self_memory._owner_ok({"owner": "qq_1"}, "qq_1"))
        self.assertFalse(self_memory._owner_ok({"owner": "qq_1"}, "local"))


class MemoryAdminTest(unittest.TestCase):
    def test_wipe_backs_up_then_deletes(self):
        d = _tmpdir("memadmin")
        items = [{"id": "m1", "text": "a", "ts": "2026-12-01"}, {"id": "m2", "text": "b"}]
        try:
            with mock.patch.object(memory_admin, "BACKUP_DIR", d), mock.patch(
                "memory_rag.rag.list_owned", side_effect=lambda owner, limit, offset: items if offset == 0 else []
            ), mock.patch("memory_rag.rag.delete_memory", return_value=True), mock.patch(
                "session_store.store.list_facts", return_value=[{"key": "k1"}]
            ), mock.patch("session_store.store.delete_fact", return_value=True), mock.patch(
                "memory_candidates.pending_list", return_value=[]
            ):
                res = memory_admin.wipe("u1")
            self.assertEqual(res["memories"], 2)
            self.assertEqual(res["facts"], 1)
            backup = json.loads(Path(res["backup"]).read_text(encoding="utf-8"))
            self.assertEqual(len(backup["memories"]), 2)
            self.assertEqual(backup["facts"][0]["key"], "k1")
        finally:
            shutil.rmtree(d, ignore_errors=True)


class EmbedGuardTest(unittest.TestCase):
    def test_no_embed_does_not_load_model(self):
        import inject_dedupe

        with mock.patch.dict(os.environ, {"XILIAN_NO_EMBED": "1"}):
            self.assertIsNone(inject_dedupe._embed(["测试"]))

    def test_no_embed_falls_back_to_string_dedupe(self):
        import inject_dedupe

        d = _tmpdir("embed")
        try:
            with mock.patch.object(
                inject_dedupe, "STATE_FILE", d / "inject_state.json"
            ), mock.patch.dict(os.environ, {"XILIAN_NO_EMBED": "1"}), mock.patch.object(
                inject_dedupe,
                "_recent_state",
                return_value={"items": [{"text": "同一句", "ts": time.time()}]},
            ):
                got = inject_dedupe.pick([{"text": "同一句"}, {"text": "另一句"}])
            self.assertEqual(got, ["另一句"])
        finally:
            shutil.rmtree(d, ignore_errors=True)


class RecencyTest(unittest.TestCase):
    def test_older_memory_gets_bigger_penalty(self):
        import memory_rag

        old = (datetime.now() - timedelta(days=180)).strftime("%Y-%m-%d %H:%M:%S")
        new = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.assertGreater(
            memory_rag._recency_penalty({"ts": old}),
            memory_rag._recency_penalty({"ts": new}),
        )
        self.assertEqual(memory_rag._recency_penalty({}), 0.0)


class TurnStateTest(unittest.TestCase):
    def test_record_and_tail(self):
        d = _tmpdir("turnstate")
        try:
            with mock.patch.object(turn_state, "PATH", d / "turn_state.jsonl"):
                self.assertTrue(
                    turn_state.record(
                        owner="u1", session_id="s1", turn_id="t1", status="ok", steps=2, cold=True
                    )
                )
                rows = turn_state.tail(5)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["status"], "ok")
            self.assertTrue(rows[0]["cold"])
            self.assertNotIn("tools", rows[0])
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
