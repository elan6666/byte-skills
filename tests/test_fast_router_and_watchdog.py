"""Tests for zero-token fast_router.py, watchdog.py, and self_evolve pulse integration."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "skills" / "byte-evolve" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import fast_router  # noqa: E402
import self_evolve  # noqa: E402
import watchdog  # noqa: E402


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _iso_offset(hours: float = 0.0, minutes: float = 0.0) -> str:
    dt = datetime.now(timezone.utc) + timedelta(hours=hours, minutes=minutes)
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


class TestFastRouter(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        _write_json(
            self.root / ".byte-os" / "program.json",
            {
                "version": 1,
                "status": "active",
                "lead": "antigravity:app:lead",
                "lanes": [
                    {
                        "id": "lane1",
                        "title": "课题 1",
                        "owner": "antigravity:app:worker1",
                        "dir": "lanes/l1",
                    }
                ],
            },
        )
        (self.root / "lanes" / "l1" / "events").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_three_way_routing_and_room_suggestion(self) -> None:
        # Gate lock setup (expects metric score >= 0.8)
        _write_json(
            self.root / ".byte-os" / "gate-locks" / "m1.lock.json",
            {
                "schema": 1,
                "id": "m1",
                "metrics": [{"id": "acc", "path": "score", "op": "ge", "threshold": 0.8}],
                "parityGroups": [],
                "requiredPaths": [],
                "positiveControls": [],
            },
        )
        _write_json(self.root / "lanes" / "l1" / "bad_receipt.json", {"score": 0.5})

        ev_dir = self.root / "lanes" / "l1" / "events"
        # 1. Clean event -> ready_for_slow_path
        (ev_dir / "ev-01-clean.md").write_text("# 常规进展\n已完成数据准备。\n", encoding="utf-8")
        # 2. Gate lock failure -> return_to_worker
        (ev_dir / "ev-02-bad-gate.md").write_text(
            "gate_lock: m1\nreceipt: lanes/l1/bad_receipt.json\n# 送审\n",
            encoding="utf-8",
        )
        # 3. Second failure in streak (STOP) -> escalate_human + suggestRoom
        (ev_dir / "ev-03-stop.md").write_text("# 裁决\n本轮结果 STOP，请拍板。\n", encoding="utf-8")

        res = fast_router.scan_project(self.root, write_attention=True)
        by_id = {e["eventId"]: e for e in res["events"]}
        self.assertEqual(by_id["ev-01-clean"]["route"], "ready_for_slow_path")
        self.assertEqual(by_id["ev-02-bad-gate"]["route"], "return_to_worker")
        self.assertEqual(by_id["ev-03-stop"]["route"], "escalate_human")
        self.assertIsNotNone(by_id["ev-03-stop"]["suggestRoom"])
        self.assertEqual(res["readyCount"], 1)
        self.assertEqual(res["blockedCount"], 1)
        self.assertEqual(res["escalatedCount"], 1)

        # Ack persists when unchanged, resets when content changes
        att = json.loads((self.root / ".byte-os" / "attention.json").read_text(encoding="utf-8"))
        self.assertEqual(att["pendingCount"], 1)
        iid = att["items"][0]["id"]
        ack_res = fast_router.ack_attention_item(self.root, iid)
        self.assertTrue(ack_res["ok"])
        self.assertEqual(ack_res["pendingCount"], 0)

        # Rescan unchanged -> stays acked
        res2 = fast_router.scan_project(self.root, write_attention=True)
        self.assertEqual(res2["attention"]["pendingCount"], 0)

        # Mutate event to add BUDGET_EXCEEDED -> sha changes -> re-alerts
        (ev_dir / "ev-03-stop.md").write_text("# 裁决\n本轮结果 STOP 且 BUDGET_EXCEEDED。\n", encoding="utf-8")
        res3 = fast_router.scan_project(self.root, write_attention=True)
        self.assertEqual(res3["attention"]["pendingCount"], 1)

    def test_autonomous_mode_demotes_route_events_to_info(self) -> None:
        _write_json(self.root / ".byte-os" / "routes.json", {"schema": 1, "autonomous": True})
        ev_dir = self.root / "lanes" / "l1" / "events"
        (ev_dir / "ev-01-stop.md").write_text("# 止损\nSTOP\n", encoding="utf-8")
        res = fast_router.scan_project(self.root, write_attention=True)
        self.assertEqual(res["events"][0]["route"], "auto_route_editor")
        self.assertEqual(res["attentionItems"][0]["severity"], "info")
        self.assertEqual(res["attentionItems"][0]["kind"], "auto_route_editor")

    def test_receipt_sha_match_skips_handled_event(self) -> None:
        import hashlib
        ev_dir = self.root / "lanes" / "l1" / "events"
        rec_dir = self.root / "lanes" / "l1" / "receipts"
        rec_dir.mkdir(parents=True, exist_ok=True)
        ev_file = ev_dir / "ev-handled.md"
        ev_bytes = "# 历史\nSTOP\n".encode("utf-8")
        ev_file.write_bytes(ev_bytes)
        ev_sha = hashlib.sha256(ev_bytes).hexdigest()

        # Wrong SHA -> still scanned
        (rec_dir / "ev-handled.md").write_text("0" * 64 + "\n已处理\n", encoding="utf-8")
        res_bad = fast_router.scan_project(self.root, write_attention=False)
        self.assertEqual(res_bad["escalatedCount"], 1)

        # Exact SHA + non-empty body -> skipped (matches program.mjs)
        (rec_dir / "ev-handled.md").write_text(f"{ev_sha}\n已执行归档\n", encoding="utf-8")
        res_ok = fast_router.scan_project(self.root, write_attention=False)
        self.assertEqual(res_ok["escalatedCount"], 0)
        self.assertEqual(len(res_ok["events"]), 0)


class TestWatchdogAndPulse(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_watchdog_lease_and_checkpoint_alerts(self) -> None:
        _write_json(
            self.root / ".byte-os" / "compute-lease.json",
            {
                "gpu0": {"status": "leased", "owner": "t3", "startedAt": _iso_offset(hours=-6)},
                "gpu1": {"status": "leased_unauthorized", "owner": "x"},
                "colab": {
                    "balanceCU": 25.0,
                    "leases": [
                        {"id": "c-old", "owner": "ag", "status": "active", "startedAt": _iso_offset(hours=-5)}
                    ],
                },
            },
        )
        # Save a checkpoint and backdate it to trigger stale alert
        cp = watchdog.save_checkpoint(
            self.root,
            task_id="t1-stopgrad",
            owner="ag",
            stage="epoch_2",
            status="running",
            progress=0.5,
            resume_cmd="python3 run.py --resume",
        )
        cp_path = Path(cp["path"])
        data = json.loads(cp_path.read_text(encoding="utf-8"))
        data["updatedAt"] = _iso_offset(minutes=-90)
        cp_path.write_text(json.dumps(data), encoding="utf-8")

        res = watchdog.check_project(self.root, write_attention=True)
        kinds = {a["kind"] for a in res["alerts"]}
        self.assertIn("RESERVED_RESOURCE_VIOLATION", kinds)
        self.assertIn("GPU_LEASE_OVERTIME", kinds)
        self.assertIn("BUDGET_LOW", kinds)
        self.assertIn("LEASE_OVERTIME", kinds)
        self.assertIn("CHECKPOINT_STALE", kinds)

        # Integrated pulse writes attentionCount and watchdogAlertCount to evolve-state.json
        pulse = self_evolve.cmd_pulse(self.root, force=True, verify_controls=False)
        self.assertEqual(pulse["status"], "action_needed")
        self.assertGreaterEqual(pulse["attention"]["pendingCount"], 5)
        evolve_state = json.loads((self.root / ".byte-os" / "evolve-state.json").read_text(encoding="utf-8"))
        self.assertEqual(evolve_state["watchdogAlertCount"], 5)
        self.assertGreaterEqual(evolve_state["attentionCount"], 5)


if __name__ == "__main__":
    unittest.main()
