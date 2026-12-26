#!/usr/bin/env python3
"""Zero-token periodic self-evolution pulse for any Byte-enabled project.

Runs on a configurable cadence (default: 7 days) or on `--force`, checking:
  1. Upstream Byte Skills updates (cached, offline-safe).
  2. Declarative `.byte-os/rules.json` checks with anti-vacuous controls.
  3. Stale/bloated/conflicting agent-facing prose.
  4. All preregistered gate locks under `.byte-os/gate-locks/*.lock.json`.
  5. Unencoded lessons ratio (prose lessons vs encoded rules & gate locks).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import audit_docs  # noqa: E402
import fast_router  # noqa: E402
import gate_lock  # noqa: E402
import watchdog  # noqa: E402

LESSON_SIGNAL_RE = re.compile(r"\b(P0|FAIL|STOP|STOP_LOSS)\b|撤回|私换分母|泄露|不公", re.IGNORECASE)


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def utc_now_iso() -> str:
    return utc_now().isoformat().replace("+00:00", "Z")


def parse_iso(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _count_lesson_signals(root_real: Path) -> int:
    count = 0
    lessons_file = root_real / ".byte-os" / "LESSONS.md"
    if lessons_file.is_file() and not lessons_file.is_symlink():
        for line in lessons_file.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lstrip().startswith(("-", "*", "|", "#")) and LESSON_SIGNAL_RE.search(line):
                count += 1
    return count


def cmd_pulse(
    project: Path,
    cadence_days: float = 7.0,
    force: bool = False,
    check_update: bool = False,
    auto_apply_update: bool = False,
    verify_controls: bool = True,
) -> dict[str, Any]:
    root_real = project.resolve()
    state_file = root_real / ".byte-os" / "evolve-state.json"
    prev = audit_docs.safe_read_json(state_file) or {}
    last_pulse = parse_iso(prev.get("lastPulseAt"))
    now = utc_now()

    if not force and last_pulse is not None:
        age_days = (now - last_pulse).total_seconds() / 86400.0
        if 0 <= age_days < cadence_days:
            return {
                "ok": True,
                "schema": 1,
                "due": False,
                "status": "not_due",
                "project": str(root_real),
                "lastPulseAt": prev.get("lastPulseAt"),
                "ageDays": round(age_days, 3),
                "cadenceDays": cadence_days,
                "pulseCount": int(prev.get("pulseCount", 0)),
            }

    hygiene = audit_docs.cmd_hygiene(
        root_real,
        check_update_flag=check_update,
        auto_apply_update=auto_apply_update,
        verify_controls=verify_controls,
    )

    locks_dir = root_real / ".byte-os" / "gate-locks"
    lock_results: list[dict[str, Any]] = []
    invalid_locks = 0
    if locks_dir.is_dir() and not locks_dir.is_symlink():
        for lf in sorted(locks_dir.glob("*.lock.json")):
            if lf.is_symlink() or not lf.is_file():
                continue
            lr = gate_lock.validate_lock_file(lf)
            if not lr["ok"]:
                invalid_locks += 1
            lock_results.append(lr)

    rules_count = len(hygiene.get("rules", {}).get("rules", []) or [])
    lesson_signals = _count_lesson_signals(root_real)
    encoded_count = rules_count + len(lock_results)

    actions = list(hygiene.get("recommendedActions", []))
    if invalid_locks > 0:
        actions.append(f"Fix {invalid_locks} invalid/vacuous gate lock(s) under .byte-os/gate-locks/.")
    if lesson_signals > 0 and encoded_count == 0:
        actions.append(
            f"Found {lesson_signals} lesson signal(s) in LESSONS.md with 0 encoded rules/gate locks; convert recurring bugs to checks."
        )

    fast_res = fast_router.scan_project(root_real, write_attention=False)
    wd_res = watchdog.check_project(root_real, write_attention=False)
    combined_attention = list(fast_res.get("attentionItems") or []) + list(wd_res.get("alerts") or [])
    att_payload = fast_router.merge_attention_items(root_real, combined_attention)

    all_ok = bool(hygiene.get("ok", True)) and invalid_locks == 0
    status = "healthy" if all_ok and not actions and int(att_payload.get("pendingCount", 0)) == 0 else "action_needed"
    pulse_count = int(prev.get("pulseCount", 0)) + 1
    checked_at = utc_now_iso()

    state = {
        "schema": 1,
        "lastPulseAt": checked_at,
        "cadenceDays": cadence_days,
        "lastStatus": status,
        "pulseCount": pulse_count,
        "encodedRulesCount": rules_count,
        "gateLocksCount": len(lock_results),
        "lessonSignalsCount": lesson_signals,
        "attentionCount": int(att_payload.get("pendingCount", 0)),
        "fastPathBlockedCount": int(fast_res.get("blockedCount", 0)),
        "watchdogAlertCount": int(wd_res.get("alertCount", 0)),
    }
    audit_docs.atomic_write_json(state_file, state, mode=0o644)

    return {
        "ok": all_ok,
        "schema": 1,
        "due": True,
        "status": status,
        "project": str(root_real),
        "checkedAt": checked_at,
        "pulseCount": pulse_count,
        "cadenceDays": cadence_days,
        "hygiene": hygiene,
        "gateLocks": {
            "count": len(lock_results),
            "invalidCount": invalid_locks,
            "locks": lock_results,
        },
        "fastPath": {
            "blockedCount": int(fast_res.get("blockedCount", 0)),
            "escalatedCount": int(fast_res.get("escalatedCount", 0)),
            "readyCount": int(fast_res.get("readyCount", 0)),
            "ruleP0Count": int(fast_res.get("ruleP0Count", 0)),
        },
        "watchdog": {
            "leaseStatus": wd_res.get("leaseStatus"),
            "checkpointStatus": wd_res.get("checkpointStatus"),
            "checkpointsCount": int(wd_res.get("checkpointsCount", 0)),
            "alertCount": int(wd_res.get("alertCount", 0)),
        },
        "attention": {
            "pendingCount": int(att_payload.get("pendingCount", 0)),
            "totalItems": len(att_payload.get("items") or []),
        },
        "encodingHealth": {
            "encodedRulesCount": rules_count,
            "gateLocksCount": len(lock_results),
            "lessonSignalsInProse": lesson_signals,
        },
        "nextActions": actions,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    pp = sub.add_parser("pulse", help="Run periodic zero-token self-evolution pulse.")
    pp.add_argument("--project", type=Path, required=True)
    pp.add_argument("--cadence-days", type=float, default=7.0)
    pp.add_argument("--force", action="store_true")
    pp.add_argument("--check-update", action="store_true")
    pp.add_argument("--auto-apply-update", action="store_true")
    pp.add_argument("--no-verify-controls", action="store_true")
    pp.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    res = cmd_pulse(
        project=args.project,
        cadence_days=args.cadence_days,
        force=args.force,
        check_update=args.check_update,
        auto_apply_update=args.auto_apply_update,
        verify_controls=not args.no_verify_controls,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
