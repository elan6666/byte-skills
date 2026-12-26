#!/usr/bin/env python3
"""Zero-token Fast Path event router and exception-driven attention queue.

Implements the DeepSeek SuperAgent Router/Worker discipline paired with
deterministic code-based gates (no LLM tokens spent on routine filtering):
  1. Fast Path checks each unhandled event against `.byte-os/rules.json` and
     matching `.byte-os/gate-locks/*.lock.json` contracts.
  2. Thread-direct return: gate/rule P0 failures route directly back to the
     owning worker (`return_to_worker`) without waking the lead or human.
  3. Exception-driven escalation: milestones (`STOP`, `BLOCKED`, etc.) or
     consecutive failure streaks escalate to `.byte-os/attention.json`
     (`escalate_human`), optionally suggesting a focused room meeting.
  4. Slow Path clearance: clean events are marked `ready_for_slow_path`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import audit_docs  # noqa: E402
import gate_lock  # noqa: E402

DEFAULT_ROUTES: dict[str, Any] = {
    "schema": 1,
    "autonomous": False,
    "consecutiveFailureThreshold": 2,
    "escalatePatterns": [
        "STOP",
        "STOP_STAGE1A",
        "BLOCKED",
        "BUDGET_EXCEEDED",
        "NEEDS_DECISION",
        "CONFLICT",
    ],
    "autoSuggestRoomOnFailureStreak": True,
    "gateLockMappings": [],
}

INLINE_LOCK_RE = re.compile(r"(?:^|\n)\s*(?:gate_lock|lock)\s*:\s*([A-Za-z0-9_.-]+)", re.IGNORECASE)
INLINE_RECEIPT_RE = re.compile(r"(?:^|\n)\s*receipt\s*:\s*([A-Za-z0-9_./-]+)", re.IGNORECASE)
FAILURE_RE = re.compile(r"\b(STOP|STOP_STAGE1A|STOP_LOSS|FAIL|BLOCKED|CONFLICT|ERROR|TIMEOUT)\b", re.IGNORECASE)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _safe_atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def _is_inside(root_real: Path, target: Path) -> bool:
    try:
        target.resolve().relative_to(root_real.resolve())
        return True
    except ValueError:
        return False


def load_routes(root_real: Path) -> dict[str, Any]:
    cfg_path = root_real / ".byte-os" / "routes.json"
    raw = audit_docs.safe_read_json(cfg_path) if cfg_path.is_file() and not cfg_path.is_symlink() else None
    merged = dict(DEFAULT_ROUTES)
    if isinstance(raw, dict):
        if isinstance(raw.get("autonomous"), bool):
            merged["autonomous"] = raw["autonomous"]
        if isinstance(raw.get("consecutiveFailureThreshold"), int) and raw["consecutiveFailureThreshold"] >= 1:
            merged["consecutiveFailureThreshold"] = raw["consecutiveFailureThreshold"]
        if isinstance(raw.get("escalatePatterns"), list):
            merged["escalatePatterns"] = [str(x) for x in raw["escalatePatterns"] if str(x).strip()]
        if isinstance(raw.get("autoSuggestRoomOnFailureStreak"), bool):
            merged["autoSuggestRoomOnFailureStreak"] = raw["autoSuggestRoomOnFailureStreak"]
        if isinstance(raw.get("gateLockMappings"), list):
            merged["gateLockMappings"] = [m for m in raw["gateLockMappings"] if isinstance(m, dict)]
    return merged


def _build_pattern_regex(patterns: list[str]) -> re.Pattern[str]:
    escaped = [re.escape(p) for p in patterns if p.strip()]
    if not escaped:
        return re.compile(r"(?!x)x")
    return re.compile(r"\b(?:" + "|".join(escaped) + r")\b", re.IGNORECASE)


def _is_receipt_handled(lane_dir: Path, event_path: Path) -> bool:
    """Match program.mjs acknowledge() semantics: receipts/<id>.md starts with exact SHA-256 + non-empty body."""
    receipt_path = lane_dir / "receipts" / event_path.name
    if not receipt_path.is_file() or receipt_path.is_symlink():
        return False
    try:
        ev_sha = hashlib.sha256(event_path.read_bytes()).hexdigest()
        lines = receipt_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    if len(lines) < 2:
        return False
    return lines[0].strip() == ev_sha and bool("\n".join(lines[1:]).strip())


def _load_handled_set(lane_dir: Path, lane: dict[str, Any]) -> set[str]:
    handled: set[str] = set()
    raw_handled = lane.get("handled")
    if isinstance(raw_handled, list):
        for item in raw_handled:
            handled.add(str(item))
    handled_dir = lane_dir / "events" / "handled"
    if handled_dir.is_dir() and not handled_dir.is_symlink():
        for f in handled_dir.glob("*.md"):
            handled.add(f.stem)
            handled.add(f.name)
    return handled


def _resolve_lock_and_receipt(
    root_real: Path,
    event_rel: str,
    event_text: str,
    lane_id: str,
    routes: dict[str, Any],
) -> tuple[Path | None, Path | None]:
    lock_name: str | None = None
    receipt_rel: str | None = None

    m_lock = INLINE_LOCK_RE.search(event_text)
    m_rec = INLINE_RECEIPT_RE.search(event_text)
    if m_lock:
        lock_name = m_lock.group(1)
    if m_rec:
        receipt_rel = m_rec.group(1)

    for mapping in routes.get("gateLockMappings") or []:
        map_lane = mapping.get("laneId")
        pat = mapping.get("eventPattern")
        if map_lane and str(map_lane) != lane_id:
            continue
        if pat:
            try:
                if not re.search(str(pat), event_rel):
                    continue
            except re.error:
                continue
        if not lock_name and mapping.get("lock"):
            lock_name = str(mapping["lock"])
        if not receipt_rel and mapping.get("receipt"):
            receipt_rel = str(mapping["receipt"])
        if lock_name and receipt_rel:
            break

    if not lock_name or not receipt_rel:
        return None, None

    if not lock_name.endswith(".lock.json"):
        lock_path = root_real / ".byte-os" / "gate-locks" / f"{lock_name}.lock.json"
    else:
        lock_path = root_real / ".byte-os" / "gate-locks" / lock_name
    receipt_path = root_real / receipt_rel

    if lock_path.is_symlink() or receipt_path.is_symlink():
        return None, None
    if not _is_inside(root_real, lock_path) or not _is_inside(root_real, receipt_path):
        return None, None
    if not lock_path.is_file() or not receipt_path.is_file():
        return None, None
    return lock_path, receipt_path


def _make_attention_item(
    *,
    item_id: str,
    source: str,
    severity: str,
    kind: str,
    title: str,
    detail: str,
    lane_id: str | None = None,
    owner: str | None = None,
    suggest_room: dict[str, Any] | None = None,
) -> dict[str, Any]:
    sig = _sha256_text(f"{item_id}|{severity}|{kind}|{title}|{detail}|{lane_id or ''}|{owner or ''}")[:16]
    return {
        "id": item_id,
        "source": source,
        "severity": severity,
        "kind": kind,
        "title": title,
        "detail": detail,
        "laneId": lane_id,
        "owner": owner,
        "sha256": sig,
        "acked": False,
        "ackedAt": None,
        "suggestRoom": suggest_room,
    }


def merge_attention_items(root_real: Path, new_items: list[dict[str, Any]]) -> dict[str, Any]:
    att_file = root_real / ".byte-os" / "attention.json"
    existing = audit_docs.safe_read_json(att_file) if att_file.is_file() and not att_file.is_symlink() else None
    acked_by_id: dict[str, tuple[str, str | None]] = {}
    if isinstance(existing, dict) and isinstance(existing.get("items"), list):
        for it in existing["items"]:
            if isinstance(it, dict) and it.get("acked") and it.get("id") and it.get("sha256"):
                acked_by_id[str(it["id"])] = (str(it["sha256"]), it.get("ackedAt"))

    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in new_items:
        it = dict(raw)
        iid = str(it.get("id", ""))
        if not iid or iid in seen:
            continue
        seen.add(iid)
        prev = acked_by_id.get(iid)
        if prev and prev[0] == it.get("sha256"):
            it["acked"] = True
            it["ackedAt"] = prev[1]
        else:
            it["acked"] = False
            it["ackedAt"] = None
        merged.append(it)

    severity_rank = {"P0": 0, "P1": 1, "info": 2}
    merged.sort(key=lambda x: (1 if x.get("acked") else 0, severity_rank.get(str(x.get("severity")), 9), str(x.get("id"))))
    payload = {
        "schema": 1,
        "updatedAt": _utc_now_iso(),
        "pendingCount": sum(1 for x in merged if not x.get("acked")),
        "items": merged,
    }
    _safe_atomic_write_json(att_file, payload)
    return payload


def ack_attention_item(project: Path, item_id: str) -> dict[str, Any]:
    root_real = project.resolve()
    att_file = root_real / ".byte-os" / "attention.json"
    if not att_file.is_file() or att_file.is_symlink():
        return {"ok": False, "error": "attention.json not found"}
    data = audit_docs.safe_read_json(att_file)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return {"ok": False, "error": "invalid attention.json"}
    found = False
    now_iso = _utc_now_iso()
    for it in data["items"]:
        if isinstance(it, dict) and str(it.get("id")) == item_id:
            it["acked"] = True
            it["ackedAt"] = now_iso
            found = True
            break
    if not found:
        return {"ok": False, "error": f"item not found: {item_id}"}
    data["updatedAt"] = now_iso
    data["pendingCount"] = sum(1 for x in data["items"] if isinstance(x, dict) and not x.get("acked"))
    _safe_atomic_write_json(att_file, data)
    return {"ok": True, "id": item_id, "pendingCount": data["pendingCount"]}


def scan_project(project: Path, write_attention: bool = True) -> dict[str, Any]:
    root_real = project.resolve()
    routes = load_routes(root_real)
    program_path = root_real / ".byte-os" / "program.json"
    program = audit_docs.safe_read_json(program_path) if program_path.is_file() and not program_path.is_symlink() else None
    lead_id = program.get("lead") if isinstance(program, dict) else None
    lanes = program.get("lanes", []) if isinstance(program, dict) and isinstance(program.get("lanes"), list) else []

    # L0 deterministic rule check (no control-retest needed in hot path)
    rules_file = root_real / ".byte-os" / "rules.json"
    rule_p0_count = 0
    rule_findings: list[dict[str, Any]] = []
    if rules_file.is_file() and not rules_file.is_symlink():
        rule_res = audit_docs.cmd_check_rules(root_real, rules_file, verify_controls=False)
        rule_findings = [f for f in (rule_res.get("findings") or []) if f.get("severity") == "P0"]
        rule_p0_count = len(rule_findings)

    escalate_re = _build_pattern_regex(routes.get("escalatePatterns") or [])
    autonomous = bool(routes.get("autonomous", False))
    streak_threshold = int(routes.get("consecutiveFailureThreshold", 2))
    auto_room = bool(routes.get("autoSuggestRoomOnFailureStreak", True))

    events_routed: list[dict[str, Any]] = []
    attention_items: list[dict[str, Any]] = []
    blocked_count = 0
    escalated_count = 0
    ready_count = 0

    for lane in lanes:
        if not isinstance(lane, dict):
            continue
        lane_id = str(lane.get("id") or "")
        lane_title = str(lane.get("title") or lane_id)
        owner = str(lane.get("owner") or "")
        lane_dir_rel = lane.get("dir")
        if not lane_dir_rel:
            continue
        lane_dir = root_real / str(lane_dir_rel)
        if lane_dir.is_symlink() or not _is_inside(root_real, lane_dir) or not lane_dir.is_dir():
            continue
        events_dir = lane_dir / "events"
        if events_dir.is_symlink() or not events_dir.is_dir():
            continue

        handled = _load_handled_set(lane_dir, lane)
        md_files = sorted(f for f in events_dir.glob("*.md") if f.is_file() and not f.is_symlink())
        failure_streak = 0

        for ev in md_files:
            if ev.name in handled or ev.stem in handled or _is_receipt_handled(lane_dir, ev):
                continue
            rel = str(ev.relative_to(root_real))
            text = ev.read_text(encoding="utf-8", errors="replace")[:65536]

            # Check rule findings touching this lane or event
            lane_prefix = str(lane_dir_rel).rstrip("/") + "/"
            lane_rule_p0 = [
                f for f in rule_findings
                if str(f.get("file", "")).startswith(lane_prefix) or str(f.get("file", "")) == rel
            ]

            # Optional gate-lock check
            lock_p0: list[dict[str, Any]] = []
            lock_path, receipt_path = _resolve_lock_and_receipt(root_real, rel, text, lane_id, routes)
            if lock_path and receipt_path:
                vr = gate_lock.verify_receipt(lock_path, receipt_path)
                if not vr.get("ok"):
                    lock_p0 = [f for f in (vr.get("findings") or []) if f.get("severity") == "P0"]

            esc_matches = sorted({m.group(0).upper() for m in escalate_re.finditer(text)})
            if FAILURE_RE.search(text) or lock_p0:
                failure_streak += 1
            else:
                failure_streak = 0

            route: str
            reasons: list[str] = []
            suggest_room: dict[str, Any] | None = None

            if lock_p0 or lane_rule_p0:
                route = "return_to_worker"
                blocked_count += 1
                if lock_p0:
                    reasons.append(f"gate_lock_p0={len(lock_p0)}")
                if lane_rule_p0:
                    reasons.append(f"rule_p0={len(lane_rule_p0)}")
            elif esc_matches or failure_streak >= streak_threshold:
                route = "auto_route_editor" if autonomous else "escalate_human"
                escalated_count += 1
                if esc_matches:
                    reasons.append("signal=" + ",".join(esc_matches[:3]))
                if failure_streak >= streak_threshold:
                    reasons.append(f"failure_streak={failure_streak}")
                    if auto_room and owner:
                        members = [m for m in [lead_id, owner] if m]
                        suggest_room = {
                            "title": f"{lane_title} · 连续受阻复盘",
                            "members": list(dict.fromkeys(members)),
                            "template": "路线复盘",
                        }
                severity = (
                    "info"
                    if autonomous
                    else (
                        "P0"
                        if failure_streak >= streak_threshold or "CONFLICT" in esc_matches or "BUDGET_EXCEEDED" in esc_matches
                        else "P1"
                    )
                )
                attention_items.append(
                    _make_attention_item(
                        item_id=f"fast:{lane_id}:{ev.stem}",
                        source="fast_path",
                        severity=severity,
                        kind="auto_room" if (autonomous and suggest_room) else ("auto_route_editor" if autonomous else "milestone_or_blocker"),
                        title=f"{lane_title} · {ev.stem}",
                        detail=("自动流转: " if autonomous else "") + ("; ".join(reasons) or "待处理"),
                        lane_id=lane_id,
                        owner=owner or None,
                        suggest_room=suggest_room,
                    )
                )
            else:
                route = "ready_for_slow_path"
                ready_count += 1

            events_routed.append(
                {
                    "laneId": lane_id,
                    "owner": owner,
                    "eventId": ev.stem,
                    "path": rel,
                    "route": route,
                    "reasons": reasons,
                    "failureStreak": failure_streak,
                    "p0Findings": lock_p0 + lane_rule_p0,
                    "suggestRoom": suggest_room,
                }
            )

    if rule_p0_count > 0:
        attention_items.append(
            _make_attention_item(
                item_id="fast:rules:p0",
                source="fast_path",
                severity="P0",
                kind="rule_violation",
                title=f"项目规则检测到 {rule_p0_count} 项 P0 违规",
                detail="Fast Path 已拦截，请修复 .byte-os/rules.json 对应违规后再送审",
            )
        )

    attention_payload = merge_attention_items(root_real, attention_items) if write_attention else None
    return {
        "ok": True,
        "schema": 1,
        "project": str(root_real),
        "ruleP0Count": rule_p0_count,
        "blockedCount": blocked_count,
        "escalatedCount": escalated_count,
        "readyCount": ready_count,
        "events": events_routed,
        "attentionItems": attention_items,
        "attention": attention_payload,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-token Fast Path event router")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_scan = sub.add_parser("scan", help="Scan unhandled events and route via Fast Path")
    p_scan.add_argument("--project", required=True, help="Project root path")
    p_scan.add_argument("--no-write", action="store_true", help="Do not update .byte-os/attention.json")
    p_scan.add_argument("--json", action="store_true", help="Print JSON output")

    p_ack = sub.add_parser("ack", help="Acknowledge an attention item")
    p_ack.add_argument("--project", required=True, help="Project root path")
    p_ack.add_argument("--id", required=True, help="Attention item id")
    p_ack.add_argument("--json", action="store_true", help="Print JSON output")

    args = parser.parse_args(argv)
    if args.cmd == "scan":
        res = scan_project(Path(args.project), write_attention=not args.no_write)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(
                f"fast_router: blocked={res['blockedCount']} escalated={res['escalatedCount']} "
                f"ready={res['readyCount']} ruleP0={res['ruleP0Count']}"
            )
        return 0

    if args.cmd == "ack":
        res = ack_attention_item(Path(args.project), args.id)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print("acked" if res.get("ok") else res.get("error", "failed"))
        return 0 if res.get("ok") else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
