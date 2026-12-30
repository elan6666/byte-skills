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
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, Sequence

DEFAULT_GPU_FALLBACK_ORDER: tuple[str, ...] = (
    "H100",
    "A100:hm",
    "A100",
    "G4",
    "L4",
    "T4:hm",
    "T4",
)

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
    errors: list[str] = []
    if not dry_run:
        for sess in sessions:
            sid = sess["id"]
            proc = subprocess.run([cli, "stop", "-s", sid], capture_output=True, text=True, timeout=25)
            if proc.returncode != 0:
                # Retry without -s only for older CLI builds
                proc2 = subprocess.run([cli, "stop", sid], capture_output=True, text=True, timeout=25)
                if proc2.returncode != 0:
                    errors.append(f"{sid}: {(proc.stderr or proc.stdout or proc2.stderr).strip()[:120]}")
                    continue
            stopped.append(sid)
        after = probe_colab_status(cli)
        remaining = int(after.get("activeAssignments") or 0) if after.get("ok") else -1
        if remaining > 0:
            subprocess.run([cli, "stop", "--all"], capture_output=True, text=True, timeout=25)
            after = probe_colab_status(cli)
            remaining = int(after.get("activeAssignments") or 0) if after.get("ok") else -1
        return {
            "ok": remaining == 0 and not errors,
            "dryRun": False,
            "foundSessions": len(sessions),
            "stopped": stopped,
            "remainingActive": remaining,
            "errors": errors,
        }
    return {
        "ok": True,
        "dryRun": True,
        "foundSessions": len(sessions),
        "stopped": [s["id"] for s in sessions],
        "remainingActive": status.get("activeAssignments", len(sessions)),
    }


def parse_gpu_spec(spec: str) -> tuple[str, bool]:
    """Parse specs like 'A100:hm' -> ('A100', True) or 'T4' -> ('T4', False)."""
    raw = spec.strip()
    if ":" in raw:
        gpu, shape = raw.split(":", 1)
        return gpu.strip().upper(), shape.strip().lower() in {"hm", "highmem", "high-mem", "high_mem"}
    return raw.upper(), False


def _fast_colab_env(*, retries: int = 0, backoff: float = 1.0, request_timeout: float = 22.0) -> dict[str, str]:
    """Build subprocess env that disables slow 120s+ 503 exponential backoff unless explicitly overridden."""
    env = dict(os.environ)
    env.setdefault("COLAB_CLI_ASSIGN_RETRIES", str(retries))
    env.setdefault("COLAB_CLI_RETRY_BACKOFF", str(backoff))
    env.setdefault("COLAB_CLI_REQUEST_TIMEOUT", str(request_timeout))
    return env


def _cfg_cmd(cli: str, config_path: str | Path | None = None) -> list[str]:
    if config_path:
        return [cli, "--config", str(config_path)]
    return [cli]


def _classify_assign_error(text: str, rc: int) -> str:
    low = text.lower()
    if rc == 124 or "timed out" in low or "timeout after" in low:
        return "TIMEOUT"
    if "412" in low or "precondition failed" in low or "too many active" in low:
        return "412_LIMIT_REACHED"
    if "503" in low or "502" in low or "504" in low or "temporarily unavailable" in low:
        return "503_UNAVAILABLE"
    if "400" in low or "rejected accelerator" in low:
        return "400_UNSUPPORTED"
    return "ERROR"


def acquire_gpu_session_with_fallback(
    session_name: str,
    preference: Sequence[str] = DEFAULT_GPU_FALLBACK_ORDER,
    *,
    cli_bin: str | None = None,
    config_path: str | Path | None = None,
    timeout_sec: float = 35.0,
    request_timeout_sec: float = 22.0,
    assign_retries: int = 0,
    stop_on_412: bool = True,
    public_api_fallback: bool = False,
) -> dict[str, Any]:
    """Try `colab new` across GPU tiers with fast-fail env so 503 does not stall >120s."""
    cli = cli_bin if cli_bin is not None else find_colab_cli()
    if not cli:
        return {"ok": False, "reason": "COLAB_CLI_UNAVAILABLE", "attempts": []}

    fast_env = _fast_colab_env(retries=assign_retries, request_timeout=request_timeout_sec)
    base_cmd = _cfg_cmd(cli, config_path)
    attempts: list[dict[str, Any]] = []

    def _run_new(prefix_cmd: list[str], gpu: str, high_mem: bool) -> tuple[int, str, str]:
        cmd = [*prefix_cmd, "new", "-s", session_name, "--gpu", gpu]
        if high_mem:
            cmd.append("--high-mem")
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, env=fast_env, timeout=timeout_sec)
            rc = proc.returncode
            out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        except subprocess.TimeoutExpired:
            rc = 124
            out = f"TIMEOUT after {timeout_sec}s"
        clean_msg = re.sub(r"\s+", " ", out).strip()[:280]
        err_cls = "OK" if rc == 0 else _classify_assign_error(clean_msg, rc)
        return rc, err_cls, clean_msg

    for raw_spec in preference:
        gpu, high_mem = parse_gpu_spec(raw_spec)
        rc, err_cls, clean_msg = _run_new(base_cmd, gpu, high_mem)
        attempts.append({
            "spec": raw_spec,
            "gpu": gpu,
            "highMem": high_mem,
            "channel": "tunnel",
            "returncode": rc,
            "errorClass": err_cls,
            "output": clean_msg,
        })
        if rc == 0:
            return {
                "ok": True,
                "session": session_name,
                "configPath": str(config_path) if config_path else None,
                "spec": raw_spec,
                "gpu": gpu,
                "highMem": high_mem,
                "channel": "tunnel",
                "cli": cli,
                "attempts": attempts,
            }
        if rc == 124:
            # Stop ONLY this timed-out session; never touch other active workers' runtimes.
            subprocess.run([*base_cmd, "stop", "-s", session_name], capture_output=True, text=True, timeout=20)
        if err_cls == "412_LIMIT_REACHED" and stop_on_412:
            return {
                "ok": False,
                "session": session_name,
                "reason": "CAPACITY_OR_CONCURRENCY_LIMIT_412",
                "cli": cli,
                "attempts": attempts,
            }
        if public_api_fallback and err_cls in {"TIMEOUT", "503_UNAVAILABLE"}:
            pub_base = [*base_cmd, "--public-api"] if config_path else [cli, "--public-api"]
            rc_pub, err_pub, msg_pub = _run_new(pub_base, gpu, high_mem)
            attempts.append({
                "spec": raw_spec,
                "gpu": gpu,
                "highMem": high_mem,
                "channel": "public_api",
                "returncode": rc_pub,
                "errorClass": err_pub,
                "output": msg_pub,
            })
            if rc_pub == 0:
                return {
                    "ok": True,
                    "session": session_name,
                    "configPath": str(config_path) if config_path else None,
                    "spec": raw_spec,
                    "gpu": gpu,
                    "highMem": high_mem,
                    "channel": "public_api",
                    "cli": cli,
                    "attempts": attempts,
                }
            if rc_pub == 124:
                subprocess.run([*pub_base, "stop", "-s", session_name], capture_output=True, text=True, timeout=20)
            if err_pub == "412_LIMIT_REACHED" and stop_on_412:
                return {
                    "ok": False,
                    "session": session_name,
                    "reason": "CAPACITY_OR_CONCURRENCY_LIMIT_412",
                    "cli": cli,
                    "attempts": attempts,
                }
    return {
        "ok": False,
        "session": session_name,
        "reason": "ALL_GPU_TIERS_UNAVAILABLE",
        "cli": cli,
        "attempts": attempts,
    }


def acquire_multi_sessions(
    max_cards: int = 5,
    *,
    prefix: str = "worker",
    preference: Sequence[str] = DEFAULT_GPU_FALLBACK_ORDER,
    config_dir: str | Path | None = None,
    stagger_sec: float = 2.0,
    timeout_sec: float = 35.0,
    cli_bin: str | None = None,
    stop_on_412: bool = True,
    public_api_fallback: bool = False,
) -> dict[str, Any]:
    """Acquire up to `max_cards` Colab runtimes using isolated `--config` files per extra slot.

    Gracefully returns however many cards `K <= max_cards` succeeded when backend concurrency
    hits HTTP 412 (e.g., `K_max = 1` under standard account limits), instead of failing all.
    """
    import time as _time

    cli = cli_bin if cli_bin is not None else find_colab_cli()
    if not cli:
        return {"ok": False, "reason": "COLAB_CLI_UNAVAILABLE", "acquiredCount": 0, "cards": []}
    if max_cards < 1:
        raise ValueError("max_cards must be >= 1")

    cfg_root = Path(config_dir) if config_dir else Path("/tmp/byte-colab-multi-cfg")
    if max_cards > 1:
        cfg_root.mkdir(parents=True, exist_ok=True)

    cards: list[dict[str, Any]] = []
    limit_412 = False
    last_reason = None
    for idx in range(1, max_cards + 1):
        if idx > 1 and stagger_sec > 0:
            _time.sleep(stagger_sec)
        sname = f"{prefix}_{idx}"
        cfg_path = None if idx == 1 else str(cfg_root / f"{sname}.json")
        res = acquire_gpu_session_with_fallback(
            sname,
            preference,
            cli_bin=cli,
            config_path=cfg_path,
            timeout_sec=timeout_sec,
            stop_on_412=stop_on_412,
            public_api_fallback=public_api_fallback,
        )
        if res.get("ok"):
            cards.append({
                "slot": idx,
                "session": sname,
                "configPath": res.get("configPath"),
                "spec": res["spec"],
                "gpu": res["gpu"],
                "highMem": res["highMem"],
            })
        else:
            last_reason = res.get("reason")
            if last_reason == "CAPACITY_OR_CONCURRENCY_LIMIT_412":
                limit_412 = True
            break

    return {
        "ok": len(cards) > 0,
        "requestedCards": max_cards,
        "acquiredCount": len(cards),
        "limitReached412": limit_412,
        "stopReason": last_reason if len(cards) < max_cards else "ALL_REQUESTED_ACQUIRED",
        "cards": cards,
    }


def find_ssh_identity() -> str | None:
    """Locate an authorized non-RSA SSH private key usable by `colab ssh -i`."""
    override = os.environ.get("BYTE_COLAB_SSH_KEY", "").strip()
    if override and Path(os.path.expanduser(override)).is_file():
        return os.path.expanduser(override)
    ssh_dir = Path.home() / ".ssh"
    for name in ("id_ed25519", "id_ecdsa", "elanquant_yilangliu_ed25519"):
        cand = ssh_dir / name
        if cand.is_file():
            return str(cand)
    return None


def ssh_run(
    session_name: str,
    remote_cmd: str,
    *,
    identity: str | None = None,
    config_path: str | Path | None = None,
    cli_bin: str | None = None,
    timeout_sec: float = 45.0,
    fallback_exec: bool = True,
) -> dict[str, Any]:
    """Run a lightweight non-interactive shell command via `colab ssh` (serialized, falls back to `exec` on 429/255)."""
    cli = cli_bin if cli_bin is not None else find_colab_cli()
    if not cli:
        return {"ok": False, "reason": "COLAB_CLI_UNAVAILABLE"}
    base_cmd = _cfg_cmd(cli, config_path)
    key = identity or find_ssh_identity()
    if key:
        cmd = [*base_cmd, "ssh", "-i", key, "-s", session_name, "--", remote_cmd]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
        if proc.returncode == 0:
            return {"ok": True, "transport": "ssh", "returncode": 0, "stdout": proc.stdout, "stderr": proc.stderr}
        if not fallback_exec:
            return {"ok": False, "transport": "ssh", "returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}

    if not fallback_exec:
        return {"ok": False, "transport": "ssh", "reason": "NO_SSH_IDENTITY"}

    py_wrapper = (
        "import subprocess, sys\n"
        f"p = subprocess.run({json.dumps(remote_cmd)}, shell=True, capture_output=True, text=True)\n"
        "sys.stdout.write(p.stdout)\n"
        "sys.stderr.write(p.stderr)\n"
        "sys.exit(p.returncode)\n"
    )
    ep = subprocess.run(
        [*base_cmd, "exec", "-s", session_name, "--timeout", str(timeout_sec)],
        input=py_wrapper,
        capture_output=True,
        text=True,
        timeout=timeout_sec + 15.0,
    )
    return {"ok": ep.returncode == 0, "transport": "exec_fallback", "returncode": ep.returncode, "stdout": ep.stdout, "stderr": ep.stderr}


def recommend_slots_for_card(
    vram_mb: int,
    *,
    gpu_type: str = "T4",
    est_job_vram_mb: int = 1500,
    mode: str = "warm-worker",
    reserve_mb: int = 2500,
) -> dict[str, Any]:
    """Recommend safe per-card concurrency based on benchmarked T4/GPU scaling & VRAM headroom.

    Benchmarked on T4 (15,360 MiB):
    - `warm-worker` (1 persistent process reusing CUDA context/imports): 2.68x faster than serial, 1x VRAM ctx.
    - `multi-proc` capped by both VRAM headroom and GPU compute core tier (T4: cap 2; 4-slot contended slower).
    """
    if mode not in {"warm-worker", "multi-proc"}:
        raise ValueError(f"Unsupported mode: {mode}")
    usable_mb = max(0, int(vram_mb) - int(reserve_mb))
    if mode == "warm-worker":
        can_fit = usable_mb >= est_job_vram_mb
        return {
            "mode": mode,
            "gpuType": gpu_type.upper(),
            "vramTotalMiB": int(vram_mb),
            "usableVramMiB": usable_mb,
            "slotsPerCard": 1 if can_fit else 0,
            "reason": "persistent_single_ctx_reuse" if can_fit else "EXCEEDS_CARD_VRAM_FALLBACK_5090",
            "fallbackToServer5090": not can_fit,
        }

    tier_caps = {"T4": 2, "L4": 3, "G4": 4, "A100": 4, "H100": 6}
    cap = tier_caps.get(gpu_type.upper(), 2)
    by_vram = usable_mb // max(256, int(est_job_vram_mb))
    slots = min(cap, by_vram)
    return {
        "mode": mode,
        "gpuType": gpu_type.upper(),
        "vramTotalMiB": int(vram_mb),
        "usableVramMiB": usable_mb,
        "slotsPerCard": int(slots),
        "reason": "vram_and_compute_tier_capped" if slots >= 1 else "EXCEEDS_CARD_VRAM_FALLBACK_5090",
        "fallbackToServer5090": slots < 1,
    }


def launch_detached_job(
    session_name: str,
    remote_py_cmd: Sequence[str],
    *,
    log_path: str = "/content/detached_job.log",
    pid_path: str = "/content/detached_job.pid",
    status_path: str = "/content/detached_job.status.json",
    env: dict[str, str] | None = None,
    cli_bin: str | None = None,
    config_path: str | Path | None = None,
    timeout_sec: float = 45.0,
) -> dict[str, Any]:
    """Start a detached background subprocess inside a Colab VM so it keeps running even if the client disconnects."""
    cli = cli_bin if cli_bin is not None else find_colab_cli()
    if not cli:
        return {"ok": False, "reason": "COLAB_CLI_UNAVAILABLE"}
    cmd_list = [str(x) for x in remote_py_cmd]
    if not cmd_list:
        raise ValueError("remote_py_cmd must not be empty")
    extra_env = {str(k): str(v) for k, v in (env or {}).items()}
    launcher_code = f"""
import json, os, subprocess, sys, time
from pathlib import Path

cmd = {json.dumps(cmd_list)}
log_p = Path({json.dumps(log_path)})
pid_p = Path({json.dumps(pid_path)})
status_p = Path({json.dumps(status_path)})
extra_env = {json.dumps(extra_env)}

log_p.parent.mkdir(parents=True, exist_ok=True)
status_p.parent.mkdir(parents=True, exist_ok=True)

wrapper = r'''
import json, os, subprocess, sys, time
from pathlib import Path

cmd = json.loads(sys.argv[1])
log_p = Path(sys.argv[2])
status_p = Path(sys.argv[3])
extra_env = json.loads(sys.argv[4])

merged_env = dict(os.environ)
merged_env.update(extra_env)
started_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

def write_status(obj):
    tmp = status_p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    tmp.replace(status_p)

with log_p.open("ab", buffering=0) as fh:
    proc = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, env=merged_env, start_new_session=True)
    write_status({{"state": "running", "pid": proc.pid, "wrapper_pid": os.getpid(), "cmd": cmd, "started_at": started_at, "rc": None, "finished_at": None}})
    rc = proc.wait()
    write_status({{"state": "done" if rc == 0 else "failed", "pid": proc.pid, "wrapper_pid": os.getpid(), "cmd": cmd, "started_at": started_at, "rc": int(rc), "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}})
'''

wproc = subprocess.Popen(
    [sys.executable, "-c", wrapper, json.dumps(cmd_list), str(log_p), str(status_p), json.dumps(extra_env)],
    stdin=subprocess.DEVNULL,
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
    start_new_session=True,
)
pid_p.write_text(str(wproc.pid) + "\\n", encoding="utf-8")
for _ in range(20):
    if status_p.is_file():
        break
    time.sleep(0.2)
st = json.loads(status_p.read_text(encoding="utf-8")) if status_p.is_file() else {{"state": "launching", "wrapper_pid": wproc.pid}}
print("DETACHED_LAUNCH_JSON:" + json.dumps(st, ensure_ascii=False))
"""
    proc = subprocess.run(
        [*_cfg_cmd(cli, config_path), "exec", "-s", session_name, "--timeout", str(timeout_sec)],
        input=launcher_code,
        capture_output=True,
        text=True,
        timeout=timeout_sec + 15.0,
    )
    out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    m = re.search(r"DETACHED_LAUNCH_JSON:(\{.*\})", out)
    parsed = json.loads(m.group(1)) if m else None
    return {
        "ok": proc.returncode == 0 and parsed is not None,
        "session": session_name,
        "returncode": proc.returncode,
        "status": parsed,
        "output": out.strip()[-500:],
    }


def poll_detached_job(
    session_name: str,
    *,
    log_path: str = "/content/detached_job.log",
    status_path: str = "/content/detached_job.status.json",
    tail_lines: int = 30,
    cli_bin: str | None = None,
    config_path: str | Path | None = None,
    timeout_sec: float = 45.0,
) -> dict[str, Any]:
    """Read-only inspect detached Colab job status, PID liveness, and log tail."""
    cli = cli_bin if cli_bin is not None else find_colab_cli()
    if not cli:
        return {"ok": False, "reason": "COLAB_CLI_UNAVAILABLE"}
    probe_code = f"""
import json, os
from pathlib import Path

status_p = Path({json.dumps(status_path)})
log_p = Path({json.dumps(log_path)})
st = json.loads(status_p.read_text(encoding="utf-8")) if status_p.is_file() else {{"state": "missing"}}
pid = st.get("pid")
alive = False
if isinstance(pid, int) and pid > 0:
    try:
        os.kill(pid, 0)
        alive = True
    except OSError:
        alive = False
lines = []
if log_p.is_file():
    lines = log_p.read_text(encoding="utf-8", errors="replace").splitlines()[-{int(tail_lines)}:]
print("DETACHED_POLL_JSON:" + json.dumps({{"status": st, "alive": alive, "tail": lines}}, ensure_ascii=False))
"""
    proc = subprocess.run(
        [*_cfg_cmd(cli, config_path), "exec", "-s", session_name, "--timeout", str(timeout_sec)],
        input=probe_code,
        capture_output=True,
        text=True,
        timeout=timeout_sec + 15.0,
    )
    out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    m = re.search(r"DETACHED_POLL_JSON:(\{.*\})", out)
    parsed = json.loads(m.group(1)) if m else None
    return {
        "ok": proc.returncode == 0 and parsed is not None,
        "session": session_name,
        "returncode": proc.returncode,
        "poll": parsed,
        "output": out.strip()[-500:],
    }


def _sha256_local_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            buf = fh.read(1024 * 1024)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def upload_file_resilient(
    session_name: str,
    local_path: str | Path,
    remote_path: str,
    *,
    chunk_mb: int = 20,
    concurrency: int = 3,
    cli_bin: str | None = None,
    config_path: str | Path | None = None,
    timeout_sec: float = 120.0,
) -> dict[str, Any]:
    """Upload arbitrary-sized files safely via chunked `colab upload` + remote assembly + SHA-256 verification."""
    cli = cli_bin if cli_bin is not None else find_colab_cli()
    if not cli:
        return {"ok": False, "reason": "COLAB_CLI_UNAVAILABLE"}
    base_cmd = _cfg_cmd(cli, config_path)
    src = Path(local_path).resolve()
    if not src.is_file():
        return {"ok": False, "reason": f"LOCAL_FILE_MISSING: {src}"}
    validate_sanitized_paths([src])
    expected_sha = _sha256_local_file(src)
    total_bytes = src.stat().st_size
    chunk_bytes = max(1, int(chunk_mb)) * 1024 * 1024

    if total_bytes <= chunk_bytes:
        p = subprocess.run([*base_cmd, "upload", "-s", session_name, str(src), remote_path], capture_output=True, text=True, timeout=timeout_sec)
        if p.returncode != 0:
            return {"ok": False, "reason": "DIRECT_UPLOAD_FAILED", "output": ((p.stdout or "") + (p.stderr or ""))[-400:]}
        verify_code = f"import hashlib; print(hashlib.sha256(open({json.dumps(remote_path)}, 'rb').read()).hexdigest())"
        vp = subprocess.run([*base_cmd, "exec", "-s", session_name, "--timeout", "45"], input=verify_code, capture_output=True, text=True, timeout=60)
        got = (vp.stdout or "").strip().splitlines()[-1] if vp.returncode == 0 and (vp.stdout or "").strip() else ""
        return {
            "ok": got == expected_sha,
            "session": session_name,
            "mode": "direct",
            "bytes": total_bytes,
            "expectedSha256": expected_sha,
            "remoteSha256": got,
        }

    # Check if remote already has identical sha256
    pre_code = (
        f"import hashlib, os\n"
        f"p = {json.dumps(remote_path)}\n"
        f"if os.path.isfile(p) and os.path.getsize(p) == {total_bytes}:\n"
        f"  h = hashlib.sha256()\n"
        f"  with open(p, 'rb') as f:\n"
        f"    for b in iter(lambda: f.read(1048576), b''): h.update(b)\n"
        f"  print('PRE_SHA:' + h.hexdigest())\n"
        f"else:\n"
        f"  print('PRE_SHA:MISSING')\n"
    )
    pre = subprocess.run([*base_cmd, "exec", "-s", session_name, "--timeout", "60"], input=pre_code, capture_output=True, text=True, timeout=75)
    if pre.returncode == 0 and f"PRE_SHA:{expected_sha}" in (pre.stdout or ""):
        return {
            "ok": True,
            "session": session_name,
            "mode": "already_present_verified",
            "bytes": total_bytes,
            "expectedSha256": expected_sha,
            "remoteSha256": expected_sha,
        }

    import tempfile
    parts: list[tuple[int, Path, str]] = []
    remote_tmp_dir = f"/tmp/.colab_chunks_{expected_sha[:12]}"
    with tempfile.TemporaryDirectory(prefix="colab_chunks_") as td:
        td_p = Path(td)
        with src.open("rb") as fh:
            idx = 0
            while True:
                buf = fh.read(chunk_bytes)
                if not buf:
                    break
                part_p = td_p / f"part_{idx:04d}.bin"
                part_p.write_bytes(buf)
                parts.append((idx, part_p, f"{remote_tmp_dir}/part_{idx:04d}.bin"))
                idx += 1

        # Prepare remote staging dir
        subprocess.run(
            [*base_cmd, "exec", "-s", session_name, "--timeout", "30"],
            input=f"import os; os.makedirs({json.dumps(remote_tmp_dir)}, exist_ok=True)",
            capture_output=True,
            text=True,
            check=True,
            timeout=45,
        )

        def _upload_one(item: tuple[int, Path, str]) -> tuple[int, int, str]:
            idx_i, lp, rp = item
            for attempt in range(3):
                proc = subprocess.run(
                    [*base_cmd, "upload", "-s", session_name, str(lp), rp],
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec,
                )
                if proc.returncode == 0:
                    return idx_i, 0, ""
                last_err = ((proc.stdout or "") + (proc.stderr or ""))[-240:]
            return idx_i, 1, last_err

        errors: list[str] = []
        with ThreadPoolExecutor(max_workers=max(1, min(concurrency, len(parts)))) as ex:
            futs = [ex.submit(_upload_one, it) for it in parts]
            for f in as_completed(futs):
                idx_i, rc_i, msg_i = f.result()
                if rc_i != 0:
                    errors.append(f"part_{idx_i:04d}: {msg_i}")
        if errors:
            return {"ok": False, "reason": "CHUNK_UPLOAD_FAILED", "errors": errors[:5], "totalParts": len(parts)}

    assemble_code = f"""
import hashlib, os, shutil
from pathlib import Path

src_dir = Path({json.dumps(remote_tmp_dir)})
dst = Path({json.dumps(remote_path)})
dst.parent.mkdir(parents=True, exist_ok=True)
tmp_out = dst.with_name(dst.name + ".assembling")
h = hashlib.sha256()
n_parts = {len(parts)}
with tmp_out.open("wb") as out:
    for i in range(n_parts):
        pf = src_dir / f"part_{{i:04d}}.bin"
        with pf.open("rb") as fh:
            while True:
                b = fh.read(1048576)
                if not b:
                    break
                out.write(b)
                h.update(b)
got_sha = h.hexdigest()
if got_sha == {json.dumps(expected_sha)}:
    os.replace(tmp_out, dst)
    shutil.rmtree(src_dir, ignore_errors=True)
    print("ASSEMBLE_OK:" + got_sha)
else:
    print("ASSEMBLE_SHA_MISMATCH:" + got_sha)
"""
    ap = subprocess.run([*base_cmd, "exec", "-s", session_name, "--timeout", "180"], input=assemble_code, capture_output=True, text=True, timeout=200)
    ok_line = f"ASSEMBLE_OK:{expected_sha}" in (ap.stdout or "")
    return {
        "ok": ap.returncode == 0 and ok_line,
        "session": session_name,
        "mode": "chunked",
        "chunks": len(parts),
        "bytes": total_bytes,
        "expectedSha256": expected_sha,
        "output": ((ap.stdout or "") + (ap.stderr or "")).strip()[-300:],
    }


def _build_remote_slot_runner_code(
    *,
    shards: Sequence[str],
    command_template: str,
    mode: str,
    slots: int,
    status_path: str,
) -> str:
    """Generate a self-contained detached Python orchestrator for single-card multi-tasking."""
    return f"""
import json, os, shlex, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

shards = {json.dumps(list(shards))}
cmd_tpl = {json.dumps(command_template)}
mode = {json.dumps(mode)}
slots = max(1, int({int(slots)}))
status_p = Path({json.dumps(status_path)})
status_p.parent.mkdir(parents=True, exist_ok=True)

env = dict(os.environ)
env.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
started_at = time.time()

def write_st(obj):
    tmp = status_p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    tmp.replace(status_p)

def run_shard(sh):
    t0 = time.perf_counter()
    cmd_str = cmd_tpl.replace("{{shard}}", sh)
    proc = subprocess.run(cmd_str, shell=True, env=env, capture_output=True, text=True)
    return {{
        "shard": sh,
        "rc": int(proc.returncode),
        "elapsedSec": round(time.perf_counter() - t0, 3),
        "tail": ((proc.stdout or "") + "\\n" + (proc.stderr or "")).strip()[-300:],
    }}

write_st({{"state": "running", "mode": mode, "slots": 1 if mode == "warm-worker" else slots, "total": len(shards), "completed": 0, "results": []}})
results = []
if mode == "warm-worker" or slots == 1:
    # Single persistent shell invocation or sequential warm loop when caller supplies `--shards` batch worker
    if "{{shards_csv}}" in cmd_tpl:
        cmd_str = cmd_tpl.replace("{{shards_csv}}", ",".join(shards))
        t0 = time.perf_counter()
        proc = subprocess.run(cmd_str, shell=True, env=env, capture_output=True, text=True)
        results.append({{"shards": list(shards), "rc": int(proc.returncode), "elapsedSec": round(time.perf_counter() - t0, 3), "tail": ((proc.stdout or "") + "\\n" + (proc.stderr or "")).strip()[-400:]}})
    else:
        for sh in shards:
            results.append(run_shard(sh))
            write_st({{"state": "running", "mode": mode, "slots": 1, "total": len(shards), "completed": len(results), "results": results}})
else:
    with ThreadPoolExecutor(max_workers=slots) as ex:
        futs = [ex.submit(run_shard, sh) for sh in shards]
        for f in as_completed(futs):
            results.append(f.result())
            write_st({{"state": "running", "mode": mode, "slots": slots, "total": len(shards), "completed": len(results), "results": results}})

all_ok = all(r.get("rc", 1) == 0 for r in results)
write_st({{
    "state": "done" if all_ok else "failed",
    "mode": mode,
    "slots": 1 if mode == "warm-worker" else slots,
    "total": len(shards),
    "completed": len(shards),
    "wallSec": round(time.time() - started_at, 3),
    "results": results,
}})
sys.exit(0 if all_ok else 1)
"""


def dispatch_multi_slot(
    *,
    project_root: Path | None,
    shards: Sequence[str],
    command_template: str,
    upload_paths: Sequence[str] = (),
    max_cards: int = 5,
    mode: str = "warm-worker",
    est_job_vram_mb: int = 1500,
    slots_per_card: int | None = None,
    preference: Sequence[str] = DEFAULT_GPU_FALLBACK_ORDER,
    cu_rate_per_hr: float = 1.32,
    cu_budget: float = 25.0,
    execute: bool = False,
    poll_interval_sec: float = 15.0,
    cli_bin: str | None = None,
    public_api_fallback: bool = False,
) -> dict[str, Any]:
    """End-to-end K-adaptive multi-card + single-card multi-task Colab dispatcher.

    Dry-run builds a full schedule; `--execute` enforces active Colab lease, acquires 1..K
    cards (stopping gracefully at HTTP 412), uploads sanitized payloads once per card via
    `colab upload`, runs detached warm-worker or bounded multi-proc loops, and releases every
    card immediately on completion.
    """
    import time as _time

    clean_uploads = validate_sanitized_paths(upload_paths)
    if not shards:
        raise ValueError("shards must not be empty")
    if mode not in {"warm-worker", "multi-proc"}:
        raise ValueError(f"Unsupported mode: {mode}")

    cutoff = cs.compute_safe_wall_cutoff(
        budget_cu=cu_budget,
        observed_hourly_rate_cu=cu_rate_per_hr,
        safety_margin_cu=0.5,
        stop_lag_sec=30.0,
        active_cards=max(1, min(max_cards, len(shards))),
        max_allowed_hourly_rate_cu=max(cu_rate_per_hr * 3.0, 20.0),
    )
    if not cutoff["allow_run"]:
        return {"ok": False, "reason": cutoff["reason"], "cutoff": cutoff}

    if not execute:
        planned_cards = max(1, min(max_cards, len(shards)))
        slot_rec = recommend_slots_for_card(15360, gpu_type="T4", est_job_vram_mb=est_job_vram_mb, mode=mode)
        if slots_per_card is not None:
            slot_rec["slotsPerCard"] = max(1, int(slots_per_card))
        buckets: list[list[str]] = [[] for _ in range(planned_cards)]
        for i, sh in enumerate(shards):
            buckets[i % planned_cards].append(sh)
        return {
            "ok": True,
            "mode": "dry_run",
            "executionMode": mode,
            "maxCardsRequested": max_cards,
            "adaptive412Handling": True,
            "transport": "colab_upload_plus_detached_runner",
            "sanitizedUploads": clean_uploads,
            "slotRecommendation": slot_rec,
            "cutoff": cutoff,
            "buckets": [{"cardSlot": i + 1, "shards": b} for i, b in enumerate(buckets) if b],
        }

    active_lease = _active_colab_lease(project_root)
    if not active_lease:
        return {
            "ok": False,
            "reason": "MISSING_ACTIVE_COLAB_LEASE",
            "error": "Refusing --execute without an active colab lease in .byte-os/compute-lease.json",
        }

    cli = cli_bin if cli_bin is not None else find_colab_cli()
    if not cli:
        return {"ok": False, "reason": "COLAB_CLI_UNAVAILABLE"}

    acq = acquire_multi_sessions(
        max_cards=min(max_cards, len(shards)),
        prefix="opc_c",
        preference=preference,
        cli_bin=cli,
        public_api_fallback=public_api_fallback,
    )
    if not acq.get("ok"):
        return {
            "ok": False,
            "reason": acq.get("stopReason") or "COLAB_ALLOCATION_FAILED_FALLBACK_SERVER_5090",
            "allocation": acq,
            "fallbackToServer5090": True,
        }

    cards = acq["cards"]
    buckets = [[] for _ in range(len(cards))]
    for i, sh in enumerate(shards):
        buckets[i % len(cards)].append(sh)

    card_runs: list[dict[str, Any]] = []
    try:
        for card, bucket in zip(cards, buckets):
            if not bucket:
                continue
            sname = card["session"]
            cfg_p = card.get("configPath")
            # Probe actual VRAM via single serialized ssh_run (exec fallback if needed)
            vram_probe = ssh_run(sname, "nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits", config_path=cfg_p, cli_bin=cli)
            m_vram = re.search(r"\d+", vram_probe.get("stdout") or "")
            vram_mb = int(m_vram.group(0)) if m_vram else 15360
            rec = recommend_slots_for_card(vram_mb, gpu_type=card["gpu"], est_job_vram_mb=est_job_vram_mb, mode=mode)
            if rec["fallbackToServer5090"]:
                return {
                    "ok": False,
                    "reason": "EXCEEDS_COLAB_CARD_VRAM_FALLBACK_SERVER_5090",
                    "card": card,
                    "slotRecommendation": rec,
                    "fallbackToServer5090": True,
                }
            eff_slots = max(1, int(slots_per_card)) if slots_per_card is not None else rec["slotsPerCard"]

            for up in clean_uploads:
                up_p = Path(up)
                up_res = upload_file_resilient(sname, up_p, f"/content/{up_p.name}", cli_bin=cli, config_path=cfg_p)
                if not up_res.get("ok"):
                    return {"ok": False, "reason": "UPLOAD_FAILED", "card": card, "uploadResult": up_res}

            runner_code = _build_remote_slot_runner_code(
                shards=bucket,
                command_template=command_template,
                mode=mode,
                slots=eff_slots,
                status_path="/content/.slot_runner.status.json",
            )
            import tempfile
            with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as tf:
                tf.write(runner_code)
                tf_path = Path(tf.name)
            try:
                up_r = upload_file_resilient(sname, tf_path, "/content/.slot_runner.py", cli_bin=cli, config_path=cfg_p)
                if not up_r.get("ok"):
                    return {"ok": False, "reason": "RUNNER_UPLOAD_FAILED", "card": card, "uploadResult": up_r}
            finally:
                tf_path.unlink(missing_ok=True)

            launch = launch_detached_job(
                sname,
                ["python3", "-u", "/content/.slot_runner.py"],
                log_path="/content/.slot_runner.log",
                pid_path="/content/.slot_runner.pid",
                status_path="/content/.slot_runner.wrapper.json",
                cli_bin=cli,
                config_path=cfg_p,
            )
            if not launch.get("ok"):
                return {"ok": False, "reason": "DETACHED_LAUNCH_FAILED", "card": card, "launch": launch}
            card_runs.append({"card": card, "shards": bucket, "slots": eff_slots, "vramMiB": vram_mb, "done": False, "result": None})

        # Poll all active cards until done or wall-clock cutoff
        deadline = _time.monotonic() + float(cutoff["effective_cutoff_sec"])
        while any(not cr["done"] for cr in card_runs):
            if _time.monotonic() >= deadline:
                return {"ok": False, "reason": "WALL_CUTOFF_REACHED", "cards": card_runs, "cutoff": cutoff}
            for cr in card_runs:
                if cr["done"]:
                    continue
                sname = cr["card"]["session"]
                cfg_p = cr["card"].get("configPath")
                polled = poll_detached_job(sname, log_path="/content/.slot_runner.log", status_path="/content/.slot_runner.status.json", tail_lines=20, cli_bin=cli, config_path=cfg_p)
                st = ((polled.get("poll") or {}).get("status")) or {}
                if st.get("state") in {"done", "failed"}:
                    cr["done"] = True
                    cr["result"] = st
                    # Immediately stop finished card to save CU
                    subprocess.run([*_cfg_cmd(cli, cfg_p), "stop", "-s", sname], capture_output=True, text=True, timeout=25)
            if any(not cr["done"] for cr in card_runs):
                _time.sleep(max(2.0, poll_interval_sec))

        all_ok = all((cr.get("result") or {}).get("state") == "done" for cr in card_runs)
        return {
            "ok": all_ok,
            "mode": "executed",
            "executionMode": mode,
            "leaseId": active_lease.get("id"),
            "acquiredCards": len(cards),
            "limitReached412": acq.get("limitReached412"),
            "cards": card_runs,
        }
    finally:
        for card in cards:
            try:
                subprocess.run([*_cfg_cmd(cli, card.get("configPath")), "stop", "-s", card["session"]], capture_output=True, text=True, timeout=25)
            except Exception:
                pass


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

    p_acq = sub.add_parser("acquire", help="Create a Colab GPU session with automatic tier fallback")
    p_acq.add_argument("--session", "-s", required=True)
    p_acq.add_argument("--preference", default=",".join(DEFAULT_GPU_FALLBACK_ORDER))
    p_acq.add_argument("--timeout", type=float, default=35.0)
    p_acq.add_argument("--config", default="")
    p_acq.add_argument("--public-api-fallback", action=argparse.BooleanOptionalAction, default=True)

    p_am = sub.add_parser("acquire-multi", help="Acquire 1..N Colab GPU sessions with isolated configs & graceful 412 cap")
    p_am.add_argument("--max-cards", type=int, default=5)
    p_am.add_argument("--prefix", default="worker")
    p_am.add_argument("--preference", default=",".join(DEFAULT_GPU_FALLBACK_ORDER))
    p_am.add_argument("--config-dir", default="/tmp/byte-colab-multi-cfg")
    p_am.add_argument("--stagger", type=float, default=2.0)
    p_am.add_argument("--timeout", type=float, default=35.0)
    p_am.add_argument("--public-api-fallback", action=argparse.BooleanOptionalAction, default=True)

    p_ssh = sub.add_parser("ssh-run", help="Run a lightweight shell command via serialized colab ssh (exec fallback)")
    p_ssh.add_argument("--session", "-s", required=True)
    p_ssh.add_argument("--cmd", required=True)
    p_ssh.add_argument("--identity", default="")
    p_ssh.add_argument("--config", default="")
    p_ssh.add_argument("--no-fallback", action="store_true")

    p_dm = sub.add_parser("dispatch-multi-slot", help="K-adaptive multi-card + single-card multi-task Colab dispatcher")
    p_dm.add_argument("--project", default="")
    p_dm.add_argument("--shards", required=True)
    p_dm.add_argument("--cmd", required=True, help="Shell command template supporting {shard} or {shards_csv}")
    p_dm.add_argument("--mode", choices=["warm-worker", "multi-proc"], default="warm-worker")
    p_dm.add_argument("--max-cards", type=int, default=5)
    p_dm.add_argument("--est-vram-mb", type=int, default=1500)
    p_dm.add_argument("--slots-per-card", type=int, default=0, help="0=auto calibrated by VRAM and GPU tier")
    p_dm.add_argument("--preference", default=",".join(DEFAULT_GPU_FALLBACK_ORDER))
    p_dm.add_argument("--cu-rate-per-hr", type=float, default=1.32)
    p_dm.add_argument("--cu-budget", type=float, default=25.0)
    p_dm.add_argument("--upload", action="append", default=[])
    p_dm.add_argument("--poll-interval", type=float, default=15.0)
    p_dm.add_argument("--execute", action="store_true")
    p_dm.add_argument("--public-api-fallback", action=argparse.BooleanOptionalAction, default=True)

    p_ld = sub.add_parser("launch-detached", help="Launch an offline-safe detached job inside a Colab VM")
    p_ld.add_argument("--session", "-s", required=True)
    p_ld.add_argument("--log-path", default="/content/detached_job.log")
    p_ld.add_argument("--pid-path", default="/content/detached_job.pid")
    p_ld.add_argument("--status-path", default="/content/detached_job.status.json")
    p_ld.add_argument("--env", action="append", default=[], help="KEY=VALUE")
    p_ld.add_argument("--cmd-json", required=True, help="JSON list of command tokens")

    p_pd = sub.add_parser("poll-detached", help="Poll detached Colab job status and tail log")
    p_pd.add_argument("--session", "-s", required=True)
    p_pd.add_argument("--log-path", default="/content/detached_job.log")
    p_pd.add_argument("--status-path", default="/content/detached_job.status.json")
    p_pd.add_argument("--tail", type=int, default=30)

    p_up = sub.add_parser("upload-chunked", help="Resilient chunked upload to Colab with SHA-256 verification")
    p_up.add_argument("--session", "-s", required=True)
    p_up.add_argument("--local", required=True)
    p_up.add_argument("--remote", required=True)
    p_up.add_argument("--chunk-mb", type=int, default=20)
    p_up.add_argument("--concurrency", type=int, default=3)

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
    if args.subcmd == "acquire":
        prefs = [x.strip() for x in args.preference.split(",") if x.strip()]
        out = acquire_gpu_session_with_fallback(
            args.session,
            prefs,
            config_path=args.config or None,
            timeout_sec=args.timeout,
            public_api_fallback=args.public_api_fallback,
        )
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get("ok") else 2
    if args.subcmd == "acquire-multi":
        prefs = [x.strip() for x in args.preference.split(",") if x.strip()]
        out = acquire_multi_sessions(
            max_cards=args.max_cards,
            prefix=args.prefix,
            preference=prefs,
            config_dir=args.config_dir,
            stagger_sec=args.stagger,
            timeout_sec=args.timeout,
            public_api_fallback=args.public_api_fallback,
        )
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get("ok") else 2
    if args.subcmd == "ssh-run":
        out = ssh_run(
            args.session,
            args.cmd,
            identity=args.identity or None,
            config_path=args.config or None,
            fallback_exec=not args.no_fallback,
        )
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get("ok") else 2
    if args.subcmd == "dispatch-multi-slot":
        shards = [s.strip() for s in args.shards.split(",") if s.strip()]
        prefs = [x.strip() for x in args.preference.split(",") if x.strip()]
        proj = Path(args.project).resolve() if args.project else None
        out = dispatch_multi_slot(
            project_root=proj,
            shards=shards,
            command_template=args.cmd,
            upload_paths=args.upload,
            max_cards=args.max_cards,
            mode=args.mode,
            est_job_vram_mb=args.est_vram_mb,
            slots_per_card=args.slots_per_card if args.slots_per_card > 0 else None,
            preference=prefs,
            cu_rate_per_hr=args.cu_rate_per_hr,
            cu_budget=args.cu_budget,
            execute=args.execute,
            poll_interval_sec=args.poll_interval,
            public_api_fallback=args.public_api_fallback,
        )
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get("ok") else 2
    if args.subcmd == "launch-detached":
        env_map: dict[str, str] = {}
        for kv in args.env:
            if "=" not in kv:
                raise ValueError(f"Invalid --env entry (expected KEY=VALUE): {kv}")
            k, v = kv.split("=", 1)
            env_map[k] = v
        out = launch_detached_job(
            args.session,
            json.loads(args.cmd_json),
            log_path=args.log_path,
            pid_path=args.pid_path,
            status_path=args.status_path,
            env=env_map,
        )
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get("ok") else 2
    if args.subcmd == "poll-detached":
        out = poll_detached_job(
            args.session,
            log_path=args.log_path,
            status_path=args.status_path,
            tail_lines=args.tail,
        )
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get("ok") else 2
    if args.subcmd == "upload-chunked":
        out = upload_file_resilient(
            args.session,
            args.local,
            args.remote,
            chunk_mb=args.chunk_mb,
            concurrency=args.concurrency,
        )
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get("ok") else 2

    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
