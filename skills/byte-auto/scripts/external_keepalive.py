#!/usr/bin/env python3
"""Zero-token external keepalive probe & macOS LaunchAgent generator.

Survives IDE/agent server restarts: inspects whether the project's primary
watcher process is alive, checks optional queue/program status commands,
optionally runs a bounded non-LLM nudge command (such as sweeping queued UI
steer prompts), and writes a structured heartbeat JSON without calling any LLM.
"""
from __future__ import annotations

import argparse
import json
import plistlib
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


def check_process_alive(pattern: str) -> dict[str, Any]:
    try:
        proc = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True, timeout=5)
        pids = [int(x) for x in proc.stdout.split() if x.strip().isdigit()]
        return {"alive": len(pids) > 0, "pids": pids, "pattern": pattern}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"alive": False, "pids": [], "pattern": pattern, "error": str(exc)}


def run_probe_cmd(cmd: list[str], cwd: Path, timeout_sec: float = 20.0) -> dict[str, Any]:
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout_sec)
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout_tail": (proc.stdout or "").strip()[-400:],
            "stderr_tail": (proc.stderr or "").strip()[-200:],
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "returncode": -1, "stdout_tail": "", "stderr_tail": str(exc)}


def build_launchd_plist(
    *,
    label: str,
    program_args: list[str],
    working_directory: str,
    interval_sec: int,
    stdout_log: str,
    stderr_log: str,
    path_env: str = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
) -> bytes:
    if interval_sec < 30:
        raise ValueError("interval_sec must be >= 30")
    payload = {
        "Label": label,
        "ProgramArguments": program_args,
        "WorkingDirectory": working_directory,
        "StartInterval": int(interval_sec),
        "RunAtLoad": False,
        "StandardOutPath": stdout_log,
        "StandardErrorPath": stderr_log,
        "EnvironmentVariables": {"PATH": path_env},
    }
    return plistlib.dumps(payload, fmt=plistlib.FMT_XML)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project", required=True)
    ap.add_argument("--watch-pattern", default="lead-loop-guard.py")
    ap.add_argument("--heartbeat-file", required=True)
    ap.add_argument("--status-cmd", nargs="*", default=None)
    ap.add_argument("--sweep-cmd", nargs="*", default=None)
    ap.add_argument("--run-self-evolve", action="store_true", help="Run zero-token event-driven self_evolve.py pulse")
    ap.add_argument("--evolve-cadence-days", type=float, default=1.0)
    ap.add_argument("--evolve-event-threshold", type=int, default=3)
    ap.add_argument("--emit-launchd-plist", default=None, help="Write user LaunchAgent plist to this path")
    ap.add_argument("--label", default="com.byte.external-keepalive")
    ap.add_argument("--interval", type=int, default=300)
    ap.add_argument("--log-dir", default=None)
    args = ap.parse_args(argv)

    project = Path(args.project).resolve()
    heartbeat = Path(args.heartbeat_file)
    if not heartbeat.is_absolute():
        heartbeat = project / heartbeat

    if args.emit_launchd_plist:
        plist_path = Path(args.emit_launchd_plist).expanduser()
        log_dir = Path(args.log_dir).expanduser() if args.log_dir else (project / ".byte-os/coordination")
        prog = [
            sys.executable,
            "-B",
            str(Path(__file__).resolve()),
            "--project",
            str(project),
            "--watch-pattern",
            args.watch_pattern,
            "--heartbeat-file",
            str(heartbeat),
        ]
        if args.status_cmd:
            prog.extend(["--status-cmd", *args.status_cmd])
        if args.sweep_cmd:
            prog.extend(["--sweep-cmd", *args.sweep_cmd])
        if args.run_self_evolve:
            prog.extend([
                "--run-self-evolve",
                "--evolve-cadence-days",
                str(args.evolve_cadence_days),
                "--evolve-event-threshold",
                str(args.evolve_event_threshold),
            ])
        raw = build_launchd_plist(
            label=args.label,
            program_args=prog,
            working_directory=str(project),
            interval_sec=args.interval,
            stdout_log=str(log_dir / "keepalive-launchd.out.log"),
            stderr_log=str(log_dir / "keepalive-launchd.err.log"),
        )
        plist_path.parent.mkdir(parents=True, exist_ok=True)
        plist_path.write_bytes(raw)
        print(json.dumps({"ok": True, "plist": str(plist_path), "label": args.label, "interval_sec": args.interval}, ensure_ascii=False, indent=2))
        return 0

    proc_state = check_process_alive(args.watch_pattern)
    status_res = run_probe_cmd(args.status_cmd, project) if args.status_cmd else None
    sweep_res = run_probe_cmd(args.sweep_cmd, project) if args.sweep_cmd else None
    evolve_res = None
    if args.run_self_evolve:
        evolve_script = Path(__file__).resolve().parent.parent.parent / "byte-evolve/scripts/self_evolve.py"
        if evolve_script.is_file():
            evolve_res = run_probe_cmd(
                [
                    sys.executable,
                    "-B",
                    str(evolve_script),
                    "pulse",
                    "--project",
                    str(project),
                    "--event-driven",
                    "--cadence-days",
                    str(args.evolve_cadence_days),
                    "--event-threshold",
                    str(args.evolve_event_threshold),
                    "--auto-apply-safe",
                    "--check-update",
                    "--json",
                ],
                project,
                timeout_sec=30.0,
            )

    record = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "project": str(project),
        "watcher": proc_state,
        "status_check": status_res,
        "sweep": sweep_res,
        "self_evolve": evolve_res,
        "llm_tokens_used": 0,
    }
    heartbeat.parent.mkdir(parents=True, exist_ok=True)
    heartbeat.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
