"""Tests for per-harness quota_guard.py and watchdog integration."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "skills" / "byte-evolve" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import quota_guard  # noqa: E402
import watchdog  # noqa: E402


class TestQuotaGuard(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".byte-os").mkdir(parents=True, exist_ok=True)
        (self.root / ".byte-os" / "program.json").write_text(
            json.dumps({"version": 1, "status": "active"}), encoding="utf-8"
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _program_status(self) -> str:
        return json.loads((self.root / ".byte-os" / "program.json").read_text(encoding="utf-8"))["status"]

    def test_custom_thresholds_pause_and_auto_resume(self) -> None:
        cfg = quota_guard.configure_project(
            self.root, enabled=True, sets=["codex=20", "antigravity=50"]
        )
        self.assertTrue(cfg["enabled"])
        self.assertFalse(cfg["paused"])
        self.assertEqual(self._program_status(), "active")

        # Above floor -> stays active
        r1 = quota_guard.report_quota(self.root, harness="codex", remaining_pct=35)
        self.assertFalse(r1["paused"])
        self.assertEqual(self._program_status(), "active")

        # antigravity drops below 50% -> pauses entire program
        r2 = quota_guard.report_quota(self.root, harness="antigravity", remaining_pct=48)
        self.assertTrue(r2["paused"])
        self.assertEqual(r2["breachedHarnesses"], ["antigravity"])
        self.assertEqual(self._program_status(), "paused")

        # watchdog surfaces QUOTA_BREACH_PAUSED
        wd = watchdog.check_project(self.root, write_attention=False)
        self.assertEqual(wd["quotaStatus"], "checked")
        self.assertIn("QUOTA_BREACH_PAUSED", {a["kind"] for a in wd["alerts"]})

        # antigravity recovers above 50% -> auto resumes
        r3 = quota_guard.report_quota(self.root, harness="antigravity", remaining_pct=65)
        self.assertFalse(r3["paused"])
        self.assertEqual(self._program_status(), "active")

    def test_manual_pause_not_overridden(self) -> None:
        (self.root / ".byte-os" / "program.json").write_text(
            json.dumps({"version": 1, "status": "paused"}), encoding="utf-8"
        )
        quota_guard.configure_project(self.root, enabled=True, sets=["codex=20"])
        res = quota_guard.report_quota(self.root, harness="codex", remaining_pct=80)
        self.assertFalse(res["paused"])
        # Because guard did not pause it, it must remain paused
        self.assertEqual(self._program_status(), "paused")

    def test_invalid_inputs_rejected(self) -> None:
        with self.assertRaises(ValueError):
            quota_guard.configure_project(self.root, enabled=True, sets=["codex=150"])
        with self.assertRaises(ValueError):
            quota_guard.report_quota(self.root, harness="BAD NAME!", remaining_pct=10)
        with self.assertRaises(ValueError):
            quota_guard.set_fallback(
                self.root,
                harness="codex",
                target_session="antigravity:app:editor2",
                handoff_doc="../outside.md",
                trigger_pct=5,
            )

    def test_zero_floor_is_unlimited_and_does_not_pause(self) -> None:
        quota_guard.configure_project(
            self.root, enabled=True, sets=["codex=0", "antigravity=10"]
        )
        # codex=0 (unlimited) stays active even when remaining drops to 0%
        r1 = quota_guard.report_quota(self.root, harness="codex", remaining_pct=0)
        self.assertFalse(r1["paused"])
        self.assertEqual(r1["breachedHarnesses"], [])
        self.assertEqual(self._program_status(), "active")

        # antigravity drops to 10% -> pauses entire program
        r2 = quota_guard.report_quota(self.root, harness="antigravity", remaining_pct=10)
        self.assertTrue(r2["paused"])
        self.assertEqual(r2["breachedHarnesses"], ["antigravity"])
        self.assertEqual(self._program_status(), "paused")

        # antigravity recovers to 25% -> auto resumes
        r3 = quota_guard.report_quota(self.root, harness="antigravity", remaining_pct=25)
        self.assertFalse(r3["paused"])
        self.assertEqual(self._program_status(), "active")

    def test_fallback_role_auto_and_manual_toggle(self) -> None:
        quota_guard.configure_project(
            self.root, enabled=True, sets=["codex=0", "antigravity=10"]
        )
        fb_cfg = quota_guard.set_fallback(
            self.root,
            harness="codex",
            target_session="antigravity:app:editor2",
            target_label="反重力编辑 2",
            handoff_doc=".byte-os/handoffs/editor2-v63-rubric-handoff.md",
            trigger_pct=5,
        )
        self.assertEqual(fb_cfg["activeFallbacks"], [])
        self.assertEqual(self._program_status(), "active")

        # codex drops to 3% -> fallback activates, program stays active
        r1 = quota_guard.report_quota(self.root, harness="codex", remaining_pct=3)
        self.assertFalse(r1["paused"])
        self.assertEqual(self._program_status(), "active")
        self.assertEqual(len(r1["activeFallbacks"]), 1)
        fb = r1["activeFallbacks"][0]
        self.assertEqual(fb["targetSession"], "antigravity:app:editor2")
        self.assertEqual(fb["handoffDoc"], ".byte-os/handoffs/editor2-v63-rubric-handoff.md")

        # watchdog surfaces info alert QUOTA_FALLBACK_ACTIVE
        wd = watchdog.check_project(self.root, write_attention=False)
        self.assertIn("QUOTA_FALLBACK_ACTIVE", {a["kind"] for a in wd["alerts"]})

        # codex recovers to 40% -> auto resets fallback
        r2 = quota_guard.report_quota(self.root, harness="codex", remaining_pct=40)
        self.assertEqual(r2["activeFallbacks"], [])

        # manual toggle on/off overrides automatic state until cleared
        r3 = quota_guard.trigger_fallback(self.root, harness="codex", activate=True, reason="manual test")
        self.assertEqual(len(r3["activeFallbacks"]), 1)
        r4 = quota_guard.report_quota(self.root, harness="codex", remaining_pct=80)
        self.assertEqual(len(r4["activeFallbacks"]), 1)
        r5 = quota_guard.trigger_fallback(self.root, harness="codex", activate=False)
        self.assertEqual(r5["activeFallbacks"], [])

    def test_probe_codex_rollout_reads_remaining_and_triggers_failover(self) -> None:
        sess_dir = self.root / "codex_sessions" / "2026" / "12" / "27"
        sess_dir.mkdir(parents=True, exist_ok=True)
        rollout = sess_dir / "rollout-a.jsonl"
        rollout.write_text(
            json.dumps({"payload": {"rate_limits": {"primary": {"used_percent": 94.0, "resets_at": 1798868388}, "plan_type": "prolite"}}}) + "\n",
            encoding="utf-8",
        )
        p1 = quota_guard.probe_harness_quota("codex", codex_sessions_dir=self.root / "codex_sessions")
        self.assertTrue(p1["ok"])
        self.assertEqual(p1["remainingPct"], 6.0)
        self.assertFalse(p1["rateLimitReached"])

        # Explicit rate_limit_reached signal forces 0.0%
        rollout.write_text(
            json.dumps({"payload": {"rate_limits": {"primary": {"used_percent": 80.0}, "rate_limit_reached_type": "usage_limit_reached"}}}) + "\n",
            encoding="utf-8",
        )
        p2 = quota_guard.probe_harness_quota("codex", codex_sessions_dir=self.root / "codex_sessions")
        self.assertTrue(p2["ok"])
        self.assertEqual(p2["remainingPct"], 0.0)
        self.assertTrue(p2["rateLimitReached"])

    def test_pause_harness_and_failover_rewrites_program_lanes_and_recovers(self) -> None:
        prog = {
            "version": 1,
            "status": "active",
            "lead": "antigravity:app:lead",
            "objective": "test",
            "policy": "policy.md",
            "lanes": [
                {"id": "ag", "owner": "antigravity:app:ag1", "title": "AG1", "dir": "ag", "handoff": "h-ag", "requestSha256": "a" * 64},
                {"id": "t3", "owner": "antigravity:app:t3", "title": "T3", "dir": "t3", "handoff": "h-t3", "requestSha256": "b" * 64},
                {"id": "t7", "owner": "codex:app:t7", "title": "T7", "dir": "t1c", "handoff": "h-t7", "requestSha256": "c" * 64},
                {"id": "t8", "owner": "codex:app:t8", "title": "T8", "dir": "t8", "handoff": "h-t8", "requestSha256": "d" * 64},
                {"id": "editor", "owner": "codex:app:ed", "title": "ED", "dir": "editor", "handoff": "h-ed", "requestSha256": "e" * 64},
            ],
            "pausedLanes": [
                {
                    "id": "editor2",
                    "owner": "antigravity:app:ed2",
                    "mode": "paused",
                    "title": "ED2",
                    "history": {"handoff": "h-ed2", "dir": "editor2", "requestSha256": "f" * 64},
                }
            ],
        }
        (self.root / ".byte-os" / "program.json").write_text(json.dumps(prog), encoding="utf-8")

        quota_guard.configure_project(self.root, enabled=True, sets=["codex=0"], action="pause_harness_and_failover")
        quota_guard.set_failover_route(
            self.root,
            harness="codex",
            from_lane="editor",
            from_session="codex:app:ed",
            to_lane="editor2",
            to_session="antigravity:app:ed2",
            to_label="反重力编辑 2",
            action="activate_and_handover",
            handoff_doc=".byte-os/handoffs/editor2-v63-rubric-handoff.md",
            trigger_pct=8.0,
            inherit_dir=True,
            preserve_rules=True,
        )
        quota_guard.set_failover_route(
            self.root,
            harness="codex",
            from_lane="t7",
            from_session="codex:app:t7",
            to_lane="ag",
            to_session="antigravity:app:ag1",
            action="absorb_into_active",
            trigger_pct=8.0,
            note="take over t7",
        )
        quota_guard.set_failover_route(
            self.root,
            harness="codex",
            from_lane="t8",
            from_session="codex:app:t8",
            to_lane="t3",
            to_session="antigravity:app:t3",
            action="absorb_into_active",
            trigger_pct=8.0,
        )

        sess_dir = self.root / "codex_sessions" / "2026" / "12" / "27"
        sess_dir.mkdir(parents=True, exist_ok=True)
        (sess_dir / "rollout-a.jsonl").write_text(
            json.dumps({"payload": {"rate_limits": {"primary": {"used_percent": 94.0}}}}) + "\n",
            encoding="utf-8",
        )
        res = quota_guard.probe_project(self.root, harnesses=["codex"], apply=True, codex_sessions_dir=self.root / "codex_sessions")
        self.assertEqual(self._program_status(), "active")
        self.assertFalse(res["paused"])
        self.assertEqual(len(res["activeFailovers"]), 1)

        after = json.loads((self.root / ".byte-os" / "program.json").read_text(encoding="utf-8"))
        lane_ids = [l["id"] for l in after["lanes"]]
        paused_ids = [p["id"] for p in after["pausedLanes"]]
        self.assertEqual(sorted(lane_ids), ["ag", "editor2", "t3"])
        self.assertEqual(sorted(paused_ids), ["editor", "t7", "t8"])
        ed2 = next(l for l in after["lanes"] if l["id"] == "editor2")
        self.assertEqual(ed2["dir"], "editor")
        self.assertEqual(ed2["preservedRulesDoc"], ".byte-os/handoffs/editor2-v63-rubric-handoff.md")
        self.assertTrue(ed2["activatedByQuotaGuard"])
        ag = next(l for l in after["lanes"] if l["id"] == "ag")
        self.assertEqual(ag["absorbedLanes"][0]["fromLane"], "t7")

        # Watchdog surfaces QUOTA_FAILOVER_ACTIVE
        wd = watchdog.check_project(self.root, write_attention=False)
        self.assertIn("QUOTA_FAILOVER_ACTIVE", {a["kind"] for a in wd["alerts"]})

        # Recover when quota resets above threshold
        (sess_dir / "rollout-a.jsonl").write_text(
            json.dumps({"payload": {"rate_limits": {"primary": {"used_percent": 15.0}}}}) + "\n",
            encoding="utf-8",
        )
        rec = quota_guard.probe_project(self.root, harnesses=["codex"], apply=True, codex_sessions_dir=self.root / "codex_sessions")
        self.assertEqual(rec["activeFailovers"], [])
        restored = json.loads((self.root / ".byte-os" / "program.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(l["id"] for l in restored["lanes"]), ["ag", "editor", "t3", "t7", "t8"])
        self.assertEqual([p["id"] for p in restored["pausedLanes"]], ["editor2"])
        self.assertNotIn("absorbedLanes", next(l for l in restored["lanes"] if l["id"] == "ag"))


if __name__ == "__main__":
    unittest.main()
