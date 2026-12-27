"""Tests for preregistered gate locks (anti-drift/anti-vacuous) and self-evolution pulse."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPT_DIR = Path(__file__).resolve().parents[1] / "skills" / "byte-evolve" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

import gate_lock  # noqa: E402
import self_evolve  # noqa: E402


class TestGateLock(unittest.TestCase):
    def _sample_lock(self) -> dict:
        return {
            "schema": 1,
            "id": "stage0-test",
            "claimedPassPath": "all_passed",
            "metrics": [
                {
                    "id": "offdiag_ratio",
                    "path": "zero.offdiag_to_diag_rms_ratio",
                    "op": "lt",
                    "threshold": 0.05,
                }
            ],
            "parityGroups": [
                {
                    "id": "train_size",
                    "paths": ["model.n_train", "baseline.n_train"],
                }
            ],
            "requiredPaths": ["splits.whole_module", "splits.within_module"],
            "positiveControls": [
                {
                    "id": "poison_leak",
                    "path": "controls.wrong_order_leak",
                    "op": "gt",
                    "threshold": 0.5,
                }
            ],
        }

    def test_catches_metric_drift_parity_omission_and_vacuous_control(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lp = root / "lock.json"
            rp = root / "receipt.json"
            lp.write_text(json.dumps(self._sample_lock()), encoding="utf-8")
            # Mirrors the exact Stage 0 failure mode: claimed pass=true, metric fails,
            # unequal train sizes, missing hard split, zero positive control.
            rp.write_text(
                json.dumps(
                    {
                        "all_passed": True,
                        "zero": {"offdiag_to_diag_rms_ratio": 0.2658},
                        "model": {"n_train": 1024},
                        "baseline": {"n_train": 512},
                        "splits": {"within_module": 0.9959},
                        "controls": {"wrong_order_leak": 0.0},
                    }
                ),
                encoding="utf-8",
            )
            res = gate_lock.verify_receipt(lp, rp)
            self.assertFalse(res["ok"])
            codes = {f["code"] for f in res["findings"]}
            self.assertIn("METRIC_GATE_FAILED", codes)
            self.assertIn("CLAIMED_PASS_CONFLICT", codes)
            self.assertIn("PARITY_MISMATCH", codes)
            self.assertIn("MISSING_REQUIRED_DISCLOSURE", codes)
            self.assertIn("VACUOUS_CONTROL_FAILED", codes)

    def test_missing_parity_field_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lp = root / "lock.json"
            rp = root / "receipt.json"
            lp.write_text(json.dumps(self._sample_lock()), encoding="utf-8")
            rp.write_text(
                json.dumps(
                    {
                        "all_passed": True,
                        "zero": {"offdiag_to_diag_rms_ratio": 0.02},
                        "model": {"n_train": 512},
                        "splits": {"whole_module": -0.1, "within_module": 0.9},
                        "controls": {"wrong_order_leak": 3.5},
                    }
                ),
                encoding="utf-8",
            )
            res = gate_lock.verify_receipt(lp, rp)
            self.assertFalse(res["ok"])
            self.assertEqual([f["code"] for f in res["findings"]], ["MISSING_PARITY_FIELD"])

    def test_valid_receipt_passes_and_empty_lock_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lp = root / "lock.json"
            rp = root / "receipt.json"
            lp.write_text(json.dumps(self._sample_lock()), encoding="utf-8")
            rp.write_text(
                json.dumps(
                    {
                        "all_passed": True,
                        "zero": {"offdiag_to_diag_rms_ratio": 0.03},
                        "model": {"n_train": 512},
                        "baseline": {"n_train": 512},
                        "splits": {"whole_module": -0.1, "within_module": 0.95},
                        "controls": {"wrong_order_leak": 3.5},
                    }
                ),
                encoding="utf-8",
            )
            ok_res = gate_lock.verify_receipt(lp, rp)
            self.assertTrue(ok_res["ok"], ok_res)

            empty_lp = root / "empty.lock.json"
            empty_lp.write_text(json.dumps({"schema": 1, "id": "empty"}), encoding="utf-8")
            ev = gate_lock.validate_lock_file(empty_lp)
            self.assertFalse(ev["ok"])
            self.assertEqual(ev["findings"][0]["code"], "VACUOUS_LOCK")


class TestSelfEvolve(unittest.TestCase):
    def test_pulse_cadence_and_bad_lock_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            (proj / ".byte-os" / "gate-locks").mkdir(parents=True)
            (proj / "AGENTS.md").write_text("# Small\n", encoding="utf-8")
            (proj / ".byte-os" / "LESSONS.md").write_text(
                "- P0 bug: metric denominator swapped\n", encoding="utf-8"
            )
            (proj / ".byte-os" / "gate-locks" / "good.lock.json").write_text(
                json.dumps(
                    {
                        "schema": 1,
                        "id": "good",
                        "requiredPaths": ["a.b"],
                    }
                ),
                encoding="utf-8",
            )

            p1 = self_evolve.cmd_pulse(proj, cadence_days=7, force=False, check_update=False)
            self.assertTrue(p1["due"])
            self.assertNotIn("subagentAudit", p1)
            state = json.loads((proj / ".byte-os" / "evolve-state.json").read_text())
            self.assertNotIn("subagentAudit", state)
            proposals = json.loads((proj / ".byte-os" / "evolve-proposals.json").read_text())
            self.assertNotIn("subagent-low-fanout", [p["id"] for p in proposals["proposals"]])
            self.assertTrue(p1["ok"])
            self.assertEqual(p1["status"], "healthy")
            self.assertEqual(p1["gateLocks"]["count"], 1)
            self.assertEqual(p1["encodingHealth"]["lessonSignalsInProse"], 1)

            # Second call within cadence returns not_due without re-running.
            p2 = self_evolve.cmd_pulse(proj, cadence_days=7, force=False, check_update=False)
            self.assertFalse(p2["due"])
            self.assertEqual(p2["status"], "not_due")

            # Adding an empty/vacuous lock causes action_needed on --force.
            (proj / ".byte-os" / "gate-locks" / "bad.lock.json").write_text(
                json.dumps({"schema": 1, "id": "bad"}), encoding="utf-8"
            )
            p3 = self_evolve.cmd_pulse(proj, cadence_days=7, force=True, check_update=False)
            self.assertTrue(p3["due"])
            self.assertFalse(p3["ok"])
            self.assertEqual(p3["status"], "action_needed")
            self.assertEqual(p3["gateLocks"]["invalidCount"], 1)


if __name__ == "__main__":
    unittest.main()
