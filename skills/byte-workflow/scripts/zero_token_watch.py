#!/usr/bin/env python3
"""Generic 0-token event & queue watcher for any Byte-enabled project.

Pure Python stdlib (0 LLM tokens, 0 foreground UI touch). Automatically tracks:
  1) New/updated `.md` events across every active lane in `.byte-os/program.json`
  2) Active GPU / cloud lease transitions in `.byte-os/compute-lease.json`
  3) Codex Desktop queue stalls (`stalled_idle_queue`) via `codex_queue_guard.py`
  4) Changes in work assignments, pauses or the decision ledger
  5) Max watch window heartbeat (`--max-seconds`)
Skips self-evolution on a handover or pause.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


def _load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def resolve_event_dirs(project_root: Path) -> dict[str, Path]:
    prog = _load_json(project_root / ".byte-os" / "program.json")
    dirs: dict[str, Path] = {}
    for lane in prog.get("lanes") or []:
        if not isinstance(lane, dict):
            continue
        lid = str(lane.get("id") or "").strip()
        ldir = str(lane.get("dir") or "").strip()
        if lid and ldir:
            dirs[lid] = project_root / ldir / "events"
    return dirs


def snapshot_events(event_dirs: dict[str, Path]) -> dict[str, dict[str, float]]:
    snap: dict[str, dict[str, float]] = {}
    for lane, d in event_dirs.items():
        files: dict[str, float] = {}
        if d.is_dir():
            for p in d.glob("*.md"):
                if p.name.startswith("."):
                    continue
                try:
                    files[p.name] = round(p.stat().st_mtime, 3)
                except OSError:
                    pass
        snap[lane] = files
    return snap


def snapshot_leases(lease_file: Path) -> dict[str, Any]:
    data = _load_json(lease_file)
    if not data:
        return {"gpu0": {}, "colab": {}}
    gpu0 = data.get("gpu0") or {}
    colab = {
        str(item.get("id", "")): str(item.get("status", ""))
        for item in (data.get("colab") or {}).get("leases", [])
        if isinstance(item, dict)
    }
    return {
        "gpu0": {
            "status": str(gpu0.get("status", "")),
            "lease_id": str(gpu0.get("id") or (gpu0.get("activeLease") or {}).get("id", "")),
        },
        "colab": colab,
    }


def coordination_revision(project_root: Path) -> tuple:
    """Notify the caller of a handover without forwarding text or dispatching work."""
    root = project_root / ".byte-os"
    program = _load_json(root / "program.json")
    try:
        ledger = (root / "decisions.tsv").stat().st_mtime_ns
    except OSError:
        ledger = None
    lanes = {lane["id"]: (lane.get("owner"), lane.get("task"))
             for lane in program.get("lanes") or [] if isinstance(lane, dict) and lane.get("id")}
    return (program.get("lead"), program.get("status"), program.get("activeTopics"),
            program.get("pausedTopics"), (root / "coordination/paused.flag").exists(), lanes, ledger)


def snapshot_seminars(project_root: Path) -> dict[str, dict[str, Any]]:
    sem_dir = project_root / ".byte-os" / "seminars"
    snap: dict[str, dict[str, Any]] = {}
    if not sem_dir.is_dir():
        return snap
    for p in sem_dir.glob("*.json"):
        if p.name == "index.json":
            continue
        data = _load_json(p)
        rid = str(data.get("roomId") or p.stem)
        snap[rid] = {
            "postCount": len(data.get("posts") or []),
            "closed": bool(data.get("closed")),
            "round": int(data.get("round") or 1),
            "pending": [str(x) for x in (data.get("pendingSpeakers") or [])],
        }
    return snap


def _find_skill_script(rel_candidates: list[str]) -> Path | None:
    here_skills = Path(__file__).resolve().parents[2]
    search_roots = [
        here_skills,
        Path.home() / ".agents" / "skills",
        Path.home() / ".codex" / "skills",
        Path.home() / ".gemini" / "config" / "skills",
    ]
    for root in search_roots:
        for rel in rel_candidates:
            cand = root / rel
            if cand.is_file():
                return cand
    return None


def query_codex_queues(project_root: Path, stall_seconds: int = 120) -> dict[str, Any]:
    guard = _find_skill_script(["byte-bridge/scripts/codex_queue_guard.py"])
    if not guard:
        return {"ok": False}
    try:
        proc = subprocess.run(
            [sys.executable, "-B", str(guard), "status", "--project", str(project_root), "--stall-seconds", str(stall_seconds)],
            capture_output=True,
            text=True,
            timeout=15,
        )
        return json.loads(proc.stdout) if proc.returncode == 0 else {"ok": False}
    except Exception:
        return {"ok": False}


def trigger_self_evolve_auto_tick(project_root: Path) -> dict[str, Any] | None:
    script = _find_skill_script(["byte-evolve/scripts/self_evolve.py"])
    if not script:
        return None
    try:
        proc = subprocess.run(
            [sys.executable, "-B", str(script), "auto-tick", "--project", str(project_root), "--event-threshold", "2", "--cadence-hours", "6"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if proc.returncode in (0, 1) and proc.stdout.strip():
            data = json.loads(proc.stdout)
            sig = data.get("reframeSignal") or {}
            util = data.get("featureUtilization") or {}
            return {
                "due": bool(data.get("due")),
                "status": data.get("status"),
                "learning": data.get("learning"),
                "proposals": len(data.get("proposals") or []),
                "reframeRecommended": ("skip" if sig.get("recommendedTier") == "skip" and sig.get("advisoryOnly") else "adaptive"),
                "unusedCapabilitiesCount": int(util.get("unusedCount") or 0),
                "seminarTriggersCount": len(data.get("seminarTriggers") or []),
            }
    except Exception:
        pass
    return None


def watch(project_root: Path, interval: int = 20, max_seconds: int = 2400, stall_seconds: int = 120) -> dict[str, Any]:
    root_real = project_root.resolve()
    lease_file = root_real / ".byte-os" / "compute-lease.json"
    t0 = time.monotonic()
    base_dirs = resolve_event_dirs(root_real)
    base_events = snapshot_events(base_dirs)
    base_leases = snapshot_leases(lease_file)
    base_coordination = coordination_revision(root_real)
    base_seminars = snapshot_seminars(root_real)
    saw_busy = False
    idle_clean_streak = 0

    while True:
        time.sleep(max(5, interval))
        elapsed = round(time.monotonic() - t0, 1)

        cur_dirs = resolve_event_dirs(root_real)
        cur_events = snapshot_events(cur_dirs)
        new_events: list[dict[str, str]] = []
        for lane, cur_map in cur_events.items():
            old_map = base_events.get(lane, {})
            for name, mtime in cur_map.items():
                if name not in old_map or mtime > old_map[name] + 0.5:
                    new_events.append({"lane": lane, "file": name})

        cur_leases = snapshot_leases(lease_file)
        lease_changed = cur_leases != base_leases

        cur_seminars = snapshot_seminars(root_real)
        new_seminar_posts: list[dict[str, Any]] = []
        for rid, meta in cur_seminars.items():
            old_meta = base_seminars.get(rid)
            old_cnt = 0 if old_meta is None else int(old_meta.get("postCount", 0))
            if not meta.get("closed") and int(meta.get("postCount", 0)) > old_cnt:
                new_seminar_posts.append({
                    "roomId": rid,
                    "oldCount": old_cnt,
                    "postCount": int(meta.get("postCount", 0)),
                    "round": meta.get("round", 1),
                    "pendingSpeakers": meta.get("pending", []),
                })

        q = query_codex_queues(root_real, stall_seconds=stall_seconds)
        threads = q.get("threads", {}) if isinstance(q, dict) else {}
        any_busy = any(bool(t.get("busy")) for t in threads.values())
        if any_busy:
            saw_busy = True
            idle_clean_streak = 0
        stalled = [alias for alias, t in threads.items() if t.get("status") == "stalled_idle_queue"]
        all_clean_idle = bool(threads) and all(
            not t.get("busy") and int(t.get("queued_count", 0)) == 0 for t in threads.values()
        )
        idle_clean_streak = (idle_clean_streak + 1) if (all_clean_idle and saw_busy) else 0

        reasons: list[str] = []
        if new_events:
            reasons.append("new_events")
        if lease_changed:
            reasons.append("lease_changed")
        if coordination_revision(root_real) != base_coordination:
            reasons.append("coordination_changed")
        if new_seminar_posts:
            reasons.append("seminar_posts")
        if stalled:
            reasons.append("stalled_idle_queue")
        if idle_clean_streak >= 3:
            reasons.append("all_threads_idle_after_work")
        if elapsed >= max_seconds:
            reasons.append("heartbeat_timeout")

        if reasons:
            evolve_summary = (None if "coordination_changed" in reasons
                              else trigger_self_evolve_auto_tick(root_real))
            return {
                "ok": True,
                "project": str(root_real),
                "reasons": reasons,
                "elapsed_sec": elapsed,
                "new_events": new_events,
                "new_seminar_posts": new_seminar_posts,
                "lease_before": base_leases,
                "lease_after": cur_leases,
                "stalled_aliases": stalled,
                "self_evolve": evolve_summary,
                "threads": {
                    k: {"status": v.get("status"), "busy": v.get("busy"), "queued_count": v.get("queued_count")}
                    for k, v in threads.items()
                },
            }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project", type=Path, default=Path.cwd())
    ap.add_argument("--interval", type=int, default=20)
    ap.add_argument("--max-seconds", type=int, default=2400)
    ap.add_argument("--stall-seconds", type=int, default=120)
    args = ap.parse_args(argv)
    print(json.dumps(watch(args.project, args.interval, args.max_seconds, args.stall_seconds), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
