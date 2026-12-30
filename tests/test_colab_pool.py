from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/byte-workflow/scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import colab_pool  # noqa: E402


class TestColabPool(unittest.TestCase):
    def test_parse_usage_and_sessions_sanitizes_urls(self) -> None:
        usage = colab_pool.parse_usage_text(
            "Current balance: 699.04 compute units\nUsage rate: 5.40/hr\nActive assignments: 2\n"
        )
        self.assertEqual(usage, {"balanceCU": 699.04, "usageRatePerHr": 5.4, "activeAssignments": 2})

        sessions = colab_pool.parse_sessions_text(
            "[colab] A new version is available\n"
            "[?] gpu-t4-s-usc1f1-3i2n8pcqq1igj | Hardware: T4 | Shape: Standard | Variant: GPU\n"
            "sess-1  NVIDIA A100  https://secret-token.example/abc\n"
        )
        self.assertEqual(len(sessions), 2)
        self.assertEqual(sessions[0]["id"], "gpu-t4-s-usc1f1-3i2n8pcqq1igj")
        self.assertEqual(sessions[0]["gpuType"], "T4")
        self.assertEqual(sessions[1]["id"], "sess-1")
        self.assertEqual(sessions[1]["gpuType"], "A100")
        self.assertNotIn("https://", sessions[1]["label"])

    def test_forbidden_paths_rejected_before_relay(self) -> None:
        for bad in ("data/raw_h5ad_train.npz", "heldout_labels.json", "blind_panel_k562.npy", "api_key.txt"):
            with self.assertRaises(ValueError):
                colab_pool.validate_sanitized_paths([bad])
        ok = colab_pool.validate_sanitized_paths(["sanitized_f_only.npz", "thin_plugin.py"])
        self.assertEqual(len(ok), 2)

    def test_warm_pool_relay_reuses_k_runtimes_zero_browser(self) -> None:
        shards = [f"fold_{i}" for i in range(14)]
        out = colab_pool.run_queue(
            project_root=None,
            shards=shards,
            minutes_per_shard=40.0,
            command_template="python3 train.py --shard {shard}",
            upload_paths=["sanitized_inputs.tar.gz"],
            local_gpus=1,
            cloud_workers=3,
            gpu_type="A100",
            cu_rate_per_hr=5.4,
            cu_budget=60.0,
            execute=False,
        )
        self.assertTrue(out["ok"])
        self.assertEqual(out["mode"], "dry_run")
        self.assertEqual(out["browserTabsOpened"], 0)
        self.assertEqual(out["reusedRuntimes"], 3)
        self.assertEqual(out["cuSpent"], 0.0)
        self.assertEqual(out["totalCloudShards"], 10)  # 4 local + 4 + 3 + 3 cloud

    def test_execute_blocked_without_active_colab_lease(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / ".byte-os").mkdir(parents=True)
            (root / ".byte-os/compute-lease.json").write_text(
                json.dumps({"colab": {"balanceCU": 699.0, "leases": [{"id": "old", "status": "released"}]}}),
                encoding="utf-8",
            )
            out = colab_pool.run_queue(
                project_root=root,
                shards=["f0", "f1"],
                minutes_per_shard=30.0,
                command_template="python3 run.py --shard {shard}",
                execute=True,
            )
            self.assertFalse(out["ok"])
            self.assertEqual(out["reason"], "MISSING_ACTIVE_COLAB_LEASE")

    def test_acquire_gpu_session_with_fallback(self) -> None:
        from unittest.mock import patch
        from types import SimpleNamespace

        calls: list[list[str]] = []

        def _fake_run(cmd, **kw):
            calls.append(list(cmd))
            if "A100" in cmd:
                return SimpleNamespace(returncode=1, stdout="", stderr="Error 503 Service Unavailable")
            if "H100" in cmd:
                return SimpleNamespace(returncode=0, stdout="Created session s1 (H100)", stderr="")
            return SimpleNamespace(returncode=1, stdout="", stderr="unexpected")

        with patch.object(colab_pool.subprocess, "run", side_effect=_fake_run):
            res = colab_pool.acquire_gpu_session_with_fallback(
                "s1", ("A100:hm", "A100", "H100", "T4"), cli_bin="/usr/local/bin/colab"
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["gpu"], "H100")
        self.assertFalse(res["highMem"])
        self.assertEqual(len(res["attempts"]), 3)
        self.assertIn("--high-mem", calls[0])
        self.assertNotIn("--high-mem", calls[1])

        with patch.object(
            colab_pool.subprocess,
            "run",
            return_value=SimpleNamespace(returncode=1, stdout="", stderr="503 unavailable"),
        ):
            fail_res = colab_pool.acquire_gpu_session_with_fallback(
                "s2", ("A100", "L4"), cli_bin="/usr/local/bin/colab"
            )
        self.assertFalse(fail_res["ok"])
        self.assertEqual(fail_res["reason"], "ALL_GPU_TIERS_UNAVAILABLE")

    def test_launch_and_poll_detached_job_parse(self) -> None:
        from unittest.mock import patch
        from types import SimpleNamespace

        def _fake_exec(cmd, input=None, **kw):
            if "DETACHED_LAUNCH_JSON" in (input or ""):
                return SimpleNamespace(
                    returncode=0,
                    stdout='DETACHED_LAUNCH_JSON:{"state": "running", "pid": 4321, "rc": null}\n',
                    stderr="",
                )
            return SimpleNamespace(
                returncode=0,
                stdout='DETACHED_POLL_JSON:{"status": {"state": "running", "pid": 4321}, "alive": true, "tail": ["epoch 1"]}\n',
                stderr="",
            )

        with patch.object(colab_pool.subprocess, "run", side_effect=_fake_exec):
            launched = colab_pool.launch_detached_job(
                "s1", ["python3", "-u", "run.py"], env={"SCGPT_FOLD": "rpe1:1"}, cli_bin="/usr/local/bin/colab"
            )
            polled = colab_pool.poll_detached_job("s1", cli_bin="/usr/local/bin/colab")
        self.assertTrue(launched["ok"])
        self.assertEqual(launched["status"]["pid"], 4321)
        self.assertTrue(polled["ok"])
        self.assertTrue(polled["poll"]["alive"])
        self.assertEqual(polled["poll"]["tail"], ["epoch 1"])

    def test_upload_file_resilient_chunked_assembly(self) -> None:
        from unittest.mock import patch
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "sanitized_payload.tar.gz"
            f.write_bytes(b"hello-colab-" * 150000)  # ~1.8 MB
            sha = colab_pool._sha256_local_file(f)

            def _fake_run(cmd, input=None, **kw):
                if "PRE_SHA" in (input or ""):
                    return SimpleNamespace(returncode=0, stdout="PRE_SHA:MISSING\n", stderr="")
                if "ASSEMBLE_OK" in (input or ""):
                    return SimpleNamespace(returncode=0, stdout=f"ASSEMBLE_OK:{sha}\n", stderr="")
                return SimpleNamespace(returncode=0, stdout="ok", stderr="")

            with patch.object(colab_pool.subprocess, "run", side_effect=_fake_run):
                res = colab_pool.upload_file_resilient(
                    "s1", f, "/content/sanitized_payload.tar.gz", chunk_mb=1, concurrency=2, cli_bin="/usr/local/bin/colab"
                )
            self.assertTrue(res["ok"])
            self.assertEqual(res["mode"], "chunked")
            self.assertEqual(res["chunks"], 2)

    def test_acquire_multi_stops_gracefully_on_412(self) -> None:
        from unittest.mock import patch
        from types import SimpleNamespace

        def _fake_run(cmd, **kw):
            # Fast-fail env must be injected
            self.assertEqual(kw["env"]["COLAB_CLI_ASSIGN_RETRIES"], "0")
            if "worker_1" in cmd and "T4" in cmd:
                return SimpleNamespace(returncode=0, stdout="Session READY", stderr="")
            if "worker_1" in cmd:
                return SimpleNamespace(returncode=1, stdout="", stderr="503 Service Unavailable")
            return SimpleNamespace(
                returncode=1,
                stdout="",
                stderr="Allocation refused (precondition failed 412). Too many active sessions.",
            )

        with tempfile.TemporaryDirectory() as td:
            with patch.object(colab_pool.subprocess, "run", side_effect=_fake_run):
                res = colab_pool.acquire_multi_sessions(
                    max_cards=5,
                    prefix="worker",
                    preference=("A100", "T4"),
                    config_dir=td,
                    stagger_sec=0.0,
                    cli_bin="/usr/local/bin/colab",
                )
        self.assertTrue(res["ok"])
        self.assertEqual(res["acquiredCount"], 1)
        self.assertTrue(res["limitReached412"])
        self.assertIsNone(res["cards"][0]["configPath"])

    def test_recommend_slots_and_dispatch_multi_slot_dry_run(self) -> None:
        t4_warm = colab_pool.recommend_slots_for_card(15360, gpu_type="T4", est_job_vram_mb=2000, mode="warm-worker")
        self.assertEqual(t4_warm["slotsPerCard"], 1)
        self.assertFalse(t4_warm["fallbackToServer5090"])

        # T4 multi-proc capped at 2 slots even if VRAM allows more (benchmark: 4-slot contended slower)
        t4_mp = colab_pool.recommend_slots_for_card(15360, gpu_type="T4", est_job_vram_mb=1200, mode="multi-proc")
        self.assertEqual(t4_mp["slotsPerCard"], 2)

        huge = colab_pool.recommend_slots_for_card(15360, gpu_type="T4", est_job_vram_mb=18000, mode="warm-worker")
        self.assertEqual(huge["slotsPerCard"], 0)
        self.assertTrue(huge["fallbackToServer5090"])

        plan = colab_pool.dispatch_multi_slot(
            project_root=None,
            shards=["f0", "f1", "f2", "f3"],
            command_template="python3 run.py --shards {shards_csv}",
            upload_paths=["sanitized_inputs.tar.gz"],
            max_cards=2,
            mode="warm-worker",
            execute=False,
        )
        self.assertTrue(plan["ok"])
        self.assertEqual(plan["mode"], "dry_run")
        self.assertEqual(len(plan["buckets"]), 2)
        self.assertTrue(plan["adaptive412Handling"])

        with self.assertRaises(ValueError):
            colab_pool.dispatch_multi_slot(
                project_root=None,
                shards=["f0"],
                command_template="python3 run.py",
                upload_paths=["secret_heldout_labels.npz"],
                execute=False,
            )

    def test_ssh_run_falls_back_to_exec_on_255(self) -> None:
        from unittest.mock import patch
        from types import SimpleNamespace

        def _fake_run(cmd, input=None, **kw):
            if "ssh" in cmd:
                return SimpleNamespace(returncode=255, stdout="", stderr="HTTP 429 too many ssh")
            return SimpleNamespace(returncode=0, stdout="Tesla T4\n", stderr="")

        with patch.object(colab_pool.subprocess, "run", side_effect=_fake_run):
            res = colab_pool.ssh_run("s1", "nvidia-smi", identity="/tmp/fake_key", cli_bin="/usr/local/bin/colab")
        self.assertTrue(res["ok"])
        self.assertEqual(res["transport"], "exec_fallback")
        self.assertIn("Tesla T4", res["stdout"])

    def test_default_high_tier_order_and_public_api_fallback(self) -> None:
        from unittest.mock import patch
        from types import SimpleNamespace

        self.assertEqual(colab_pool.DEFAULT_GPU_FALLBACK_ORDER[0], "H100")
        self.assertEqual(
            colab_pool.DEFAULT_GPU_FALLBACK_ORDER,
            ("H100", "A100:hm", "A100", "G4", "L4", "T4:hm", "T4"),
        )
        h100_mp = colab_pool.recommend_slots_for_card(81920, gpu_type="H100", est_job_vram_mb=4000, mode="multi-proc")
        self.assertEqual(h100_mp["slotsPerCard"], 6)

        seen_cmds: list[list[str]] = []

        def _fake_run(cmd, **kw):
            seen_cmds.append(list(cmd))
            if "--public-api" in cmd and "H100" in cmd:
                return SimpleNamespace(returncode=0, stdout="Session READY (H100)", stderr="")
            return SimpleNamespace(returncode=1, stdout="", stderr="Error 503 Service Unavailable")

        with patch.object(colab_pool.subprocess, "run", side_effect=_fake_run):
            res = colab_pool.acquire_gpu_session_with_fallback(
                "s_hi",
                cli_bin="/usr/local/bin/colab",
                public_api_fallback=True,
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["gpu"], "H100")
        self.assertEqual(res["channel"], "public_api")
        self.assertEqual(len(seen_cmds), 2)
        self.assertNotIn("--public-api", seen_cmds[0])
        self.assertIn("--public-api", seen_cmds[1])
        self.assertNotIn("--config", seen_cmds[1])


if __name__ == "__main__":
    unittest.main()
