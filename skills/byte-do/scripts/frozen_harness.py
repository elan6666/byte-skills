#!/usr/bin/env python3
"""Reusable stdlib primitives for frozen custody, two-phase blind audit, and
SSH-resilient process-group supervision across Byte research projects.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence


def canonical_bytes(obj: Any) -> bytes:
    """Deterministic UTF-8 canonical JSON bytes rejecting NaN/Infinity."""
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        ensure_ascii=False,
    ).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    p = Path(path)
    if not p.is_file() or p.resolve() != p:
        raise ValueError(f"untrusted or non-canonical file path: {p}")
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_frozen_json(path: Path, payload: Any) -> str:
    """Atomically write canonical JSON with O_EXCL and freeze permissions to 0400."""
    p = Path(path)
    if p.is_symlink():
        raise ValueError(f"refusing symlink target: {p}")
    p.parent.mkdir(parents=True, exist_ok=True)
    raw = canonical_bytes(payload) + b"\n"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(str(p), flags, 0o400)
    try:
        os.write(fd, raw)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(p, 0o400)
    return sha256_bytes(raw)


def read_frozen_json(path: Path, expected_sha: str) -> Any:
    """Read a 0400 frozen JSON file only if mode, path resolution, and SHA match."""
    p = Path(path)
    if p.is_symlink() or not p.is_file() or p.resolve() != p:
        raise ValueError(f"untrusted frozen file: {p}")
    mode = p.stat().st_mode & 0o777
    if mode != 0o400:
        raise ValueError(f"expected mode 0400, got {oct(mode)} for {p}")
    raw = p.read_bytes()
    actual = sha256_bytes(raw)
    if actual != expected_sha:
        raise ValueError(f"frozen sha mismatch for {p}: {actual} != {expected_sha}")
    return json.loads(raw.decode("utf-8"))


def validate_strict_schema(
    record: Any,
    required_types: Mapping[str, type | tuple[type, ...]],
    *,
    finite_numbers: Iterable[str] = (),
    non_empty_strings: Iterable[str] = (),
    required_keys_in_nested: Mapping[str, Iterable[str]] | None = None,
) -> None:
    """Fail-closed type & domain validator blocking None coercion and stringified bools."""
    if type(record) is not dict:
        raise ValueError(f"record must be dict, got {type(record).__name__}")
    for key, expected in required_types.items():
        if key not in record:
            raise ValueError(f"missing required key: {key}")
        val = record[key]
        if val is None:
            raise ValueError(f"key {key} must not be None")
        # Prevent bool passing as int in Python (isinstance(True, int) is True)
        if expected is int and type(val) is bool:
            raise ValueError(f"key {key} must be int, not bool")
        if expected is float and type(val) is bool:
            raise ValueError(f"key {key} must be float, not bool")
        if isinstance(expected, tuple) and (int in expected or float in expected) and bool not in expected and type(val) is bool:
            raise ValueError(f"key {key} must be numeric, not bool")
        if not isinstance(val, expected):
            raise ValueError(f"key {key} has invalid type {type(val).__name__}")
    for key in finite_numbers:
        val = record.get(key)
        if type(val) is bool or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
            raise ValueError(f"key {key} must be finite number, got {val!r}")
    for key in non_empty_strings:
        val = record.get(key)
        if type(val) is not str or not val.strip() or val.strip().lower() in ("none", "null", "nan"):
            raise ValueError(f"key {key} must be non-empty non-null string, got {val!r}")
    if required_keys_in_nested:
        for parent, nested_keys in required_keys_in_nested.items():
            sub = record.get(parent)
            if type(sub) is not dict:
                raise ValueError(f"nested mapping {parent} must be dict")
            missing = [k for k in nested_keys if k not in sub]
            if missing:
                raise ValueError(f"nested mapping {parent} missing required keys: {missing}")


def two_phase_blind_verify_then_score(
    slot_artifacts: Mapping[str, Mapping[str, Any]],
    expected_slots: Sequence[str],
    blind_verify_slot: Callable[[str, Mapping[str, Any]], str],
    read_label_for_slot: Callable[[str], Any],
    score_all: Callable[[Mapping[str, Mapping[str, Any]], Mapping[str, Any]], Any],
) -> dict[str, Any]:
    """Guarantee ZERO label reads unless all expected slots pass blind verification
    with mutually distinct internal identities.

    blind_verify_slot(slot_id, artifact) -> returns canonical internal identity string,
    or raises ValueError on any mismatch.
    """
    expected_list = list(expected_slots)
    if len(expected_list) != len(set(expected_list)):
        raise ValueError("expected_slots contains duplicates")
    if set(slot_artifacts.keys()) != set(expected_list):
        return {
            "accepted": False,
            "reason": "SLOT_SET_MISMATCH",
            "label_reads": 0,
            "verified_slots": 0,
        }

    seen_identities: set[str] = set()
    verified: dict[str, str] = {}
    for slot_id in expected_list:
        art = slot_artifacts[slot_id]
        try:
            identity = blind_verify_slot(slot_id, art)
        except Exception as exc:
            return {
                "accepted": False,
                "reason": f"BLIND_VERIFY_FAILED:{slot_id}:{exc}",
                "label_reads": 0,
                "verified_slots": len(verified),
            }
        if not isinstance(identity, str) or not identity:
            return {
                "accepted": False,
                "reason": f"EMPTY_IDENTITY:{slot_id}",
                "label_reads": 0,
                "verified_slots": len(verified),
            }
        if identity != slot_id:
            return {
                "accepted": False,
                "reason": f"SLOT_IDENTITY_MISMATCH:{slot_id}!={identity}",
                "label_reads": 0,
                "verified_slots": len(verified),
            }
        if identity in seen_identities:
            return {
                "accepted": False,
                "reason": f"DUPLICATE_IDENTITY:{identity}",
                "label_reads": 0,
                "verified_slots": len(verified),
            }
        seen_identities.add(identity)
        verified[slot_id] = identity

    # Phase 2: only now are ground-truth labels read.
    labels: dict[str, Any] = {}
    label_reads = 0
    for slot_id in expected_list:
        labels[slot_id] = read_label_for_slot(slot_id)
        label_reads += 1
    result = score_all(slot_artifacts, labels)
    return {
        "accepted": True,
        "reason": "OK",
        "label_reads": label_reads,
        "verified_slots": len(verified),
        "result": result,
    }


def _open_exclusive_log(path: Path) -> int:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    return os.open(str(p), flags, 0o400)


def _kill_process_group(proc: subprocess.Popen[bytes], term_grace_sec: float = 2.0) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except PermissionError:
        try:
            proc.terminate()
        except ProcessLookupError:
            return
    deadline = time.monotonic() + max(0.2, term_grace_sec)
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return
        time.sleep(0.05)
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except PermissionError:
        try:
            proc.kill()
        except ProcessLookupError:
            return


def watch_process_group(
    cmd: Sequence[str],
    *,
    cwd: Path,
    run_dir: Path,
    wall_stop_sec: float,
    hard_cleanup_sec: float,
    term_grace_sec: float = 2.0,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Run cmd in an isolated session with exclusive 0400 host-local logs,
    pre-accounted termination grace before hard_cleanup_sec, and first-error persistence.
    """
    if hard_cleanup_sec <= wall_stop_sec:
        raise ValueError("hard_cleanup_sec must strictly exceed wall_stop_sec")
    effective_stop = min(wall_stop_sec, hard_cleanup_sec - term_grace_sec - 0.5)
    if effective_stop <= 0:
        raise ValueError("effective_stop must be positive after reserving term_grace_sec")

    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    stdout_path = run_dir / "supervisor.stdout"
    stderr_path = run_dir / "supervisor.stderr"
    error_path = run_dir / "first_error.json"

    out_fd = _open_exclusive_log(stdout_path)
    err_fd = _open_exclusive_log(stderr_path)
    t0 = time.monotonic()
    timed_out = False
    first_error: dict[str, Any] | None = None
    returncode = -1
    proc: subprocess.Popen[bytes] | None = None

    try:
        proc = subprocess.Popen(
            list(cmd),
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=out_fd,
            stderr=err_fd,
            start_new_session=True,
            env=dict(env) if env is not None else None,
        )
        os.close(out_fd)
        os.close(err_fd)
        out_fd = err_fd = -1

        try:
            returncode = proc.wait(timeout=effective_stop)
        except subprocess.TimeoutExpired:
            timed_out = True
            first_error = {
                "stage": "watch_process_group",
                "error_type": "TimeoutExpired",
                "elapsed_s": round(time.monotonic() - t0, 4),
            }
            if not error_path.exists():
                write_frozen_json(error_path, first_error)
            _kill_process_group(proc, term_grace_sec=term_grace_sec)
            try:
                returncode = proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                returncode = -9
    except BaseException as exc:
        first_error = {
            "stage": "watch_process_group",
            "error_type": type(exc).__name__,
            "message": str(exc)[:300],
            "elapsed_s": round(time.monotonic() - t0, 4),
        }
        try:
            if not error_path.exists():
                write_frozen_json(error_path, first_error)
        except OSError:
            pass
        if proc is not None:
            _kill_process_group(proc, term_grace_sec=term_grace_sec)
        raise
    finally:
        for fd in (out_fd, err_fd):
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass

    elapsed = time.monotonic() - t0
    group_gone = True
    if proc is not None:
        if proc.poll() is None:
            group_gone = False
        else:
            try:
                os.killpg(proc.pid, 0)
                group_gone = False
            except (ProcessLookupError, PermissionError):
                group_gone = True

    commit_ok = (returncode == 0) and (not timed_out) and group_gone and (elapsed < hard_cleanup_sec)
    summary = {
        "pid": proc.pid if proc else None,
        "returncode": returncode,
        "timed_out": timed_out,
        "group_gone": group_gone,
        "elapsed_s": round(elapsed, 4),
        "wall_stop_sec": wall_stop_sec,
        "hard_cleanup_sec": hard_cleanup_sec,
        "commit_ok": commit_ok,
        "status": "SEALED_OK" if commit_ok else "STOP_NO_RETRY",
        "stdout_log": str(stdout_path),
        "stderr_log": str(stderr_path),
        "first_error": first_error,
    }
    write_frozen_json(run_dir / "guardian_summary.json", summary)
    return summary


def assert_normal_and_optimize_parity(
    script_path: Path,
    args: Sequence[str] = (),
    *,
    cwd: Path | None = None,
    timeout_sec: float = 60.0,
) -> dict[str, Any]:
    """Run script_path under `python3 -B` and `python3 -OB` and verify byte-exact stdout."""
    base_args = [str(Path(script_path)), *list(args)]
    r_norm = subprocess.run(
        [sys.executable, "-B", *base_args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        timeout=timeout_sec,
    )
    r_opt = subprocess.run(
        [sys.executable, "-OB", *base_args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        timeout=timeout_sec,
    )
    parity = (
        r_norm.returncode == 0
        and r_opt.returncode == 0
        and r_norm.stdout == r_opt.stdout
    )
    return {
        "parity": parity,
        "normal_rc": r_norm.returncode,
        "optimize_rc": r_opt.returncode,
        "normal_sha256": sha256_bytes(r_norm.stdout),
        "optimize_sha256": sha256_bytes(r_opt.stdout),
    }


def assert_ordered_key_binding(
    expected_keys: Sequence[str],
    observed_keys: Sequence[str],
    context: str = "",
) -> None:
    """Reject missing, extra, duplicate, or reordered key/row bindings before split or compute."""
    exp = [str(k) for k in expected_keys]
    obs = [str(k) for k in observed_keys]
    prefix = f"[{context}] " if context else ""
    if len(set(exp)) != len(exp):
        raise ValueError(f"{prefix}expected_keys contains duplicates")
    if len(set(obs)) != len(obs):
        raise ValueError(f"{prefix}observed_keys contains duplicates")
    if len(exp) != len(obs):
        raise ValueError(f"{prefix}ordered key count mismatch: expected {len(exp)}, got {len(obs)}")
    for idx, (ek, ok) in enumerate(zip(exp, obs)):
        if ek != ok:
            raise ValueError(f"{prefix}ordered key mismatch at index {idx}: expected {ek!r}, got {ok!r}")


class StepResidualGuard:
    """Monotonic per-step residual tracker that never lets a later 0.0 mask an earlier violation."""

    def __init__(self, max_threshold: float, *, require_finite: bool = True) -> None:
        if not math.isfinite(max_threshold) or max_threshold <= 0.0:
            raise ValueError(f"max_threshold must be positive finite, got {max_threshold}")
        self.max_threshold = float(max_threshold)
        self.require_finite = bool(require_finite)
        self.step_calls = 0
        self.step_max = 0.0
        self.step_failed = False
        self.global_max = 0.0
        self.any_failed = False
        self.first_failure: dict[str, Any] | None = None

    def reset_step(self) -> None:
        self.step_calls = 0
        self.step_max = 0.0
        self.step_failed = False

    def record(self, residual: float, *, step: int | None = None, label: str = "") -> float:
        self.step_calls += 1
        val = float(residual)
        if not math.isfinite(val):
            self.step_failed = True
            self.any_failed = True
            if self.first_failure is None:
                self.first_failure = {"step": step, "label": label, "reason": "NON_FINITE_RESIDUAL", "value": str(residual)}
            if self.require_finite:
                raise ValueError(f"non-finite residual at step={step} ({label}): {residual}")
            return val
        abs_val = abs(val)
        self.step_max = max(self.step_max, abs_val)
        self.global_max = max(self.global_max, abs_val)
        if abs_val > self.max_threshold:
            self.step_failed = True
            self.any_failed = True
            if self.first_failure is None:
                self.first_failure = {
                    "step": step,
                    "label": label,
                    "reason": "RESIDUAL_ABOVE_THRESHOLD",
                    "value": abs_val,
                    "threshold": self.max_threshold,
                }
        return abs_val


class WallClockMarginGuard:
    """Enforce honest early-abort projections and pre-deadline termination margins."""

    def __init__(self, hard_limit_s: float, *, margin_s: float = 15.0) -> None:
        if hard_limit_s <= 0.0 or margin_s < 0.0 or margin_s >= hard_limit_s:
            raise ValueError("invalid hard_limit_s / margin_s")
        self.hard_limit_s = float(hard_limit_s)
        self.margin_s = float(margin_s)
        self.soft_limit_s = self.hard_limit_s - self.margin_s

    def remaining_s(self, elapsed_s: float) -> float:
        return max(0.0, self.soft_limit_s - float(elapsed_s))

    def should_stop(self, elapsed_s: float, *, projected_total_s: float = 0.0) -> bool:
        return float(elapsed_s) >= self.soft_limit_s or float(projected_total_s) > self.soft_limit_s

