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
    "A100:hm",
    "A100",
    "H100",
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


def parse_gpu_spec(spec: str) -> tuple[str, bool]:
    """Parse specs like 'A100:hm' -> ('A100', True) or 'T4' -> ('T4', False)."""
    raw = spec.strip()
    if ":" in raw:
        gpu, shape = raw.split(":", 1)
        return gpu.strip().upper(), shape.strip().lower() in {"hm", "highmem", "high-mem", "high_mem"}
    return raw.upper(), False


def acquire_gpu_session_with_fallback(
    session_name: str,
    preference: Sequence[str] = DEFAULT_GPU_FALLBACK_ORDER,
    *,
    cli_bin: str | None = None,
    timeout_sec: float = 45.0,
) -> dict[str, Any]:
    """Try `colab new` across GPU tiers in preference order, failing over immediately on 503/errors."""
    cli = cli_bin if cli_bin is not None else find_colab_cli()
    if not cli:
        return {"ok": False, "reason": "COLAB_CLI_UNAVAILABLE", "attempts": []}

    attempts: list[dict[str, Any]] = []
    for raw_spec in preference:
        gpu, high_mem = parse_gpu_spec(raw_spec)
        cmd = [cli, "new", "-s", session_name, "--gpu", gpu]
        if high_mem:
            cmd.append("--high-mem")
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
            rc = proc.returncode
            out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        except subprocess.TimeoutExpired:
            rc = 124
            out = f"TIMEOUT after {timeout_sec}s"
        clean_msg = re.sub(r"\s+", " ", out).strip()[:280]
        attempts.append({"spec": raw_spec, "gpu": gpu, "highMem": high_mem, "returncode": rc, "output": clean_msg})
        if rc == 0:
            return {
                "ok": True,
                "session": session_name,
                "spec": raw_spec,
                "gpu": gpu,
                "highMem": high_mem,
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


def launch_detached_job(
    session_name: str,
    remote_py_cmd: Sequence[str],
    *,
    log_path: str = "/content/detached_job.log",
    pid_path: str = "/content/detached_job.pid",
    status_path: str = "/content/detached_job.status.json",
    env: dict[str, str] | None = None,
    cli_bin: str | None = None,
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
        [cli, "exec", "-s", session_name, "--timeout", str(timeout_sec)],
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
        [cli, "exec", "-s", session_name, "--timeout", str(timeout_sec)],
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
    timeout_sec: float = 120.0,
) -> dict[str, Any]:
    """Upload arbitrary-sized files safely via chunked `colab upload` + remote assembly + SHA-256 verification."""
    cli = cli_bin if cli_bin is not None else find_colab_cli()
    if not cli:
        return {"ok": False, "reason": "COLAB_CLI_UNAVAILABLE"}
    src = Path(local_path).resolve()
    if not src.is_file():
        return {"ok": False, "reason": f"LOCAL_FILE_MISSING: {src}"}
    validate_sanitized_paths([src])
    expected_sha = _sha256_local_file(src)
    total_bytes = src.stat().st_size
    chunk_bytes = max(1, int(chunk_mb)) * 1024 * 1024

    if total_bytes <= chunk_bytes:
        p = subprocess.run([cli, "upload", "-s", session_name, str(src), remote_path], capture_output=True, text=True, timeout=timeout_sec)
        if p.returncode != 0:
            return {"ok": False, "reason": "DIRECT_UPLOAD_FAILED", "output": ((p.stdout or "") + (p.stderr or ""))[-400:]}
        verify_code = f"import hashlib; print(hashlib.sha256(open({json.dumps(remote_path)}, 'rb').read()).hexdigest())"
        vp = subprocess.run([cli, "exec", "-s", session_name, "--timeout", "45"], input=verify_code, capture_output=True, text=True, timeout=60)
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
    pre = subprocess.run([cli, "exec", "-s", session_name, "--timeout", "60"], input=pre_code, capture_output=True, text=True, timeout=75)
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
            [cli, "exec", "-s", session_name, "--timeout", "30"],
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
                    [cli, "upload", "-s", session_name, str(lp), rp],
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
    ap = subprocess.run([cli, "exec", "-s", session_name, "--timeout", "180"], input=assemble_code, capture_output=True, text=True, timeout=200)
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
    p_acq.add_argument("--timeout", type=float, default=45.0)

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
        out = acquire_gpu_session_with_fallback(args.session, prefs, timeout_sec=args.timeout)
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
