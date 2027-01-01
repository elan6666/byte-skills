#!/usr/bin/env python3
"""Local learning receipts. No model, transcript mining, scheduler, or content execution."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
from datetime import datetime, timezone

from audit_docs import atomic_write_json

TOKEN = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}")
STATES = ("review", "pending", "observed", "retired")
HOOK = "byte-evolve:learn"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def enabled(root):
    program = root / ".byte-os/program.json"
    if not program.exists():
        return True
    require(not program.is_symlink() and program.is_file(), "invalid program")
    cfg = json.loads(program.read_text()).get("skillHooks") or {}
    disabled = cfg.get("disabled") or []
    selected = cfg.get("post_task", [])
    if isinstance(selected, str):
        selected = [selected]
    return HOOK not in disabled and (not cfg.get("disableDefault") or HOOK in selected)


def load(root):
    folder = root / ".byte-os"
    require(not folder.is_symlink(), "linked state")
    path = folder / "learning.json"
    if not path.exists() and not path.is_symlink():
        return {"schema": 1, "lessons": {}}
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 4194304, "invalid ledger")
    data = json.loads(path.read_text())
    require(data["schema"] == 1 and isinstance(data["lessons"], dict), "invalid schema")
    for key, row in data["lessons"].items():
        require(TOKEN.fullmatch(key) and row["state"] in STATES and
                type(row["revision"]) is int and isinstance(row["history"], list), "invalid record")
    return data


def method_outcomes(data):
    """Comparable observations only. Keep combinations intact and surface recent ones first."""
    groups = {}
    trials = data.get("trials", [])
    require(isinstance(trials, list), "invalid trials")
    for t in reversed(trials):
        case, metric, methods = t["case"], t["metric"], t["methods"]
        require(isinstance(methods, list) and all(TOKEN.fullmatch(x) for x in [case, metric, *methods]),
                "invalid method identifiers")
        require(t["direction"] in ("lower", "higher") and t["result"] in ("helped", "regressed", "unclear"),
                "invalid outcome")
        tolerance = t["tolerance"]
        require(type(tolerance) in (int, float) and math.isfinite(tolerance) and tolerance >= 0,
                "invalid tolerance")
        key = (case, tuple(methods), metric, t["direction"], tolerance)
        item = groups.setdefault(key, {"case": case, "methods": methods, "metric": metric, "tolerance": tolerance,
                                       "direction": t["direction"], "helped": 0, "regressed": 0, "unclear": 0})
        item[t["result"]] += 1
    return list(groups.values())


def summary(root, *, all_methods=False):
    """Always cheap and read-only, even at cached entry. Do not relay prose from state."""
    try:
        root = Path(root).resolve()
        if (root / ".byte-os").is_symlink() or not enabled(root):
            return {"enabled": False}
        data = load(root)
        rows = data["lessons"]
        methods = method_outcomes(data)
        review = sum(m["regressed"] > 0 for m in methods)
        counts = {s: 0 for s in STATES}
        follow_up = []
        for key, row in rows.items():
            state = row["state"]
            counts[state] += 1
            if state in ("review", "pending"):
                follow_up.append({"key": key, "revision": row["revision"], "state": state})
        follow_up.sort(key=lambda r: (r["state"] != "review", r["key"]))
        return {"enabled": True, "counts": counts, "followUp": follow_up[:5],
                "methodOutcomes": methods if all_methods else methods[:5],
                "methodCount": len(methods), "methodReviews": review,
                "action": ("review-method-and-check" if counts["review"] else
                           "test-on-next-relevant-task" if counts["pending"] else
                           "compare-relevant-outcomes" if methods else "reflect-if-useful")}
    except (ValueError, TypeError, AttributeError, KeyError, OSError, RecursionError, OverflowError):
        return {"enabled": False, "error": "inspect-learning-state"}


def artifact(root, name, *, limit=None):
    p = root / name
    require(not Path(name).is_absolute() and ".." not in Path(name).parts and
            p.resolve(strict=True) == p and p.is_file() and p.stat().st_size > 0,
            "expected a nonempty regular file in this checkout")
    require(p != root / ".byte-os/learning.json", "ledger cannot be its own evidence")
    require(limit is None or p.stat().st_size <= limit, "oversized measurement")
    digest = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(131072), b""):
            digest.update(block)
    return {"path": str(p.relative_to(root)), "sha256": digest.hexdigest()}


def observe(root, data, filename, expected_sha=None):
    """Read the measured comparison from the actual local check, never from task text."""
    proof = artifact(root, filename, limit=4194304)
    require(expected_sha is None or proof["sha256"] == expected_sha, "receipt changed after acceptance")
    source = root / filename
    raw = source.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == proof["sha256"], "evidence changed")
    trial = json.loads(raw)["methodOutcome"]
    task, case, metric = trial["task"], trial["case"], trial["metric"]
    methods = trial["methods"]
    require(isinstance(methods, list) and all(TOKEN.fullmatch(x) for x in [task, case, metric, *methods]),
            "use short opaque labels")
    direction, passed = trial["direction"], trial["checksPassed"]
    require(direction in ("higher", "lower") and type(passed) is bool, "missing direction or checks")
    before, after, margin = trial["baseline"], trial["observed"], trial.get("tolerance", 0)
    require(all(type(x) in (int, float) and math.isfinite(x) for x in (before, after, margin))
            and margin >= 0, "expected finite comparable values and nonnegative tolerance")
    delta = (after - before) if direction == "higher" else (before - after)
    require(math.isfinite(delta), "non-finite change")
    result = "regressed" if not passed or delta < -margin else "helped" if delta > margin else "unclear"
    trials = data.setdefault("trials", [])
    require(isinstance(trials, list), "invalid trials")
    require(not any(t["task"] == task or t["proof"]["sha256"] == proof["sha256"] for t in trials),
            "duplicate task or proof")
    item = {"case": case, "task": task, "methods": sorted(set(methods)), "metric": metric,
            "direction": direction, "checksPassed": passed, "baseline": before, "observed": after,
            "tolerance": margin, "result": result, "proof": proof, "at": datetime.now(timezone.utc).isoformat()}
    trials.append(item)
    return {"result": result, "combination": method_outcomes(data)[0]}


def save(folder, data):
    require(len(json.dumps(data, ensure_ascii=False, indent=2).encode()) < 4194304, "archive old history first")
    atomic_write_json(folder / "learning.json", data, mode=0o600)


def record(args):
    root = args.project.resolve(strict=True)
    folder = root / ".byte-os"
    require(not folder.is_symlink() and enabled(root), "learning disabled")
    if args.command != "observe":
        require(TOKEN.fullmatch(args.key) and TOKEN.fullmatch(args.task), "use short opaque ids")
    folder.mkdir(mode=0o700, exist_ok=True)
    lock = folder / "learning.lock"
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        require(stat.S_ISREG(os.fstat(fd).st_mode), "invalid lock")
        fcntl.flock(fd, fcntl.LOCK_EX)
        data = load(root)
        if args.command == "observe":
            result = observe(root, data, args.proof, getattr(args, "expected_sha", None))
            save(folder, data)
            return result
        row = data["lessons"].setdefault(args.key, {"history": [], "revision": 0})
        history = row["history"]
        proof = artifact(root, args.proof)
        event = {"event": args.command, "task": args.task, "proof": proof}
        require(not any(h["task"] == args.task for h in history), "use a different task for follow-up")
        require(not any(h["proof"]["sha256"] == proof["sha256"] for h in history), "reused proof")
        if args.command == "apply":
            target = artifact(root, args.change)
            require(target["sha256"] != proof["sha256"], "change alone is not proof")
            require(not history or target != row["change"], "unchanged method")
            for field in (args.assumption, args.expect):
                require(0 < len(field.strip()) <= 240 and field.isprintable(), "use a short, sanitized explanation")
            row.update(scope=args.scope, state="pending", change=target, revision=row["revision"] + 1)
            event.update(change=target, scope=args.scope, assumption=args.assumption, expect=args.expect)
        else:
            require(history and row["revision"] == args.revision, "unknown or stale revision")
            require(row["state"] != "retired", "retired method")
            if args.result == "helped":
                require(row["state"] != "review", "address regression before claiming improvement")
                require(artifact(root, row["change"]["path"]) == row["change"], "method changed, re-evaluate")
                require(proof["sha256"] != row["change"]["sha256"], "change alone is not proof")
                row["state"] = "observed"
            elif args.result == "regressed":
                row["state"] = "review"
            elif args.result == "retired":
                row["state"] = "retired"
            event.update(result=args.result)
        event.update(revision=row["revision"], at=datetime.now(timezone.utc).isoformat())
        history.append(event)
        save(folder, data)
        return {"key": args.key, "revision": row["revision"], "state": row["state"]}
    finally:
        os.close(fd)


def observe_accepted(project, ref):
    """Workflow integration for explicitly measured, verified in-project receipts only."""
    root = Path(project).resolve(strict=True)
    relative = Path(ref["path"]).relative_to(root)
    return record(argparse.Namespace(project=root, command="observe", proof=relative, expected_sha=ref["sha256"]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    actions = p.add_subparsers(dest="command", required=True)
    for name in ("status", "methods", "observe", "show", "apply", "assess"):
        sub = actions.add_parser(name)
        sub.add_argument("--project", type=Path, default=Path("."))
        if name in ("show", "apply", "assess"):
            sub.add_argument("--key", required=True)
        if name in ("apply", "assess"):
            sub.add_argument("--task", required=True)
        if name in ("observe", "apply", "assess"):
            sub.add_argument("--proof", required=True)
        if name == "apply":
            sub.add_argument("--scope", choices=["project", "skill", "core"], required=True)
            for arg in ("change", "assumption", "expect"):
                sub.add_argument("--" + arg, required=True)
        if name == "assess":
            sub.add_argument("--revision", type=int, required=True)
            sub.add_argument("--result", choices=["helped", "unclear", "regressed", "retired"], required=True)
    args = p.parse_args()
    try:
        if args.command == "show":
            res = load(args.project.resolve())["lessons"][args.key]
        elif args.command in ("status", "methods"):
            res = summary(args.project, all_methods=args.command == "methods")
        else:
            res = record(args)
        print(json.dumps(res, ensure_ascii=False))
    except (KeyError, OSError, TypeError, AttributeError, ValueError, OverflowError, RecursionError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
