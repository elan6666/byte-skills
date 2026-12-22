"""Verify skill entry registration and direct zero-token run return."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
WATCH = ROOT / "skills/byte-workflow/scripts/zero_token_loop.py"
ACTIVATE = ROOT / "skills/byte-do/scripts/activate.mjs"


def git(root, *args):
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.email=test@example.invalid", "-c", "user.name=Fixture", *args],
        check=True, capture_output=True,
    )


class ZeroTokenActivationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.state = self.root / ".byte-os"
        self.state.mkdir()
        self.receipt = self.root / "result.json"

    def wait(self, *extra):
        p = subprocess.run(
            [sys.executable, "-B", str(WATCH), "wait-run",
             "--project", str(self.root), "--pid", str(os.getpid()), "--run-id", "run",
             "--owner-session", "codex:main-fixture", "--done-file", str(self.receipt),
             "--expect-json", '{"run_id":"run","status":"evaluated"}', "--timeout", "1", *extra],
            text=True, capture_output=True, timeout=10,
        )
        self.assertEqual(p.stderr, "")
        return p.returncode, json.loads(p.stdout)

    def rows(self):
        return json.loads((self.state / "active-runs.json").read_text())["runs"]

    def watcher(self, action, *args):
        output = subprocess.check_output(
            [sys.executable, "-B", str(WATCH), action, "--project", str(self.root), *args],
            text=True, timeout=10,
        )
        return json.loads(output)

    def test_manifest_review_is_opt_in_and_preserves_positive_intervals(self):
        watch_dir = self.state / "round-04"
        watch_dir.mkdir()
        (watch_dir / "result-steer-input.json").write_text('{"task_id":"fixture"}')
        receipts = self.state / "coordination/receipts"
        receipts.mkdir(parents=True)
        counter = receipts / "zero-token-loop-state.json"
        for flags, prior, expect_note in [
            ([], 2, False), (["--retro-every", "0"], 0, False),
            (["--retro-every", "3"], 1, False), (["--retro-every", "3"], 2, True),
        ]:
            with self.subTest(flags=flags, prior=prior):
                cfg = self.watcher("init", "--lead", "codex:fixture", *flags)["config"]
                counter.write_text(json.dumps({"wake_count": prior}))
                record = self.watcher("tick", "--dry-run")["records"][0]
                self.assertEqual(record["event"], "pending_manifest")
                self.assertEqual(cfg["retrospective_file"] in record["transport"]["message"], expect_note)
                self.assertEqual(json.loads(counter.read_text()), {"wake_count": prior})

    def test_idle_notification_does_not_force_retrospective_or_new_assignment(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from types import SimpleNamespace
        from unittest import mock

        with mock.patch.object(sys, "path", [str(WATCH.parent), *sys.path]):
            import zero_token_loop as watcher
        cfg = self.watcher("init", "--lead", "codex:fixture")["config"]
        idle = {"id": "fixture", "name": "fixture", "updated_at": 1, "idle_minutes": 80}
        output = StringIO()
        with mock.patch.object(watcher, "get_codex_thread_idle", return_value=idle), redirect_stdout(output):
            watcher.cmd_tick(SimpleNamespace(project=self.root, dry_run=True))
        result = json.loads(output.getvalue())
        self.assertEqual(result["action"], "notified_idle_recovery")
        message = result["transport"]["message"]
        self.assertNotIn(cfg["retrospective_file"], message)
        self.assertNotIn("分配下一阶段任务", message)

    def test_registers_live_job_then_accepts_matching_receipt_in_same_row(self):
        code, observation = self.wait()
        self.assertEqual((code, observation["state"]), (2, "timeout"))
        self.assertEqual(self.rows()[0]["status"], "running")
        self.receipt.write_text('{"run_id":"run","status":"evaluated"}')
        code, observation = self.wait()
        self.assertEqual((code, observation["state"]), (0, "done_file"))
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "done")
        self.assertEqual(rows[0]["terminal_event"]["receipt_sha256"], observation["receipt_sha256"])
        verification = json.loads((self.root / rows[0]["terminal_verification"]).read_text())
        self.assertEqual(verification["run_id"], "run")
        self.assertEqual(verification["event"], observation)

    def test_a_wrong_receipt_does_not_complete_run(self):
        self.receipt.write_text('{"run_id":"unrelated","status":"evaluated"}')
        code, observation = self.wait()
        self.assertEqual((code, observation["state"]), (1, "invalid_receipt"))
        self.assertEqual(self.rows()[0]["status"], "failed")

    def test_registered_exit_without_receipt_is_failure(self):
        code, observation = self.wait("--pid", "2147483647")
        self.assertEqual((code, observation["state"]), (1, "missing_receipt"))

    def test_paused_project_skips_observation_and_registration(self):
        (self.state / "coordination").mkdir()
        (self.state / "coordination/paused.flag").touch()
        self.assertEqual(self.wait(), (2, {"state": "paused", "reason": "paused_flag"}))
        self.assertFalse((self.state / "active-runs.json").exists())

    @unittest.skipUnless(shutil.which("node"), "Node is required")
    def test_activation_merges_exact_worktree_owner_and_linked_task_participant(self):
        git(self.root, "init", "-q")
        git(self.root, "commit", "--allow-empty", "-m", "fixture")
        worktree = self.root / "checkout"
        git(self.root, "worktree", "add", "--detach", str(worktree), "HEAD")
        board_path = self.state / "workboard.json"
        owner = {"harness": "codex", "nativeId": "main-fixture"}
        worker = {"harness": "claude", "nativeId": "worker-fixture"}
        old = {"harness": "codex", "nativeId": "prior-member"}
        board = {"schema": 1, "revision": 7, "displaySessions": [old], "collaborations": [],
                 "items": [{"id": "task", "title": "Active handoff", "objective": "Run a fixture",
                            "status": "in_progress", "acceptance": ["Exists"],
                            "participants": [owner, worker],
                            "steps": [{"id": "execute", "title": "Execute", "status": "todo",
                                       "evidence": []}]}]}
        board_path.write_text(json.dumps(board))
        env = {**os.environ, "CODEX_THREAD_ID": "main-fixture"}
        command = ["node", str(ACTIVATE), "--task-id", "task"]
        first = json.loads(subprocess.check_output(command, cwd=worktree, env=env))
        self.assertEqual(first["registered"], [owner, worker])
        self.assertEqual(first["project"], str(self.root.resolve()))
        self.assertEqual(json.loads(board_path.read_text())["displaySessions"], [old, owner, worker])
        second = json.loads(subprocess.check_output(command, cwd=worktree, env=env))
        self.assertEqual(second["status"], "already_registered")
        self.assertEqual(second["revision"], 8)
        self.assertFalse((worktree / ".byte-os/workboard.json").exists())
        other = self.root / "unrelated"
        other.mkdir()
        git(other, "init", "-q")
        p = subprocess.run([*command, "--project", str(other)], cwd=worktree, env=env,
                           capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("different repository identities", p.stderr)

    def test_workflow_accepts_antigravity_session(self):
        import importlib.util
        wf_path = ROOT / "skills/byte-workflow/scripts/workflow.py"
        spec = importlib.util.spec_from_file_location("byte_wf_mod", wf_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sid = "antigravity:00000000-0000-4000-8000-000000000001"
        self.assertEqual(mod.session(sid), sid)

    def test_remote_ssh_keepalive_and_timeout_resilience(self):
        import sys
        from types import SimpleNamespace
        from unittest import mock

        scripts_dir = str(ROOT / "skills/byte-workflow/scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import zero_token_loop as ztl
        import zero_token_runs as ztr

        captured = []

        def fake_run(cmd, **kwargs):
            captured.append(cmd)
            return SimpleNamespace(returncode=0, stdout='{"state":"running","progress":null}', stderr="")

        args = SimpleNamespace(
            pid=12345, start_ticks=None, command_sha256=None,
            done_file=None, log_file=None, error_regex="ERROR",
            progress_file=None, host="user@host", ssh_key=None,
        )
        with mock.patch.object(ztr.subprocess, "run", side_effect=fake_run):
            ev = ztr.observe(args, {})
        self.assertEqual(ev["state"], "running")
        cmd = captured[0]
        self.assertIn("ServerAliveInterval=15", cmd)
        self.assertIn("ServerAliveCountMax=3", cmd)
        self.assertIn("BatchMode=yes", cmd)

        # Verify check_active_runs gracefully survives SSH TimeoutExpired without crashing daemon tick
        (self.state / "active-runs.json").write_text(json.dumps({
            "runs": [{"id": "r1", "status": "running", "host": "user@host", "pid": 9999}]
        }))
        with mock.patch.object(ztl.subprocess, "run", side_effect=subprocess.TimeoutExpired(cmd="ssh", timeout=20)):
            active_count, alerts = ztl.check_registered_runs(self.root)
        self.assertEqual(active_count, 1)
        self.assertEqual(alerts, [])


if __name__ == "__main__":
    unittest.main()
