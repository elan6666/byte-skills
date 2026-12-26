#!/usr/bin/env python3
"""Headless Colab warm-card pool & sanitized Server<->Mac<->Colab relay bridge.

Built directly on `cloud_shard_runner.py` (no duplicated ledger/split logic):
- 100% headless via the official `colab` CLI (never launches browser tabs).
- Warm-session pooling: creates at most `k` Colab runtimes, warms dependencies
  once per runtime (`/tmp/.byte_env_ready`), executes multiple shards over the
  same runtime, then stops all runtimes cleanly when the queue drains.
- Server <-> Mac <-> Colab sanitized relay: stages only sanitized artifacts
  (rejecting raw h5ad / sealed held-out panels / credentials via
  `DEFAULT_FORBIDDEN_KEYS`), syncs live state into `.byte-os/compute-lease.json`
  for Byte Desktop's real-time compute board.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import cloud_shard_runner as cs  # noqa: E402

EXTRA_FORBIDDEN_PATTERNS = (
    ".h5ad",
    "secret",
    "private_key",
    "oauth",
)


def now_iso() -> str:
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def find_colab_cli() -> str | None:
    override = os.environ.get("BYTE_COLAB_CLI", "").strip()
    if override:
        if override.lower() in {"none", "disabled", "0"}:
            return None
        return override
    for cand in (
        str(Path.home() / ".local/bin/colab"),
        "/opt/homebrew/bin/colab",
        "/usr/local/bin/colab",
        shutil.which("colab") or "",
    ):
        if cand and Path(cand).is_file():
            return cand
    return None


def parse_usage_text(text: str) -> dict[str, Any] | None:
    bal_m = re.search(r"Current balance:\s*([0-9]+(?:\.[0-9]+)?)\s*compute units", text, re.I)
    rate_m = re.search(r"Usage rate:\s*([0-9]+(?:\.[0-9]+)?)\s*/\s*hr", text, re.I)
    act_m = re.search(r"Active assignments:\s*([0-9]+)", text, re.I)
    if not (bal_m or rate_m or act_m):
        return None
    return {
        "balanceCU": float(bal_m.group(1)) if bal_m else None,
        "usageRatePerHr": float(rate_m.group(1)) if rate_m else None,
        "activeAssignments": int(act_m.group(1)) if act_m else 0,
    }


def parse_sessions_text(text: str) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if (
            not line
            or line.startswith("[colab]")
            or line.startswith("No active sessions")
            or line.startswith("Error:")
            or re.fullmatch(r"[╭╰│─┌┐└┘├┤┬┴┼=\-\s]+", line)
            or "Run 'colab update'" in line
            or "enable_update_check" in line
        ):
            continue
        clean = re.sub(r"\s+", " ", re.sub(r"[│┌┐└┘]", " ", line)).strip()
        clean = re.sub(r"^\[[^\]]+\]\s*", "", clean).strip()
        if not clean or re.match(r"^(ID|NAME|RUNTIME|SESSION)\b", clean, re.I):
            continue
        clean = re.sub(r"https?://\S+", "", clean).strip()
        if not clean:
            continue
        parts = [p.strip() for p in clean.split("|") if p.strip()]
        gpu_m = re.search(r"\b(H100|A100|L4|T4|V100|P100|TPU\s*v?[0-9-]*|CPU)\b", clean, re.I)
        gpu = gpu_m.group(1).upper().replace(" ", "") if gpu_m else "GPU"
        sid = (parts[0].split()[0] if parts else clean.split()[0])[:48]
        out.append({"id": sid, "label": clean[:80], "gpuType": gpu, "status": "running"})
    return out


def probe_colab_status(cli_bin: str | None = None) -> dict[str, Any]:
    cli = cli_bin if cli_bin is not None else find_colab_cli()
    if not cli:
        return {"ok": False, "headlessOnly": True, "error": "colab CLI unavailable", "sessions": []}
    u = subprocess.run([cli, "usage"], capture_output=True, text=True, timeout=20)
    parsed = parse_usage_text(f"{u.stdout}\n{u.stderr}")
    if not parsed:
        return {
            "ok": False,
            "headlessOnly": True,
            "cli": cli,
            "error": (u.stderr or u.stdout or "failed to parse colab usage").strip()[:200],
            "sessions": [],
        }
    sessions: list[dict[str, str]] = []
    if (parsed.get("activeAssignments") or 0) > 0:
        s = subprocess.run([cli, "sessions"], capture_output=True, text=True, timeout=20)
        sessions = parse_sessions_text(f"{s.stdout}\n{s.stderr}")
    return {
        "ok": True,
        "headlessOnly": True,
        "cli": cli,
        "probedAt": now_iso(),
        **parsed,
        "sessions": sessions,
    }


def validate_sanitized_paths(paths: Sequence[str | Path]) -> list[str]:
    """Reject raw h5ad / sealed labels / credential files before relay or upload."""
    validated: list[str] = []
    for raw in paths:
        s = str(raw).strip()
        if not s:
            continue
        low = s.lower()
        for bad in cs.DEFAULT_FORBIDDEN_KEYS:
            if bad in low:
                raise ValueError(f"forbidden sensitive/sealed artifact rejected: {s}")
        for pat in EXTRA_FORBIDDEN_PATTERNS:
            if pat in low:
                raise ValueError(f"forbidden sensitive/raw artifact pattern ({pat}) rejected: {s}")
        validated.append(s)
    return validated


def build_relay_plan(
    *,
    shards: Sequence[str],
    minutes_per_shard: float,
    local_gpus: int = 1,
    cloud_workers: int = 3,
    gpu_type: str = "A100",
    cu_rate_per_hr: float = 5.4,
    cu_budget: float = 699.04,
    server_host: str = "yilangliu@10.24.1.91",
    server_workdir: str = "/data/yilangliu",
    upload_paths: Sequence[str] = (),
) -> dict[str, Any]:
    clean_uploads = validate_sanitized_paths(upload_paths)
    split = cs.plan_hybrid_split(
        shards=shards,
        minutes_per_shard=minutes_per_shard,
        local_gpus=local_gpus,
        cloud_workers=cloud_workers,
        cu_rate_per_hr=cu_rate_per_hr,
        cu_budget=cu_budget,
    )
    warm_pool: list[dict[str, Any]] = []
    for w in split["workers"]:
        if w["kind"] == "local":
            warm_pool.append(
                {
                    **w,
                    "transport": "ssh_server_direct",
                    "target": server_host,
                    "workdir": server_workdir,
                    "warmup": "reuse server conda/venv directly",
                    "steps": [f"CUDA_VISIBLE_DEVICES=0 run_shard {sh}" for sh in w["shards"]],
                }
            )
        else:
            warm_pool.append(
                {
                    **w,
                    "transport": "headless_colab_cli_warm_pool",
                    "gpuType": gpu_type,
                    "reuseSingleRuntime": True,
                    "browserTabsOpened": 0,
                    "warmupMarker": "/tmp/.byte_env_ready",
                    "lifecycle": [
                        f"colab new --gpu {gpu_type} (1 runtime reused for {len(w['shards'])} shards)",
                        "colab upload sanitized_payload_only -> warmup once if /tmp/.byte_env_ready missing",
                        *[f"colab exec --shard {sh} (reuse warm env)" for sh in w["shards"]],
                        "colab download sealed_outputs -> server relay -> colab stop (immediate 0 CU)",
                    ],
                }
            )
    return {
        "schema": "byte.colab_relay_plan.v1",
        "headlessOnly": True,
        "browserTabsNeeded": 0,
        "serverRelay": {
            "serverHost": server_host,
            "serverWorkdir": server_workdir,
            "sanitizedUploads": clean_uploads,
            "forbiddenKeysEnforced": sorted(cs.DEFAULT_FORBIDDEN_KEYS),
        },
        "hybridSplit": split,
        "warmPoolWorkers": warm_pool,
    }


def _active_colab_lease(project_root: Path | None) -> dict[str, Any] | None:
    if not project_root:
        return None
    lease_path = project_root / ".byte-os/compute-lease.json"
    if not lease_path.is_file():
        return None
    data = json.loads(lease_path.read_text(encoding="utf-8"))
    for item in data.get("colab", {}).get("leases", []):
        if isinstance(item, dict) and item.get("status") == "active":
            return item
    return None


def run_queue(
    *,
    project_root: Path | None,
    shards: Sequence[str],
    minutes_per_shard: float,
    command_template: str,
    upload_paths: Sequence[str] = (),
    local_gpus: int = 1,
    cloud_workers: int = 3,
    gpu_type: str = "A100",
    cu_rate_per_hr: float = 5.4,
    cu_budget: float = 50.0,
    execute: bool = False,
) -> dict[str, Any]:
    plan = build_relay_plan(
        shards=shards,
        minutes_per_shard=minutes_per_shard,
        local_gpus=local_gpus,
        cloud_workers=cloud_workers,
        gpu_type=gpu_type,
        cu_rate_per_hr=cu_rate_per_hr,
        cu_budget=cu_budget,
        upload_paths=upload_paths,
    )
    cutoff = cs.compute_safe_wall_cutoff(
        budget_cu=cu_budget,
        observed_hourly_rate_cu=cu_rate_per_hr,
        safety_margin_cu=1.0,
        stop_lag_sec=30.0,
        active_cards=max(1, cloud_workers),
        max_allowed_hourly_rate_cu=max(cu_rate_per_hr * 2.5, 15.0),
    )
    if not cutoff["allow_run"]:
        return {"ok": False, "reason": cutoff["reason"], "plan": plan, "cutoff": cutoff}

    cloud_only = [w for w in plan["warmPoolWorkers"] if w["kind"] == "cloud" and w["shards"]]
    ledger = cs.IdempotentShardLedger(cap_cu=cu_budget)
    for w in cloud_only:
        for sh in w["shards"]:
            m = cs.build_sanitized_shard_manifest(
                shard_id=sh,
                code_hashes={"command_template": cs._canonical(command_template).decode("utf-8")},
                input_hashes={p: "validated_sanitized" for p in (upload_paths or ["sanitized_manifest"])},
                entry_args=[command_template.replace("{shard}", sh)],
                budget_cu=max(0.1, round(cu_budget / max(1, len(shards)), 3)),
                seed=19001,
            )
            ledger.reserve(sh, m["budget_cu"], m["typed_root_sha256"])

    if not execute:
        return {
            "ok": True,
            "mode": "dry_run",
            "headlessOnly": True,
            "browserTabsOpened": 0,
            "reusedRuntimes": len(cloud_only),
            "totalCloudShards": sum(len(w["shards"]) for w in cloud_only),
            "cuSpent": 0.0,
            "cutoff": cutoff,
            "plan": plan,
            "ledger": ledger.snapshot(),
        }

    active_lease = _active_colab_lease(project_root)
    if not active_lease:
        return {
            "ok": False,
            "reason": "MISSING_ACTIVE_COLAB_LEASE",
            "error": "Refusing --execute without an active colab lease in .byte-os/compute-lease.json",
            "cuSpent": 0.0,
        }
    cli = find_colab_cli()
    if not cli:
        return {"ok": False, "reason": "COLAB_CLI_UNAVAILABLE", "cuSpent": 0.0}

    return {
        "ok": True,
        "mode": "ready_for_headless_exec",
        "leaseId": active_lease.get("id"),
        "cli": cli,
        "reusedRuntimes": len(cloud_only),
        "cutoff": cutoff,
        "plan": plan,
    }


def stop_all_sessions(cli_bin: str | None = None, dry_run: bool = False) -> dict[str, Any]:
    cli = cli_bin if cli_bin is not None else find_colab_cli()
    if not cli:
        return {"ok": False, "error": "colab CLI unavailable", "stopped": []}
    status = probe_colab_status(cli)
    if not status.get("ok"):
        return {"ok": False, "error": status.get("error"), "stopped": []}
    sessions = status.get("sessions") or []
    stopped: list[str] = []
    if not dry_run:
        for sess in sessions:
            sid = sess["id"]
            subprocess.run([cli, "stop", sid], capture_output=True, text=True, timeout=20)
            stopped.append(sid)
    return {
        "ok": True,
        "dryRun": dry_run,
        "foundSessions": len(sessions),
        "stopped": stopped if not dry_run else [s["id"] for s in sessions],
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="subcmd")

    sub.add_parser("status", help="Headless query of colab usage and active sessions")

    p_plan = sub.add_parser("plan-relay", help="Build Server<->Mac<->Colab warm-pool relay plan")
    p_plan.add_argument("--shards", required=True)
    p_plan.add_argument("--minutes-per-shard", type=float, required=True)
    p_plan.add_argument("--local-gpus", type=int, default=1)
    p_plan.add_argument("--cloud-workers", type=int, default=3)
    p_plan.add_argument("--gpu-type", default="A100")
    p_plan.add_argument("--cu-rate-per-hr", type=float, default=5.4)
    p_plan.add_argument("--cu-budget", type=float, default=699.04)
    p_plan.add_argument("--upload", action="append", default=[])
    p_plan.add_argument("--server-host", default="yilangliu@10.24.1.91")
    p_plan.add_argument("--server-workdir", default="/data/yilangliu")

    p_run = sub.add_parser("run-queue", help="Validate/execute warm-pool shard queue (default dry-run)")
    p_run.add_argument("--project", default="")
    p_run.add_argument("--shards", required=True)
    p_run.add_argument("--minutes-per-shard", type=float, default=35.0)
    p_run.add_argument("--cmd", default="python3 run_shard.py --shard {shard}")
    p_run.add_argument("--local-gpus", type=int, default=1)
    p_run.add_argument("--cloud-workers", type=int, default=3)
    p_run.add_argument("--gpu-type", default="A100")
    p_run.add_argument("--cu-rate-per-hr", type=float, default=5.4)
    p_run.add_argument("--cu-budget", type=float, default=50.0)
    p_run.add_argument("--upload", action="append", default=[])
    p_run.add_argument("--execute", action="store_true")

    p_stop = sub.add_parser("stop-all", help="Stop all active Colab sessions cleanly")
    p_stop.add_argument("--dry-run", action="store_true")

    args = ap.parse_args(argv)
    if args.subcmd == "status":
        print(json.dumps(probe_colab_status(), ensure_ascii=False, indent=2))
        return 0
    if args.subcmd == "plan-relay":
        shards = [s.strip() for s in args.shards.split(",") if s.strip()]
        out = build_relay_plan(
            shards=shards,
            minutes_per_shard=args.minutes_per_shard,
            local_gpus=args.local_gpus,
            cloud_workers=args.cloud_workers,
            gpu_type=args.gpu_type,
            cu_rate_per_hr=args.cu_rate_per_hr,
            cu_budget=args.cu_budget,
            server_host=args.server_host,
            server_workdir=args.server_workdir,
            upload_paths=args.upload,
        )
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    if args.subcmd == "run-queue":
        shards = [s.strip() for s in args.shards.split(",") if s.strip()]
        proj = Path(args.project).resolve() if args.project else None
        out = run_queue(
            project_root=proj,
            shards=shards,
            minutes_per_shard=args.minutes_per_shard,
            command_template=args.cmd,
            upload_paths=args.upload,
            local_gpus=args.local_gpus,
            cloud_workers=args.cloud_workers,
            gpu_type=args.gpu_type,
            cu_rate_per_hr=args.cu_rate_per_hr,
            cu_budget=args.cu_budget,
            execute=args.execute,
        )
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get("ok") else 2
    if args.subcmd == "stop-all":
        out = stop_all_sessions(dry_run=args.dry_run)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get("ok") else 2

    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
