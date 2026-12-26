"""Tests for background Codex queue guard, event-driven seminars, and event-driven self-evolution."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "skills/byte-bridge/scripts"))
sys.path.insert(0, str(REPO / "skills/byte-discuss/scripts"))
sys.path.insert(0, str(REPO / "skills/byte-evolve/scripts"))

import codex_queue_guard  # noqa: E402
import seminar_ctl  # noqa: E402
import self_evolve  # noqa: E402


def _init_rooms_sqlite(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE rooms(id TEXT PRIMARY KEY, title TEXT NOT NULL, created INTEGER NOT NULL, creator TEXT NOT NULL, closed INTEGER, summary TEXT);
        CREATE TABLE members(room TEXT REFERENCES rooms(id), actor TEXT NOT NULL, label TEXT NOT NULL, fetched INTEGER DEFAULT 0, PRIMARY KEY(room, actor));
        CREATE TABLE posts(room TEXT REFERENCES rooms(id), seq INTEGER, actor TEXT NOT NULL, text TEXT NOT NULL, mention TEXT, replyTo INTEGER, at INTEGER NOT NULL, PRIMARY KEY(room, seq));
        """
    )
    conn.commit()
    conn.close()


def _make_sample_project(root: Path) -> None:
    (root / ".byte-os").mkdir(parents=True, exist_ok=True)
    for d in ("lanes/ag/events", "lanes/t3/events", "lanes/editor/events"):
        (root / d).mkdir(parents=True, exist_ok=True)
    prog = {
        "version": 1,
        "status": "active",
        "objective": "Test project",
        "lead": "antigravity:app:lead-1111",
        "leadTitle": "项目总控",
        "policy": "README.md",
        "lanes": [
            {
                "id": "ag",
                "owner": "antigravity:app:ag-2222",
                "title": "课题 1 主力（反重力）",
                "handoff": "h-ag",
                "dir": "lanes/ag",
                "requestSha256": "a" * 64,
            },
            {
                "id": "t3",
                "owner": "antigravity:app:t3-3333",
                "title": "课题 3 主力（反重力）",
                "handoff": "h-t3",
                "dir": "lanes/t3",
                "requestSha256": "b" * 64,
            },
            {
                "id": "editor",
                "owner": "codex:app:ed-4444",
                "title": "ICML 独立编辑",
                "handoff": "h-ed",
                "dir": "lanes/editor",
                "requestSha256": "c" * 64,
            },
        ],
    }
    (root / "README.md").write_text("# Test\n", encoding="utf-8")
    (root / ".byte-os/program.json").write_text(json.dumps(prog), encoding="utf-8")
    (root / ".byte-os/rules.json").write_text(json.dumps({"schema": 1, "rules": []}), encoding="utf-8")


class TestBackgroundQueueGuard(unittest.TestCase):
    def test_distinguishes_busy_vs_stalled_without_foreground(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            codex_home = Path(td)
            now_ms = int(time.time() * 1000)

            # Create queue_1.sqlite with 3 queued items: busy thread, fresh idle, stalled idle
            qdb = codex_home / "queue_1.sqlite"
            qconn = sqlite3.connect(str(qdb))
            qconn.execute(
                "CREATE TABLE queued_items(id TEXT, thread_id TEXT, payload_json TEXT, queue_order INT, created_at_ms INT, updated_at_ms INT)"
            )
            qconn.execute("INSERT INTO queued_items VALUES('q1', 't-busy', '{}', 1, ?, ?)", (now_ms - 300_000, now_ms))
            qconn.execute("INSERT INTO queued_items VALUES('q2', 't-fresh', '{}', 1, ?, ?)", (now_ms - 15_000, now_ms))
            qconn.execute("INSERT INTO queued_items VALUES('q3', 't-stalled', '{}', 1, ?, ?)", (now_ms - 200_000, now_ms))
            qconn.commit()
            qconn.close()

            # Create rollout files
            r_busy = codex_home / "r_busy.jsonl"
            r_busy.write_text(json.dumps({"type": "response_item", "payload": {"type": "function_call"}}) + "\n")
            r_idle = codex_home / "r_idle.jsonl"
            r_idle.write_text(json.dumps({"type": "event_msg", "payload": {"type": "task_complete"}}) + "\n")
            old_ts = time.time() - 500
            os.utime(r_idle, (old_ts, old_ts))

            sdb = codex_home / "state_5.sqlite"
            sconn = sqlite3.connect(str(sdb))
            sconn.execute("CREATE TABLE threads(id TEXT, title TEXT, updated_at INT, rollout_path TEXT)")
            sconn.execute("INSERT INTO threads VALUES('t-busy', 'Busy', ?, ?)", (int(time.time()), str(r_busy)))
            sconn.execute("INSERT INTO threads VALUES('t-fresh', 'Fresh', ?, ?)", (int(old_ts), str(r_idle)))
            sconn.execute("INSERT INTO threads VALUES('t-stalled', 'Stalled', ?, ?)", (int(old_ts), str(r_idle)))
            sconn.execute("INSERT INTO threads VALUES('t-clean', 'Clean', ?, ?)", (int(old_ts), str(r_idle)))
            sconn.commit()
            sconn.close()

            report = codex_queue_guard.inspect_threads(
                {
                    "busy": ("t-busy", "Busy"),
                    "fresh": ("t-fresh", "Fresh"),
                    "stalled": ("t-stalled", "Stalled"),
                    "clean": ("t-clean", "Clean"),
                },
                codex_home=codex_home,
                stall_seconds=90.0,
                use_ax_probe=False,
            )
            self.assertFalse(report["foreground_touched"])
            self.assertEqual(report["threads"]["busy"]["status"], "queued_waiting_turn_end")
            self.assertEqual(report["threads"]["fresh"]["status"], "idle_fresh_queue")
            self.assertEqual(report["threads"]["stalled"]["status"], "stalled_idle_queue")
            self.assertEqual(report["threads"]["clean"]["status"], "clean")
            self.assertEqual(report["stalled_aliases"], ["stalled"])


class TestAutonomousSeminarAndSelfEvolve(unittest.TestCase):
    def test_event_driven_seminar_lifecycle_and_sqlite_mirror(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_sample_project(root)
            db = root / "rooms.sqlite"
            _init_rooms_sqlite(db)

            # Write two editor events triggering repeated_hold + decision_pivot, plus an explicit request
            (root / "lanes/editor/events/ed-10-t3-review.md").write_text(
                "# ED-10 课题 3 复签\n仍 HOLD。统计裁决二选一：撤回 2.5% 家族误报保证或收窄为开发描述。\n",
                encoding="utf-8",
            )
            (root / "lanes/editor/events/ed-11-t3-review.md").write_text(
                "# ED-11 课题 3 复签\n仍 HOLD。切前先验身份与伴随残差未闭合。\n",
                encoding="utf-8",
            )
            (root / "lanes/ag/events/ag-09-milestone.md").write_text(
                "# AG-09 首折全绿完训封存\nSEALED_FIRST_FOLD\nSEMINAR_REQUEST: 跨轨底座与算力排期对齐\n",
                encoding="utf-8",
            )

            ev = seminar_ctl.evaluate_triggers(root)
            kinds = {t["kind"] for t in ev["triggers"]}
            self.assertIn("decision_pivot", kinds)
            self.assertIn("repeated_hold", kinds)
            self.assertIn("explicit_request", kinds)
            self.assertIn("milestone_handoff", kinds)

            opened = seminar_ctl.open_seminar(
                root,
                actor="lead",
                title="ED-10 统计二选一研讨",
                members=["t3", "editor"],
                trigger="decision_pivot",
                opening="请各方确认单折 Stage-0 收窄口径。",
                dedupe_key="pivot:ed-10-t3-review",
                extra_dbs=[db],
            )
            self.assertTrue(opened["ok"])
            self.assertFalse(opened["reused"])
            rid = opened["roomId"]

            # Dedupe prevents duplicate room opening
            dup = seminar_ctl.open_seminar(
                root,
                actor="lead",
                title="ED-10 统计二选一研讨",
                members=["t3", "editor"],
                trigger="decision_pivot",
                opening="重复",
                dedupe_key="pivot:ed-10-t3-review",
                extra_dbs=[db],
            )
            self.assertTrue(dup["reused"])
            self.assertEqual(dup["roomId"], rid)

            # Authentic peer reply mirrors to sqlite
            rep = seminar_ctl.reply_seminar(
                root,
                room_id=rid,
                actor="t3",
                text="同意先走开发描述与止损口径，尽快开启 GPU 0 窗口。",
                reply_to=1,
                extra_dbs=[db],
            )
            self.assertEqual(rep["seq"], 2)
            self.assertEqual(rep["actor"], "antigravity:app:t3-3333")

            conn = sqlite3.connect(str(db))
            posts = conn.execute("SELECT seq, actor, text FROM posts WHERE room=? ORDER BY seq", (rid,)).fetchall()
            conn.close()
            self.assertEqual(len(posts), 2)
            self.assertEqual(posts[0][1], "antigravity:app:lead-1111")
            self.assertEqual(posts[1][1], "antigravity:app:t3-3333")

            closed = seminar_ctl.close_seminar(root, room_id=rid, summary="已达成共识。", extra_dbs=[db])
            self.assertTrue(closed["closed"])

    def test_self_evolve_event_driven_and_proposals(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _make_sample_project(root)
            # Stale current.md vs fresh subdir
            cur = root / "lanes/ag/current.md"
            cur.write_text("# old\n", encoding="utf-8")
            old_ts = time.time() - 36 * 3600
            os.utime(cur, (old_ts, old_ts))
            (root / "lanes/ag/fresh-work").mkdir()

            # Write 3 recurring events mentioning numeric instability & binding drift
            for i in range(3):
                (root / f"lanes/editor/events/ed-{i}.md").write_text(
                    f"# ED-{i}\nHOLD：发现切前先验身份缺口与伴随残差溢出反例。\n",
                    encoding="utf-8",
                )

            # Seed recent lastPulseAt 1 hour ago so time is NOT due, but event_driven triggers!
            one_hour_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
            (root / ".byte-os/evolve-state.json").write_text(
                json.dumps({"schema": 1, "lastPulseAt": one_hour_ago, "pulseCount": 1}),
                encoding="utf-8",
            )

            # Without event_driven -> not_due
            r_skip = self_evolve.cmd_pulse(root, cadence_days=1.0, event_driven=False)
            self.assertFalse(r_skip["due"])
            self.assertEqual(r_skip["status"], "not_due")

            # With event_driven -> triggers automatically!
            r_go = self_evolve.cmd_pulse(root, cadence_days=1.0, event_driven=True, event_threshold=3)
            self.assertTrue(r_go["due"])
            self.assertEqual(r_go["triggerReason"], "event_driven")
            prop_ids = {p["id"] for p in r_go["proposals"]}
            self.assertIn("encode-binding_or_order_drift", prop_ids)
            self.assertIn("encode-numeric_or_scale_instability", prop_ids)
            self.assertIn("sync-current-ag", prop_ids)
            self.assertTrue((root / ".byte-os/evolve-proposals.json").is_file())


if __name__ == "__main__":
    unittest.main()
