#!/usr/bin/env python3
"""Zero-token periodic + event-driven self-evolution pulse for any Byte-enabled project.

Runs when EITHER:
  - time since last pulse >= `--cadence-days` (default: 1.0 day), OR
  - `--event-driven` sees >= `--event-threshold` (default: 3) new lane events
    written since the last pulse, OR
  - `--force` is passed.

Checks & outputs:
  1. Upstream Byte Skills / Byte.app updates (cached, offline-safe).
  2. Declarative `.byte-os/rules.json` checks with anti-vacuous controls.
  3. Stale/bloated/conflicting agent-facing prose + stale lane `current.md` docs.
  4. All preregistered gate locks under `.byte-os/gate-locks/*.lock.json`.
  5. Cross-lane recurring failure / HOLD / P0 pattern mining -> writes
     `.byte-os/evolve-proposals.json` with actionable rule-encoding candidates.
  6. Event-driven autonomous seminar trigger evaluation (via `seminar_ctl.py` if present).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import shutil
import sqlite3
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

LESSON_SIGNAL_RE = re.compile(r"\b(P0|FAIL|STOP|STOP_LOSS|HOLD)\b|撤回|私换分母|泄露|不公|反例|未决", re.IGNORECASE)

RECURRING_PATTERNS: list[tuple[str, str, re.Pattern[str], str]] = [
    (
        "binding_or_order_drift",
        "切前先验身份/行序/键绑定缺口",
        re.compile(r"(先验身份|换组名|错序|未绑定|未含实物摘要|按位置取数|无键)"),
        "在冻结底座入口对外部有序键、产物 SHA 与目标布局执行事前硬断言，禁止先分支再校验。",
    ),
    (
        "numeric_or_scale_instability",
        "数值稳定/绝对阈值/中心化舍入反例",
        re.compile(r"(舍入误差|假方差|绝对谱门|截谱|单样本尺度|伴随残差|溢出|非有限)"),
        "把临界值直接法复核、退化判未决与非有限值先于评分拦截沉淀进 frozen_harness.py 公共断言。",
    ),
    (
        "clock_or_exit_contract",
        "时钟余量/早退/强杀与送审资格耦合",
        re.compile(r"(单调钟|提前退出|TERM|核空|发车|早退|超窗|2,?700|BrokenPipe)"),
        "统一复用冻结底座时钟余量与独立进程组核空守卫，超时/未核空一律硬阻断送审。",
    ),
    (
        "statistical_overclaim",
        "统计尾频/误报保证过度宣称",
        re.compile(r"(家族误报|经验.*尾频|有效\s*p\s*值|过度宣称|不能替代.*交互)"),
        "在送审前红队清单强制区分经验重抽尾频与有效 p 值，单折阶段默认收窄为开发止损口径。",
    ),
]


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


def _load_program(root_real: Path) -> dict[str, Any]:
    return audit_docs.safe_read_json(root_real / ".byte-os" / "program.json") or {}


def _scan_recent_events(root_real: Path, since_epoch: float, max_days: float = 7.0) -> tuple[int, list[dict[str, Any]]]:
    prog = _load_program(root_real)
    cutoff = max(0.0, utc_now().timestamp() - max_days * 86400.0)
    new_since_last = 0
    recent: list[dict[str, Any]] = []
    for lane in prog.get("lanes") or []:
        lid = str(lane.get("id") or "")
        ldir = str(lane.get("dir") or "")
        if not ldir:
            continue
        ev_dir = root_real / ldir / "events"
        if not ev_dir.is_dir() or ev_dir.is_symlink():
            continue
        for p in sorted(ev_dir.glob("[!.]*.md"), key=lambda x: x.stat().st_mtime, reverse=True)[:16]:
            if p.is_symlink() or not p.is_file():
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_mtime > since_epoch:
                new_since_last += 1
            if st.st_mtime >= cutoff:
                try:
                    text = p.read_text(encoding="utf-8", errors="replace")[:8000]
                except OSError:
                    text = ""
                recent.append({
                    "lane": lid,
                    "id": p.stem,
                    "path": str(p.relative_to(root_real)),
                    "mtime": st.st_mtime,
                    "text": text,
                })
    recent.sort(key=lambda x: x["mtime"], reverse=True)
    return new_since_last, recent


def _find_stale_lane_docs(root_real: Path, stale_hours: float = 12.0) -> list[dict[str, Any]]:
    """Detect lanes where subdirs/events moved recently while current.md fell behind."""
    prog = _load_program(root_real)
    stale: list[dict[str, Any]] = []
    for lane in prog.get("lanes") or []:
        lid = str(lane.get("id") or "")
        ldir = str(lane.get("dir") or "")
        if not ldir:
            continue
        base = root_real / ldir
        if not base.is_dir() or base.is_symlink():
            continue
        cur = base / "current.md"
        cur_mtime = cur.stat().st_mtime if cur.is_file() and not cur.is_symlink() else 0.0
        latest_work = cur_mtime
        latest_path = ""
        try:
            for child in base.iterdir():
                if child.name.startswith(".") or child.name in ("current.md", "receipts"):
                    continue
                try:
                    mt = child.stat().st_mtime
                    if mt > latest_work:
                        latest_work = mt
                        latest_path = str(child.relative_to(root_real))
                except OSError:
                    pass
        except OSError:
            pass
        lag_hours = (latest_work - cur_mtime) / 3600.0 if latest_work > cur_mtime else 0.0
        if lag_hours >= stale_hours:
            stale.append({
                "lane": lid,
                "currentPath": f"{ldir}/current.md",
                "latestActivityPath": latest_path,
                "lagHours": round(lag_hours, 1),
            })
    return stale


def _count_lesson_signals(root_real: Path, recent_events: list[dict[str, Any]]) -> int:
    count = 0
    for rel in (".byte-os/LESSONS.md", ".byte-os/system-evolution-log.md"):
        lf = root_real / rel
        if lf.is_file() and not lf.is_symlink():
            for line in lf.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.lstrip().startswith(("-", "*", "|", "#")) and LESSON_SIGNAL_RE.search(line):
                    count += 1
    for ev in recent_events:
        if ev["lane"] == "editor" and LESSON_SIGNAL_RE.search(ev["text"][:1500]):
            count += 1
    return count


def _mine_evolution_proposals(
    root_real: Path,
    recent_events: list[dict[str, Any]],
    stale_lanes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    proposals: list[dict[str, Any]] = []
    for pid, title, rx, suggestion in RECURRING_PATTERNS:
        hits: list[str] = []
        for ev in recent_events:
            if rx.search(ev["text"]):
                hits.append(ev["path"])
        if len(hits) >= 2:
            proposals.append({
                "id": f"encode-{pid}",
                "kind": "encode_recurring_failure",
                "severity": "P1" if len(hits) >= 3 else "info",
                "title": f"高频踩坑待固化为代码门禁：{title}（近 7 天命中 {len(hits)} 次）",
                "evidenceCount": len(hits),
                "evidence": hits[:6],
                "suggestedAction": suggestion,
            })
    for st in stale_lanes:
        proposals.append({
            "id": f"sync-current-{st['lane']}",
            "kind": "stale_lane_current",
            "severity": "info",
            "title": f"车道 {st['lane']} 的 current.md 落后真实进度 {st['lagHours']} 小时",
            "evidenceCount": 1,
            "evidence": [st["currentPath"], st["latestActivityPath"]],
            "suggestedAction": f"同步更新 {st['currentPath']}，避免 Byte 面板滞后。",
        })
    return proposals


def _evaluate_seminar_triggers(root_real: Path) -> list[dict[str, Any]]:
    seminar_script = _SCRIPT_DIR.parent.parent / "byte-discuss" / "scripts"
    if not (seminar_script / "seminar_ctl.py").is_file():
        return []
    if str(seminar_script) not in sys.path:
        sys.path.insert(0, str(seminar_script))
    try:
        import seminar_ctl  # noqa: E402
        res = seminar_ctl.evaluate_triggers(root_real, max_age_hours=12.0)
        return list(res.get("triggers") or [])
    except Exception:
        return []


def _audit_subagent_fanout(root_real: Path, hours: float = 24.0) -> dict[str, Any]:
    """Read-only 24h subagent fanout check across Codex & Antigravity active lanes."""
    prog = _load_program(root_real)
    cutoff = int(utc_now().timestamp() - hours * 3600.0)
    codex_db = Path.home() / ".codex" / "state_5.sqlite"
    codex_conn = None
    if codex_db.is_file():
        try:
            codex_conn = sqlite3.connect(f"file:{codex_db}?mode=ro", uri=True, timeout=1.0)
        except sqlite3.Error:
            codex_conn = None

    lanes_audit: list[dict[str, Any]] = []
    low_fanout: list[str] = []
    try:
        for lane in prog.get("lanes") or []:
            lid = str(lane.get("id") or "")
            owner = str(lane.get("owner") or "")
            title = str(lane.get("title") or lid)
            spawns = None
            if owner.startswith("codex:app:") and codex_conn is not None:
                uid = owner.split("codex:app:", 1)[1].strip()
                try:
                    row = codex_conn.execute(
                        "SELECT count(*) FROM thread_spawn_edges e "
                        "JOIN threads c ON c.id = e.child_thread_id "
                        "WHERE e.parent_thread_id = ? AND c.created_at >= ?",
                        (uid, cutoff),
                    ).fetchone()
                    spawns = int(row[0]) if row else 0
                except sqlite3.Error:
                    spawns = None
            elif owner.startswith("antigravity:app:"):
                uid = owner.split("antigravity:app:", 1)[1].strip()
                tr = Path.home() / ".gemini/antigravity/brain" / uid / ".system_generated/logs/transcript.jsonl"
                if tr.is_file():
                    try:
                        # Count invoke_subagent tool calls recorded in transcript
                        txt = tr.read_text(encoding="utf-8", errors="ignore")
                        spawns = txt.count('"toolName":"invoke_subagent"') + txt.count('"name":"invoke_subagent"')
                        if spawns == 0:
                            spawns = txt.count("invoke_subagent")
                    except OSError:
                        spawns = None
            lanes_audit.append({"lane": lid, "owner": owner, "title": title, "spawns24h": spawns})
            if spawns is not None and spawns < 4 and ("思考" in title or "主力" in title):
                low_fanout.append(f"{lid}({spawns})")
    finally:
        if codex_conn is not None:
            codex_conn.close()

    return {
        "hours": hours,
        "lanes": lanes_audit,
        "lowFanoutLanes": low_fanout,
    }


def _check_external_oracle(root_real: Path, max_age_hours: float = 48.0) -> dict[str, Any]:
    oracle_dir = _SCRIPT_DIR.parent.parent / "byte-research" / "scripts"
    if not (oracle_dir / "external_oracle_gate.py").is_file():
        return {"ok": True, "skipped": True, "stale_topics": []}
    if str(oracle_dir) not in sys.path:
        sys.path.insert(0, str(oracle_dir))
    try:
        import external_oracle_gate  # noqa: E402
        return external_oracle_gate.check_freshness(root_real, max_age_hours=max_age_hours)
    except Exception:
        return {"ok": True, "skipped": True, "stale_topics": []}


def _append_action_log(root_real: Path, entry: dict[str, Any]) -> None:
    log_path = root_real / ".byte-os" / "evolve-actions.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def cmd_pulse(
    project: Path,
    cadence_days: float = 1.0,
    force: bool = False,
    event_driven: bool = False,
    event_threshold: int = 3,
    check_update: bool = False,
    auto_apply_update: bool = False,
    auto_apply_safe: bool = False,
    verify_controls: bool = True,
) -> dict[str, Any]:
    root_real = project.resolve()
    state_file = root_real / ".byte-os" / "evolve-state.json"
    proposals_file = root_real / ".byte-os" / "evolve-proposals.json"
    prev = audit_docs.safe_read_json(state_file) or {}
    last_pulse = parse_iso(prev.get("lastPulseAt"))
    now = utc_now()
    since_epoch = last_pulse.timestamp() if last_pulse is not None else 0.0
    new_events_count, recent_events = _scan_recent_events(root_real, since_epoch=since_epoch)

    trigger_reason = "forced" if force else "initial"
    if not force and last_pulse is not None:
        age_days = (now - last_pulse).total_seconds() / 86400.0
        time_due = age_days >= cadence_days
        event_due = event_driven and new_events_count >= max(1, event_threshold)
        if not time_due and not event_due:
            return {
                "ok": True,
                "schema": 1,
                "due": False,
                "status": "not_due",
                "project": str(root_real),
                "lastPulseAt": prev.get("lastPulseAt"),
                "ageDays": round(age_days, 3),
                "cadenceDays": cadence_days,
                "newEventsSinceLastPulse": new_events_count,
                "eventThreshold": event_threshold,
                "pulseCount": int(prev.get("pulseCount", 0)),
            }
        trigger_reason = "event_driven" if (event_due and not time_due) else "cadence_due"

    hygiene = audit_docs.cmd_hygiene(
        root_real,
        check_update_flag=check_update,
        auto_apply_update=auto_apply_update,
        verify_controls=verify_controls,
    )

    locks_dir = root_real / ".byte-os" / "gate-locks"
    lock_results: list[dict[str, Any]] = []
    invalid_locks = 0
    archived_locks: list[str] = []
    if locks_dir.is_dir() and not locks_dir.is_symlink():
        for lf in sorted(locks_dir.glob("*.lock.json")):
            if lf.is_symlink() or not lf.is_file():
                continue
            lr = gate_lock.validate_lock_file(lf)
            if not lr["ok"]:
                if auto_apply_safe:
                    arch_dir = root_real / ".byte-os" / "archive" / "gate-locks"
                    arch_dir.mkdir(parents=True, exist_ok=True)
                    dest = arch_dir / lf.name
                    if dest.exists():
                        dest = arch_dir / f"{lf.stem}.{int(now.timestamp())}.json"
                    shutil.move(str(lf), str(dest))
                    archived_locks.append(str(dest.relative_to(root_real)))
                    _append_action_log(
                        root_real,
                        {
                            "at": utc_now_iso(),
                            "action": "archive_invalid_lock",
                            "from": str(lf.relative_to(root_real)),
                            "to": str(dest.relative_to(root_real)),
                        },
                    )
                    continue
                invalid_locks += 1
            lock_results.append(lr)

    rules_count = len(hygiene.get("rules", {}).get("rules", []) or [])
    lesson_signals = _count_lesson_signals(root_real, recent_events)
    encoded_count = rules_count + len(lock_results)
    stale_lanes = _find_stale_lane_docs(root_real)
    proposals = _mine_evolution_proposals(root_real, recent_events, stale_lanes)
    subagent_audit = _audit_subagent_fanout(root_real)
    if subagent_audit["lowFanoutLanes"]:
        proposals.append({
            "id": "subagent-low-fanout",
            "kind": "low_subagent_fanout",
            "severity": "info",
            "title": f"部分主力思考车道近 24h 子 Agent 扇出偏低：{', '.join(subagent_audit['lowFanoutLanes'])}",
            "evidenceCount": len(subagent_audit["lowFanoutLanes"]),
            "evidence": subagent_audit["lowFanoutLanes"],
            "suggestedAction": "遇到高难架构/统计拐点时自适应扇出 6–10 路正交 Subagent 深思。",
        })
    oracle_freshness = _check_external_oracle(root_real)
    if not oracle_freshness.get("ok") and oracle_freshness.get("stale_topics"):
        proposals.append({
            "id": "external-oracle-stale",
            "kind": "external_oracle_stale",
            "severity": "info",
            "title": f"以下课题超过 48h 未留痕网页先知/Deep Research 咨询：课题 {', '.join(oracle_freshness['stale_topics'])}",
            "evidenceCount": len(oracle_freshness["stale_topics"]),
            "evidence": oracle_freshness["stale_topics"],
            "suggestedAction": "用 external_oracle_gate.py 记录脱敏外部强模型或 Deep Research 建议并分发主力。",
        })
    seminar_triggers = _evaluate_seminar_triggers(root_real)

    actions = list(hygiene.get("recommendedActions", []))
    if invalid_locks > 0:
        actions.append(f"Fix {invalid_locks} invalid/vacuous gate lock(s) under .byte-os/gate-locks/.")
    if lesson_signals > 0 and encoded_count == 0:
        actions.append(
            f"Found {lesson_signals} lesson signal(s) with 0 encoded rules/gate locks; convert recurring bugs to checks."
        )
    for prop in proposals[:4]:
        actions.append(f"[自进化提案] {prop['title']}")
    for trig in seminar_triggers[:3]:
        actions.append(f"[自主研讨触发] {trig['title']} ({trig['kind']})")

    fast_res = fast_router.scan_project(root_real, write_attention=False)
    wd_res = watchdog.check_project(root_real, write_attention=False)
    seminar_attention = [
        {
            "id": f"seminar:{t['dedupeKey']}",
            "source": "self_evolve",
            "severity": "P1" if t["kind"] in ("repeated_hold", "decision_pivot") else "info",
            "kind": "autonomous_seminar_trigger",
            "title": t["title"],
            "detail": t["reason"],
            "suggestRoom": {
                "title": t["title"],
                "members": t.get("recommendedMembers") or [],
                "template": t["reason"],
            },
        }
        for t in seminar_triggers[:5]
    ]
    combined_attention = (
        list(fast_res.get("attentionItems") or [])
        + list(wd_res.get("alerts") or [])
        + seminar_attention
    )
    att_payload = fast_router.merge_attention_items(root_real, combined_attention)

    all_ok = bool(hygiene.get("ok", True)) and invalid_locks == 0
    status = "healthy" if all_ok and not actions and int(att_payload.get("pendingCount", 0)) == 0 else "action_needed"
    pulse_count = int(prev.get("pulseCount", 0)) + 1
    checked_at = utc_now_iso()

    proposals_payload = {
        "schema": 1,
        "updatedAt": checked_at,
        "triggerReason": trigger_reason,
        "newEventsSinceLastPulse": new_events_count,
        "proposalCount": len(proposals),
        "seminarTriggerCount": len(seminar_triggers),
        "proposals": proposals,
        "seminarTriggers": seminar_triggers,
    }
    audit_docs.atomic_write_json(proposals_file, proposals_payload, mode=0o644)

    state = {
        "schema": 1,
        "lastPulseAt": checked_at,
        "triggerReason": trigger_reason,
        "cadenceDays": cadence_days,
        "lastStatus": status,
        "pulseCount": pulse_count,
        "encodedRulesCount": rules_count,
        "gateLocksCount": len(lock_results),
        "archivedInvalidLocksCount": len(archived_locks),
        "lessonSignalsCount": lesson_signals,
        "proposalsCount": len(proposals),
        "staleLaneDocsCount": len(stale_lanes),
        "seminarTriggersCount": len(seminar_triggers),
        "subagentAudit": subagent_audit,
        "oracleFreshness": oracle_freshness,
        "attentionCount": int(att_payload.get("pendingCount", 0)),
        "fastPathBlockedCount": int(fast_res.get("blockedCount", 0)),
        "watchdogAlertCount": int(wd_res.get("alertCount", 0)),
    }
    audit_docs.atomic_write_json(state_file, state, mode=0o644)

    return {
        "ok": all_ok,
        "schema": 1,
        "due": True,
        "triggerReason": trigger_reason,
        "status": status,
        "project": str(root_real),
        "checkedAt": checked_at,
        "pulseCount": pulse_count,
        "cadenceDays": cadence_days,
        "newEventsSinceLastPulse": new_events_count,
        "hygiene": hygiene,
        "gateLocks": {
            "count": len(lock_results),
            "invalidCount": invalid_locks,
            "archivedInvalid": archived_locks,
            "locks": lock_results,
        },
        "subagentAudit": subagent_audit,
        "oracleFreshness": oracle_freshness,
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
            "proposalsCount": len(proposals),
            "staleLaneDocs": stale_lanes,
        },
        "proposalsPath": str(proposals_file.relative_to(root_real)),
        "proposals": proposals,
        "seminarTriggers": seminar_triggers,
        "nextActions": actions,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    pp = sub.add_parser("pulse", help="Run periodic + event-driven zero-token self-evolution pulse.")
    pp.add_argument("--project", type=Path, required=True)
    pp.add_argument("--cadence-days", type=float, default=1.0)
    pp.add_argument("--event-driven", action="store_true", help="Also run when >= --event-threshold new events arrived")
    pp.add_argument("--event-threshold", type=int, default=3)
    pp.add_argument("--force", action="store_true")
    pp.add_argument("--check-update", action="store_true")
    pp.add_argument("--auto-apply-update", action="store_true")
    pp.add_argument("--auto-apply-safe", action="store_true", help="Reversibly archive invalid gate locks & log safe cleanups")
    pp.add_argument("--no-verify-controls", action="store_true")
    pp.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    res = cmd_pulse(
        project=args.project,
        cadence_days=args.cadence_days,
        force=args.force,
        event_driven=args.event_driven,
        event_threshold=args.event_threshold,
        check_update=args.check_update,
        auto_apply_update=args.auto_apply_update,
        auto_apply_safe=args.auto_apply_safe,
        verify_controls=not args.no_verify_controls,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
