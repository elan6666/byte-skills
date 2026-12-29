"""No real App launches or user data in these tests."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import uuid


script = Path(__file__).resolve().parents[1] / "skills/byte-bridge/scripts/desktop_wake.py"
spec = importlib.util.spec_from_file_location("desktop_wake", script)
wake = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wake)


class DesktopWakeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp" if Path("/tmp").is_dir() else None)
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.file = base / "transcript"
        self.file.touch()
        ctx = patch.multiple(wake, ROOT=base, CONFIG=base / "config", transcript=lambda _: self.file)
        ctx.start()
        self.addCleanup(ctx.stop)
        self.db = wake.database()
        self.addCleanup(self.db.close)
        self.msg = dict(project=str(Path.cwd()), codex=str(uuid.uuid4()), ag=str(uuid.uuid4()),
                        id=str(uuid.uuid4()), to="antigravity", text="你好 $(false)")
        self.args = (self.db, self.msg["project"], self.msg["codex"], self.msg["ag"])
        with patch.dict(os.environ, CODEX_THREAD_ID=self.msg["codex"]), \
                patch.object(wake, "bridge", return_value=[
                    dict(id=self.msg["codex"], cwd=self.msg["project"], harness="codex")]):
            wake.pair(*self.args)

    def test_config_preserves_existing_entries_and_refuses_collisions(self):
        config = wake.CONFIG / "config.json"
        existing = {"other": 12, "sidecars": {"job": {"enabled": True}}}
        wake.write_json(config, existing)
        for enable in (True, True, False):
            wake.configure(enable)
            stored = json.loads(config.read_bytes())
            self.assertEqual(stored["sidecars"].pop(wake.NAME), {"enabled": enable})
            self.assertEqual(stored, existing)
        (wake.CONFIG / "sidecars" / wake.NAME / "sidecar.json").write_text("{}")
        with self.assertRaises(ValueError):
            wake.configure(True)
        with self.assertRaises(ValueError):
            wake.write_json(config, {}, b"outdated")

    def test_operator_selected_pair_exact_project_and_recipient(self):
        for difference in (dict(project="/other"), dict(ag=str(uuid.uuid4())), dict(ag="short"),
                           dict(to="codex"), dict(text="  "), dict(text="x"*8001)):
            with self.assertRaises(ValueError):
                wake.send(self.db, {**self.msg, **difference}, "mock")
        wake.pair(*self.args, remove=True)
        with self.assertRaises(ValueError):
            wake.send(self.db, self.msg, "mock")

    def test_single_delivery_has_no_shell_and_distinct_receipt(self):
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            for _ in range(2):
                self.assertEqual(wake.send(self.db, self.msg, "stub")["state"], "submitted")
            with self.assertRaises(ValueError):
                wake.send(self.db, {**self.msg, "text": "changed"}, "stub")
            run.assert_called_once()
            self.assertFalse(run.call_args.kwargs.get("shell"))
            self.assertEqual(run.call_args.args[0][:3], ["stub", "send-message", self.msg["ag"]])
        self.assertNotIn(self.msg["text"], str(list(self.db.iterdump())))
        row = dict(content="[Byte Wake " + self.msg["id"] + "]", status="DONE", source="SYSTEM")
        for kind, expected in [("PLANNER_RESPONSE", "submitted"), ("SYSTEM_MESSAGE", "received")]:
            self.file.write_text(json.dumps(dict(row, type=kind)))
            self.assertEqual(wake.receipt(self.db, self.msg["id"])["state"], expected)

    def test_return_uses_private_wait_and_records_receipt(self):
        msg = self.msg

        def loopback(body, name="agent.sock"):
            if name != "agent.sock":
                sock = wake.socket.socket(wake.socket.AF_UNIX)
                self.addCleanup(sock.close)
                sock.connect(str(wake.ROOT / name))
                sock.sendall(json.dumps(body).encode()+b"\n")
                return sock
            with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)):
                outcome = wake.send(self.db, body, "stub")
            event = dict(type="SYSTEM_MESSAGE", source="SYSTEM", status="DONE",
                         content="[Byte Wake " + msg["id"] + "]")
            self.file.write_text(json.dumps(event))
            self.peer = wake.answer(self.db, dict(id=msg["id"], text="收到"))
            return outcome
        with patch.object(wake, "connect", side_effect=loopback):
            result = wake.ask(self.db, msg)
        self.assertEqual(result["peer_data"], "收到")
        self.assertEqual(wake.receipt(self.db, msg["id"])["state"], "replied")
        self.assertFalse((wake.ROOT / msg["id"]).exists())
        with self.assertRaises(ValueError):
            wake.ask(self.db, msg)

    def test_uncertain_is_never_replayed(self):
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("mock", 25)) as run:
            for _ in range(2):
                self.assertEqual(wake.send(self.db, self.msg, "stub")["state"], "uncertain")
            run.assert_called_once()

    def test_native_queue_is_not_a_wake_receipt(self):
        body = dict(self.msg, to="codex")
        response = dict(thread=body["codex"], delivery=str(uuid.uuid4()), state="queued")
        with patch.object(wake, "bridge", side_effect=[response, {"received": False}, {"received": True}]):
            self.assertEqual(wake.send(self.db, body)["state"], "queued")
            self.assertEqual(wake.receipt(self.db, body["id"])["state"], "received")


if __name__ == "__main__":
    unittest.main()
