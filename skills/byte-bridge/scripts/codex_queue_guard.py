#!/usr/bin/env python3
"""Zero-foreground background queue guard & polite delivery helper for Codex Desktop.

Default mode (`background`) NEVER activates ChatGPT/Codex windows, NEVER raises
windows, and NEVER moves the user's mouse cursor.

It inspects `~/.codex/queue_1.sqlite` and `~/.codex/state_5.sqlite` (+ rollout
JSONL tails) read-only to distinguish:
  - `clean`: 0 queued items.
  - `queued_waiting_turn_end`: thread is currently BUSY running a turn; ChatGPT
    Desktop automatically dequeues pending items in the background when the
    active turn finishes (do NOT interrupt or steal foreground!).
  - `idle_fresh_queue`: thread looks idle, queued item is newer than
    `--stall-seconds` (default 90s).
  - `stalled_idle_queue`: thread looks idle AND queued item has been waiting
    >= `--stall-seconds`.

Foreground UI steering is strictly opt-in via `--allow-foreground` (or
`--idle-foreground-sec N`, which requires macOS HID user idle time >= N seconds)
and restores the user's previous frontmost application and cursor position.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

DEFAULT_CODEX_HOME = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))

SWIFT_IDLE_SECONDS = r'''
import Quartz
let secs = CGEventSource.secondsSinceLastEventType(.combinedSessionState, eventType: .null)
print(secs)
'''

SWIFT_SIDEBAR_BUSY_PROBE = r'''
import Cocoa
import ApplicationServices

let apps = NSWorkspace.shared.runningApplications.filter {
    $0.bundleIdentifier == "com.openai.codex" || $0.localizedName == "ChatGPT"
}
guard let app = apps.first else {
    print("{}")
    exit(0)
}
let axApp = AXUIElementCreateApplication(app.processIdentifier)
var winRef: CFTypeRef?
AXUIElementCopyAttributeValue(axApp, kAXWindowsAttribute as CFString, &winRef)
guard let win = (winRef as? [AXUIElement])?.first else {
    print("{}")
    exit(0)
}
func strAttr(_ el: AXUIElement, _ attr: String) -> String {
    var v: CFTypeRef?
    if AXUIElementCopyAttributeValue(el, attr as CFString, &v) == .success, let s = v as? String { return s }
    return ""
}
func rectOf(_ el: AXUIElement) -> CGRect {
    var pRef: CFTypeRef?; var sRef: CFTypeRef?
    var p = CGPoint.zero; var s = CGSize.zero
    if AXUIElementCopyAttributeValue(el, kAXPositionAttribute as CFString, &pRef) == .success, let pv = pRef {
        AXValueGetValue(pv as! AXValue, .cgPoint, &p)
    }
    if AXUIElementCopyAttributeValue(el, kAXSizeAttribute as CFString, &sRef) == .success, let sv = sRef {
        AXValueGetValue(sv as! AXValue, .cgSize, &s)
    }
    return CGRect(origin: p, size: s)
}
func hasBusyChild(_ el: AXUIElement, _ depth: Int) -> Bool {
    if depth > 6 { return false }
    let t = strAttr(el, kAXTitleAttribute as String)
    let d = strAttr(el, kAXDescriptionAttribute as String)
    if t == "正在处理" || d == "正在处理" || t.lowercased() == "in progress" || t.lowercased() == "running" {
        return true
    }
    var chRef: CFTypeRef?
    if AXUIElementCopyAttributeValue(el, kAXChildrenAttribute as CFString, &chRef) == .success, let ch = chRef as? [AXUIElement] {
        for c in ch {
            if hasBusyChild(c, depth + 1) { return true }
        }
    }
    return false
}
let wr = rectOf(win)
var out: [String: Bool] = [:]
var visited = 0
func walk(_ el: AXUIElement, _ depth: Int) {
    if visited > 6000 || depth > 55 { return }
    visited += 1
    let role = strAttr(el, kAXRoleAttribute as String)
    let r = rectOf(el)
    if role == "AXButton" && r.height > 8 && r.origin.x < wr.minX + 360 {
        let title = strAttr(el, kAXTitleAttribute as String)
        if !title.isEmpty {
            let busy = hasBusyChild(el, 0)
            out[title] = (out[title] ?? false) || busy
        }
    }
    var chRef: CFTypeRef?
    if AXUIElementCopyAttributeValue(el, kAXChildrenAttribute as CFString, &chRef) == .success, let ch = chRef as? [AXUIElement] {
        for c in ch { walk(c, depth + 1) }
    }
}
walk(win, 0)
if let data = try? JSONSerialization.data(withJSONObject: out, options: []),
   let s = String(data: data, encoding: .utf8) {
    print(s)
} else {
    print("{}")
}
'''


def read_queued_items(codex_home: Path = DEFAULT_CODEX_HOME) -> dict[str, list[dict[str, Any]]]:
    """Read pending queued items per thread from `~/.codex/queue_1.sqlite` (read-only)."""
    qpath = codex_home / "queue_1.sqlite"
    grouped: dict[str, list[dict[str, Any]]] = {}
    if not qpath.is_file():
        return grouped
    now_ms = time.time() * 1000.0
    conn = sqlite3.connect(f"file:{qpath}?mode=ro", uri=True, timeout=2.0)
    try:
        rows = conn.execute(
            "SELECT id, thread_id, created_at_ms, updated_at_ms, substr(payload_json, 1, 180) "
            "FROM queued_items ORDER BY queue_order ASC, created_at_ms ASC"
        ).fetchall()
        for item_id, tid, created_ms, updated_ms, preview in rows:
            tid_clean = str(tid or "").strip().rstrip(".")
            age_s = max(0.0, (now_ms - float(created_ms or now_ms)) / 1000.0)
            grouped.setdefault(tid_clean, []).append({
                "id": str(item_id),
                "thread_id": tid_clean,
                "created_at_ms": int(created_ms or 0),
                "updated_at_ms": int(updated_ms or 0),
                "age_sec": round(age_s, 1),
                "preview": str(preview or "")[:140],
            })
    except sqlite3.Error:
        pass
    finally:
        conn.close()
    return grouped


def read_thread_rollout_state(
    thread_ids: list[str],
    codex_home: Path = DEFAULT_CODEX_HOME,
    recent_busy_sec: float = 90.0,
) -> dict[str, dict[str, Any]]:
    """Inspect thread rollout tails read-only to infer busy vs idle state."""
    spath = codex_home / "state_5.sqlite"
    result: dict[str, dict[str, Any]] = {}
    if not spath.is_file() or not thread_ids:
        return result
    now = time.time()
    conn = sqlite3.connect(f"file:{spath}?mode=ro", uri=True, timeout=2.0)
    try:
        for tid in thread_ids:
            tid_clean = tid.strip().rstrip(".")
            row = conn.execute(
                "SELECT title, updated_at, rollout_path FROM threads WHERE id = ?",
                (tid_clean,),
            ).fetchone()
            if not row:
                result[tid_clean] = {"found": False, "busy": False, "rollout_age_sec": None}
                continue
            title, updated_at, rollout_path = row
            rollout_age = None
            last_phase = None
            last_item_type = None
            pending_tool_call = False
            if rollout_path and os.path.isfile(rollout_path):
                try:
                    st = os.stat(rollout_path)
                    rollout_age = max(0.0, now - st.st_mtime)
                    with open(rollout_path, "rb") as fh:
                        fh.seek(max(0, st.st_size - 32768))
                        tail_lines = fh.read().decode("utf-8", "ignore").splitlines()[-25:]
                    last_meaningful = None
                    for ln in tail_lines:
                        if not ln.startswith("{"):
                            continue
                        try:
                            obj = json.loads(ln)
                        except json.JSONDecodeError:
                            continue
                        otype = obj.get("type")
                        pay = obj.get("payload") if isinstance(obj.get("payload"), dict) else {}
                        ptype = pay.get("type")
                        if otype == "response_item":
                            last_item_type = ptype
                            if ptype == "message" and pay.get("role") == "assistant":
                                last_phase = pay.get("phase")
                                last_meaningful = ("assistant", pay.get("phase"))
                            elif ptype in ("function_call", "custom_tool_call", "reasoning"):
                                last_meaningful = ("tool_or_think", ptype)
                            elif ptype in ("function_call_output", "custom_tool_call_output"):
                                last_meaningful = ("tool_output", ptype)
                        elif otype == "event_msg" and ptype in ("task_complete", "turn_aborted"):
                            last_meaningful = ("turn_ended", ptype)
                            last_phase = ptype
                    if last_meaningful and last_meaningful[0] in ("tool_or_think", "tool_output"):
                        pending_tool_call = True
                except OSError:
                    pass
            busy = bool(
                (rollout_age is not None and rollout_age <= recent_busy_sec and last_phase != "final_answer" and last_phase != "task_complete")
                or (pending_tool_call and (rollout_age is None or rollout_age <= 1800.0))
            )
            result[tid_clean] = {
                "found": True,
                "title": str(title or ""),
                "updated_at": updated_at,
                "rollout_age_sec": round(rollout_age, 1) if rollout_age is not None else None,
                "last_item_type": last_item_type,
                "last_phase": last_phase,
                "pending_tool_call": pending_tool_call,
                "busy": busy,
            }
    except sqlite3.Error:
        pass
    finally:
        conn.close()
    return result


def probe_sidebar_busy_readonly() -> dict[str, bool]:
    """Read-only background AX probe of ChatGPT sidebar busy badges (zero window activation)."""
    if sys.platform != "darwin":
        return {}
    try:
        res = subprocess.run(
            ["swift", "-e", SWIFT_SIDEBAR_BUSY_PROBE],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode == 0:
            for line in reversed(res.stdout.strip().splitlines()):
                if line.startswith("{"):
                    data = json.loads(line)
                    if isinstance(data, dict):
                        return {str(k): bool(v) for k, v in data.items()}
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        pass
    return {}


def macos_user_idle_seconds() -> float | None:
    """Return macOS HID idle time in seconds without touching any window."""
    if sys.platform != "darwin":
        return None
    try:
        res = subprocess.run(
            ["swift", "-e", SWIFT_IDLE_SECONDS],
            capture_output=True,
            text=True,
            timeout=6,
        )
        if res.returncode == 0 and res.stdout.strip():
            return float(res.stdout.strip().splitlines()[-1])
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return None


def inspect_threads(
    targets: dict[str, tuple[str, str]],
    *,
    codex_home: Path = DEFAULT_CODEX_HOME,
    stall_seconds: float = 90.0,
    recent_busy_sec: float = 90.0,
    use_ax_probe: bool = True,
) -> dict[str, Any]:
    """Inspect Codex threads in 100% pure background (zero window focus changes)."""
    queued_map = read_queued_items(codex_home)
    tids = [uid for uid, _ in targets.values()]
    rollout_map = read_thread_rollout_state(tids, codex_home=codex_home, recent_busy_sec=recent_busy_sec)
    sidebar_busy = probe_sidebar_busy_readonly() if use_ax_probe else {}

    per_thread: dict[str, Any] = {}
    stalled: list[dict[str, Any]] = []
    total_queued = 0

    for alias, (uid, match_key) in targets.items():
        uid_clean = uid.strip().rstrip(".")
        items = queued_map.get(uid_clean, [])
        total_queued += len(items)
        rinfo = rollout_map.get(uid_clean, {"found": False, "busy": False, "rollout_age_sec": None})
        ax_busy = any(
            (match_key and match_key in title and is_busy)
            for title, is_busy in sidebar_busy.items()
        )
        is_busy = bool(rinfo.get("busy") or ax_busy)
        oldest_age = max((it["age_sec"] for it in items), default=0.0)

        if not items:
            status = "clean"
        elif is_busy:
            status = "queued_waiting_turn_end"
        elif oldest_age < stall_seconds:
            status = "idle_fresh_queue"
        else:
            status = "stalled_idle_queue"

        entry = {
            "alias": alias,
            "thread": uid_clean,
            "sidebar_match": match_key,
            "status": status,
            "queued_count": len(items),
            "oldest_queued_age_sec": round(oldest_age, 1),
            "busy": is_busy,
            "ax_busy": ax_busy,
            "rollout_busy": bool(rinfo.get("busy")),
            "rollout_age_sec": rinfo.get("rollout_age_sec"),
            "last_phase": rinfo.get("last_phase"),
            "queued_items": items,
        }
        per_thread[alias] = entry
        if status == "stalled_idle_queue":
            stalled.append(entry)

    return {
        "ok": True,
        "mode": "background_readonly",
        "foreground_touched": False,
        "total_queued": total_queued,
        "stalled_count": len(stalled),
        "stalled_aliases": [x["alias"] for x in stalled],
        "threads": per_thread,
    }


def load_codex_targets_from_program(project_root: Path) -> dict[str, tuple[str, str]]:
    """Auto-discover Codex threads from `.byte-os/program.json`."""
    prog_file = project_root / ".byte-os/program.json"
    if not prog_file.is_file():
        return {}
    try:
        prog = json.loads(prog_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    targets: dict[str, tuple[str, str]] = {}
    for lane in prog.get("lanes") or []:
        owner = str(lane.get("owner") or "")
        if not owner.startswith("codex:app:"):
            continue
        uid = owner.split("codex:app:", 1)[1].strip()
        lid = str(lane.get("id") or uid[:8])
        title = str(lane.get("title") or lid)
        # Short match hint from title (before middle dot if present)
        hint = title.split("·", 1)[0].strip()[:12] or lid
        targets[lid] = (uid, hint)
    return targets


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_st = sub.add_parser("status", help="Inspect Codex queues purely in background (read-only)")
    p_st.add_argument("--project", default=".", help="Project root with .byte-os/program.json")
    p_st.add_argument("--thread", action="append", default=[], help="Optional alias=uuid[:match] overrides")
    p_st.add_argument("--stall-seconds", type=float, default=90.0)
    p_st.add_argument("--no-ax", action="store_true", help="Skip read-only AX sidebar probe")
    p_st.add_argument("--json", action="store_true")

    p_idle = sub.add_parser("idle", help="Print macOS HID user idle seconds")
    p_idle.add_argument("--json", action="store_true")

    args = ap.parse_args()
    if args.cmd == "idle":
        secs = macos_user_idle_seconds()
        out = {"ok": secs is not None, "idle_seconds": round(secs, 2) if secs is not None else None}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    targets: dict[str, tuple[str, str]] = {}
    if args.thread:
        for spec in args.thread:
            if "=" in spec:
                alias, rest = spec.split("=", 1)
            else:
                alias, rest = spec[:8], spec
            if ":" in rest:
                uid, hint = rest.split(":", 1)
            else:
                uid, hint = rest, alias
            targets[alias.strip()] = (uid.strip(), hint.strip())
    else:
        targets = load_codex_targets_from_program(Path(args.project).resolve())

    report = inspect_threads(
        targets,
        stall_seconds=args.stall_seconds,
        use_ax_probe=not args.no_ax,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
