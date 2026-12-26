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


if __name__ == "__main__":
    unittest.main()
