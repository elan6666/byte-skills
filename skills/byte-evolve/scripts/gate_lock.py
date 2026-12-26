#!/usr/bin/env python3
"""Preregistered experiment gate lock verifier (anti-metric-drift & anti-vacuous).

Standard-library only. Works for any ML/research/algorithm repository.
Enforces four invariants before an experiment receipt can pass review:
  1. metrics: locked dotted-path values must satisfy original op/threshold.
     If receipt `claimedPassPath` is true while any metric fails -> CLAIMED_PASS_CONFLICT.
  2. parityGroups: compared arms must report equal train/eval sample counts.
  3. requiredPaths: counterexamples, ablations, and baselines must all be disclosed.
  4. positiveControls: negative/poisoned controls must exceed a non-trivial floor
     to prevent vacuously true passes.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

PATH_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
OPS = {"lt", "le", "gt", "ge", "eq"}


def lookup_path(obj: Any, dotted_path: str) -> tuple[bool, Any]:
    if not isinstance(dotted_path, str) or not PATH_RE.match(dotted_path):
        return False, None
    cur = obj
    for part in dotted_path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return False, None
    return True, cur


def _is_real_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _compare(val: float, op: str, threshold: float) -> bool:
    if op == "lt":
        return val < threshold
    if op == "le":
        return val <= threshold
    if op == "gt":
        return val > threshold
    if op == "ge":
        return val >= threshold
    if op == "eq":
        return abs(val - threshold) <= 1e-12
    return False


def _load_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return data


def validate_lock_data(lock: dict[str, Any], lock_path: str) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    if lock.get("schema") != 1:
        findings.append(
            {
                "code": "INVALID_LOCK_SCHEMA",
                "severity": "P0",
                "file": lock_path,
                "message": f"Expected schema=1, got {lock.get('schema')!r}",
            }
        )

    metrics = lock.get("metrics") or []
    parity_groups = lock.get("parityGroups") or []
    required_paths = lock.get("requiredPaths") or []
    positive_controls = lock.get("positiveControls") or []

    for name, val in (
        ("metrics", metrics),
        ("parityGroups", parity_groups),
        ("requiredPaths", required_paths),
        ("positiveControls", positive_controls),
    ):
        if not isinstance(val, list):
            findings.append(
                {
                    "code": "INVALID_LOCK_FIELD",
                    "severity": "P0",
                    "file": lock_path,
                    "message": f"Field '{name}' must be a list",
                }
            )

    total_checks = 0
    if isinstance(metrics, list):
        for m in metrics:
            total_checks += 1
            if (
                not isinstance(m, dict)
                or not m.get("id")
                or not m.get("path")
                or m.get("op") not in OPS
                or not _is_real_number(m.get("threshold"))
            ):
                findings.append(
                    {
                        "code": "INVALID_METRIC_LOCK",
                        "severity": "P0",
                        "file": lock_path,
                        "message": f"Malformed metric entry: {m!r}",
                    }
                )
    if isinstance(parity_groups, list):
        for g in parity_groups:
            total_checks += 1
            paths = g.get("paths") if isinstance(g, dict) else None
            if not isinstance(g, dict) or not g.get("id") or not isinstance(paths, list) or len(paths) < 2:
                findings.append(
                    {
                        "code": "INVALID_PARITY_GROUP",
                        "severity": "P0",
                        "file": lock_path,
                        "message": f"Malformed parityGroup entry (need id + >=2 paths): {g!r}",
                    }
                )
    if isinstance(required_paths, list):
        for r in required_paths:
            total_checks += 1
            if not isinstance(r, str) or not PATH_RE.match(r):
                findings.append(
                    {
                        "code": "INVALID_REQUIRED_PATH",
                        "severity": "P0",
                        "file": lock_path,
                        "message": f"Malformed requiredPath: {r!r}",
                    }
                )
    if isinstance(positive_controls, list):
        for c in positive_controls:
            total_checks += 1
            if (
                not isinstance(c, dict)
                or not c.get("id")
                or not c.get("path")
                or c.get("op") not in OPS
                or not _is_real_number(c.get("threshold"))
            ):
                findings.append(
                    {
                        "code": "INVALID_CONTROL_LOCK",
                        "severity": "P0",
                        "file": lock_path,
                        "message": f"Malformed positiveControl entry: {c!r}",
                    }
                )

    if total_checks == 0:
        findings.append(
            {
                "code": "VACUOUS_LOCK",
                "severity": "P0",
                "file": lock_path,
                "message": "Gate lock defines 0 checks (vacuously true). Add metrics, parityGroups, requiredPaths, or positiveControls.",
            }
        )

    p0_count = sum(1 for f in findings if f["severity"] == "P0")
    return {
        "ok": p0_count == 0,
        "schema": 1,
        "lockId": str(lock.get("id", Path(lock_path).stem)),
        "lockFile": lock_path,
        "totalChecks": total_checks,
        "p0Count": p0_count,
        "findings": findings,
    }


def validate_lock_file(lock_path: Path) -> dict[str, Any]:
    try:
        lock = _load_json(lock_path)
    except Exception as exc:
        return {
            "ok": False,
            "schema": 1,
            "lockId": lock_path.stem,
            "lockFile": str(lock_path),
            "totalChecks": 0,
            "p0Count": 1,
            "findings": [
                {
                    "code": "INVALID_LOCK_JSON",
                    "severity": "P0",
                    "file": str(lock_path),
                    "message": str(exc),
                }
            ],
        }
    return validate_lock_data(lock, str(lock_path))


def verify_receipt(lock_path: Path, receipt_path: Path) -> dict[str, Any]:
    lv = validate_lock_file(lock_path)
    if not lv["ok"]:
        return lv

    lock = _load_json(lock_path)
    receipt = _load_json(receipt_path)
    findings: list[dict[str, Any]] = []
    metric_results: list[dict[str, Any]] = []
    parity_results: list[dict[str, Any]] = []
    control_results: list[dict[str, Any]] = []
    failed_metrics = 0

    for m in lock.get("metrics") or []:
        mid, path, op, thr = m["id"], m["path"], m["op"], float(m["threshold"])
        found, val = lookup_path(receipt, path)
        if not found or not _is_real_number(val):
            failed_metrics += 1
            metric_results.append({"id": mid, "path": path, "ok": False, "actual": val, "op": op, "threshold": thr})
            findings.append(
                {
                    "code": "MISSING_OR_INVALID_METRIC",
                    "severity": "P0",
                    "checkId": mid,
                    "path": path,
                    "message": f"Locked metric '{mid}' missing or non-numeric at '{path}' (got {val!r}).",
                }
            )
            continue
        ok = _compare(float(val), op, thr)
        if not ok:
            failed_metrics += 1
            findings.append(
                {
                    "code": "METRIC_GATE_FAILED",
                    "severity": "P0",
                    "checkId": mid,
                    "path": path,
                    "message": f"Locked metric '{mid}' failed: {val} is not {op} {thr}.",
                }
            )
        metric_results.append({"id": mid, "path": path, "ok": ok, "actual": val, "op": op, "threshold": thr})

    claimed_pass_path = lock.get("claimedPassPath")
    if isinstance(claimed_pass_path, str) and claimed_pass_path.strip():
        cf, cv = lookup_path(receipt, claimed_pass_path.strip())
        if cf and cv is True and failed_metrics > 0:
            findings.append(
                {
                    "code": "CLAIMED_PASS_CONFLICT",
                    "severity": "P0",
                    "checkId": "claimed_pass",
                    "path": claimed_pass_path.strip(),
                    "message": f"Receipt claims '{claimed_pass_path}=true' while {failed_metrics} locked metric(s) failed.",
                }
            )

    for g in lock.get("parityGroups") or []:
        gid = g["id"]
        values: dict[str, Any] = {}
        missing: list[str] = []
        for p in g["paths"]:
            found, val = lookup_path(receipt, p)
            if not found or val is None:
                missing.append(p)
            else:
                values[p] = val
        if missing:
            parity_results.append({"id": gid, "ok": False, "missing": missing, "values": values})
            findings.append(
                {
                    "code": "MISSING_PARITY_FIELD",
                    "severity": "P0",
                    "checkId": gid,
                    "path": ",".join(missing),
                    "message": f"Parity group '{gid}' missing field(s): {missing}.",
                }
            )
        else:
            distinct = {json.dumps(v, sort_keys=True) for v in values.values()}
            ok = len(distinct) == 1
            parity_results.append({"id": gid, "ok": ok, "missing": [], "values": values})
            if not ok:
                findings.append(
                    {
                        "code": "PARITY_MISMATCH",
                        "severity": "P0",
                        "checkId": gid,
                        "path": ",".join(g["paths"]),
                        "message": f"Parity mismatch in '{gid}': {values}.",
                    }
                )

    missing_required: list[str] = []
    for rp in lock.get("requiredPaths") or []:
        found, val = lookup_path(receipt, rp)
        if not found or val is None:
            missing_required.append(rp)
            findings.append(
                {
                    "code": "MISSING_REQUIRED_DISCLOSURE",
                    "severity": "P0",
                    "checkId": rp,
                    "path": rp,
                    "message": f"Required disclosure path missing: '{rp}'.",
                }
            )

    for c in lock.get("positiveControls") or []:
        cid, path, op, thr = c["id"], c["path"], c["op"], float(c["threshold"])
        found, val = lookup_path(receipt, path)
        if not found or not _is_real_number(val) or not _compare(float(val), op, thr):
            control_results.append({"id": cid, "path": path, "ok": False, "actual": val, "op": op, "threshold": thr})
            findings.append(
                {
                    "code": "VACUOUS_CONTROL_FAILED",
                    "severity": "P0",
                    "checkId": cid,
                    "path": path,
                    "message": f"Positive control '{cid}' failed at '{path}': got {val!r}, expected {op} {thr}.",
                }
            )
        else:
            control_results.append({"id": cid, "path": path, "ok": True, "actual": val, "op": op, "threshold": thr})

    p0_count = sum(1 for f in findings if f["severity"] == "P0")
    return {
        "ok": p0_count == 0,
        "schema": 1,
        "lockId": str(lock.get("id", lock_path.stem)),
        "lockFile": str(lock_path),
        "receiptFile": str(receipt_path),
        "p0Count": p0_count,
        "findingsCount": len(findings),
        "metrics": metric_results,
        "parityGroups": parity_results,
        "missingRequiredPaths": missing_required,
        "positiveControls": control_results,
        "findings": findings,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    pv = sub.add_parser("verify", help="Verify an experiment receipt against a preregistered gate lock.")
    pv.add_argument("--lock", type=Path, required=True)
    pv.add_argument("--receipt", type=Path, required=True)
    pv.add_argument("--json", action="store_true")

    pl = sub.add_parser("validate-lock", help="Validate gate lock schema and reject empty/vacuous locks.")
    pl.add_argument("--lock", type=Path, required=True)
    pl.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "validate-lock":
        res = validate_lock_file(args.lock.resolve())
    else:
        res = verify_receipt(args.lock.resolve(), args.receipt.resolve())
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
