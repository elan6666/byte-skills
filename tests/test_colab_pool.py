from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/byte-design-supervise/scripts"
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


if __name__ == "__main__":
    unittest.main()
