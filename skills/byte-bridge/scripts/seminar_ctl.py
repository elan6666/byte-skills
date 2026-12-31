#!/usr/bin/env python3
"""Event-driven autonomous seminar orchestrator for Byte projects.

Enables agents across Antigravity and Codex to autonomously open, reply to, and
close structured technical seminars based on REAL scientific/engineering
inflection points (NOT fixed wall-clock schedules):
  1. `repeated_hold`: same research track gets >= 2 consecutive HOLD verdicts.
  2. `decision_pivot`: an event contains an explicit statistical/architectural
     fork, direction pivot, or pre-registration boundary choice.
  3. `milestone_handoff`: a major execution milestone seals and triggers
     cross-track compute/architecture alignment.
  4. `explicit_request`: any lane explicitly requests a seminar in its event or
     `current.md` via `SEMINAR_REQUEST:` or `needs_seminar: true`.

Every room & post is durably stored in `<project>/.byte-os/seminars/<roomId>.json`
and mirrored atomically into Byte Desktop / Byte Workbench `rooms.sqlite` so the
user immediately sees live multi-agent seminars in Byte App.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SEMINAR_DIR_REL = ".byte-os/seminars"
REGISTRY_FILE = "index.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _now_ms() -> int:
    return int(time.time() * 1000)


def _project_id(root: Path) -> str:
    real = str(root.resolve())
    return hashlib.sha256(real.encode("utf-8")).hexdigest()[:24]


def _discover_room_dbs(root: Path) -> list[Path]:
    """Locate existing Byte Desktop / Byte Workbench rooms.sqlite for this project."""
    pid = _project_id(root)
    home = Path.home()
    candidates = [
        home / "Library/Application Support/Byte/.config/byte-workbench/rooms" / pid / "rooms.sqlite",
        home / ".config/byte-workbench/rooms" / pid / "rooms.sqlite",
    ]
    return [p for p in candidates if p.is_file()]


def _load_program(root: Path) -> dict[str, Any]:
    pfile = root / ".byte-os/program.json"
    if not pfile.is_file():
        raise FileNotFoundError(f"Missing {pfile}")
    return json.loads(pfile.read_text(encoding="utf-8"))


def build_roster(root: Path) -> dict[str, Any]:
    """Build verified actor roster directly from `.byte-os/program.json`."""
    prog = _load_program(root)
    lead = str(prog.get("lead") or "").strip()
    lead_title = str(prog.get("leadTitle") or "项目总控").strip()
    actors_by_id: dict[str, dict[str, Any]] = {}
    alias_to_id: dict[str, str] = {}

    if lead:
        actors_by_id[lead] = {"id": lead, "lane_id": "lead", "label": lead_title, "paused": False}
        for alias in ("lead", "coordinator", "总控", lead.lower()):
            alias_to_id[alias] = lead

    for lane in prog.get("lanes") or []:
        oid = str(lane.get("owner") or "").strip()
        lid = str(lane.get("id") or "").strip()
        title = str(lane.get("title") or lid).strip()
        if not oid:
            continue
        actors_by_id[oid] = {"id": oid, "lane_id": lid, "label": title, "paused": False}
        for alias in (lid.lower(), oid.lower()):
            alias_to_id[alias] = oid
        if ":" in oid:
            short = oid.split(":")[-1].split("-")[0].lower()
            alias_to_id.setdefault(short, oid)

    for prof in prog.get("sessionProfiles") or []:
        oid = str(prof.get("owner") or "").strip()
        if oid in actors_by_id:
            for a in prof.get("aliases") or []:
                alias_to_id.setdefault(str(a).strip().lower(), oid)

    return {
        "lead": lead,
        "actors": actors_by_id,
        "aliases": alias_to_id,
        "program": prog,
    }


def resolve_actor(roster: dict[str, Any], token: str) -> dict[str, Any]:
    raw = str(token or "").strip()
    if raw in roster["actors"]:
        return roster["actors"][raw]
    hit = roster["aliases"].get(raw.lower())
    if hit and hit in roster["actors"]:
        return roster["actors"][hit]
    raise ValueError(f"Unknown active roster actor: {token!r}")


def _seminar_dir(root: Path) -> Path:
    d = root / SEMINAR_DIR_REL
    d.mkdir(parents=True, exist_ok=True)
    return d


def _atomic_write_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(f".tmp-{os.getpid()}-{int(time.time() * 1000)}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _load_index(root: Path) -> dict[str, Any]:
    idx = _seminar_dir(root) / REGISTRY_FILE
    if idx.is_file():
        try:
            data = json.loads(idx.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("rooms"), list):
                return data
        except (OSError, ValueError):
            pass
    return {"schema": 1, "updatedAt": _now_iso(), "rooms": []}


def _save_index(root: Path, index: dict[str, Any]) -> None:
    index["updatedAt"] = _now_iso()
    _atomic_write_json(_seminar_dir(root) / REGISTRY_FILE, index)


def _mirror_create_room(db_path: Path, room_id: str, title: str, creator_id: str, members: list[dict[str, Any]], created_ms: int) -> None:
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    try:
        conn.execute("PRAGMA busy_timeout=4000")
        conn.execute("BEGIN IMMEDIATE")
        exists = conn.execute("SELECT 1 FROM rooms WHERE id = ?", (room_id,)).fetchone()
        if not exists:
            conn.execute(
                "INSERT INTO rooms(id, title, created, creator) VALUES(?, ?, ?, ?)",
                (room_id, title[:96], created_ms, creator_id),
            )
            for m in members:
                conn.execute(
                    "INSERT OR IGNORE INTO members(room, actor, label, fetched) VALUES(?, ?, ?, 0)",
                    (room_id, m["id"], m["label"]),
                )
        conn.execute("COMMIT")
    except sqlite3.Error:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def _mirror_post(db_path: Path, room_id: str, actor_id: str, text: str, mention_id: str | None, reply_to: int | None, at_ms: int) -> int:
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    try:
        conn.execute("PRAGMA busy_timeout=4000")
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT closed FROM rooms WHERE id = ?", (room_id,)).fetchone()
        if not row:
            raise ValueError(f"Room {room_id} not found in {db_path}")
        if row[0] is not None:
            raise ValueError(f"Room {room_id} is already closed")
        # Ensure actor is registered in members (if valid roster member)
        last_seq = conn.execute("SELECT coalesce(max(seq), 0) FROM posts WHERE room = ?", (room_id,)).fetchone()[0]
        seq = int(last_seq) + 1
        conn.execute(
            "INSERT INTO posts(room, seq, actor, text, mention, replyTo, at) VALUES(?, ?, ?, ?, ?, ?, ?)",
            (room_id, seq, actor_id, text[:3000], mention_id, reply_to, at_ms),
        )
        conn.execute(
            "UPDATE members SET fetched = max(fetched, ?) WHERE room = ? AND actor = ?",
            (seq, room_id, actor_id),
        )
        conn.execute("COMMIT")
        return seq
    except sqlite3.Error:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def _mirror_close_room(db_path: Path, room_id: str, summary: str, closed_ms: int) -> bool:
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    try:
        conn.execute("PRAGMA busy_timeout=4000")
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT id, closed FROM rooms WHERE id = ?", (room_id,)).fetchone()
        if not row:
            conn.execute("ROLLBACK")
            return False
        if row[1] is None:
            conn.execute(
                "UPDATE rooms SET closed = ?, summary = ? WHERE id = ?",
                (closed_ms, summary[:2000], room_id),
            )
        conn.execute("COMMIT")
        return True
    except sqlite3.Error:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def _resolve_reframe_mode(root: Path, requested: str | None, *, default_tier: str = "full") -> str:
    req = (requested or "auto").strip().lower()
    if req in ("full", "light", "skip"):
        return req
    try:
        prog = _load_program(root)
        rp = prog.get("reframePolicy")
        if isinstance(rp, dict) and rp.get("enabled") is False:
            return "skip"
    except Exception:
        pass
    return default_tier


def _resolve_attached_skills(root: Path, slot: str = "seminar_open") -> list[str]:
    import sys

    rf_scripts = Path(__file__).resolve().parents[2] / "byte-reframe" / "scripts"
    try:
        if rf_scripts.is_dir() and str(rf_scripts) not in sys.path:
            sys.path.insert(0, str(rf_scripts))
        import skill_hooks  # noqa: E402

        res = skill_hooks.resolve_hooks(root)
        return [s for s in (res.get("overlays") or {}).get(slot, []) if s]
    except Exception:
        return []


def _attach_reframe_prompt(
    text: str,
    mode: str,
    *,
    is_round: bool = False,
    attached_skills: list[str] | None = None,
) -> str:
    clean = text.strip()
    skills_tag = f" | 挂载领域技能: {', '.join(attached_skills)}" if attached_skills else ""
    if mode not in ("full", "light"):
        if not skills_tag:
            return clean[:3000]
        suffix = f"\n\n[挂载领域技能: {', '.join(attached_skills or [])}]"
        return (clean + suffix) if len(clean) + len(suffix) <= 3000 else clean[:3000]
    if re.search(r"(reframe|反迎合|mece|自主抉择|证伪|external judge)", clean, re.I):
        if attached_skills and "挂载领域技能" not in clean:
            suffix = f"\n\n[挂载领域技能: {', '.join(attached_skills)}]"
            if len(clean) + len(suffix) <= 3000:
                return clean + suffix
        return clean[:3000]
    suffix = (
        f"\n\n[Reframe:full | 自主抉择{skills_tag}] 请按反迎合前提审计→MECE 维度→最原始材料与外部裁判标准互评，并在既有授权边界内直接拍板收口，无需退回请示用户。"
        if mode == "full" and not is_round
        else f"\n\n[Reframe:{mode} | 收口自检{skills_tag}] 请直指关键假设与可证伪外部裁判，优先自主拍板收敛。"
    )
    if len(clean) + len(suffix) <= 3000:
        return clean + suffix
    return clean[:3000]


def _record_seminar_decision(root: Path, record: dict[str, Any], clean_summary: str) -> bool:
    ledger = root / ".byte-os" / "decisions.tsv"
    if not ledger.is_file():
        return False
    mode = str(record.get("reframeMode") or "full")
    room_id = str(record.get("roomId") or "seminar")
    title = str(record.get("title") or room_id)
    evidence = f".byte-os/seminars/{room_id}.json"
    import sys

    wf_scripts = Path(__file__).resolve().parents[2] / "byte-workflow" / "scripts"
    try:
        if wf_scripts.is_dir() and str(wf_scripts) not in sys.path:
            sys.path.insert(0, str(wf_scripts))
        import decision_log  # noqa: E402

        decision_log.append_row(
            ledger,
            phase="seminar",
            source=f"seminar:{room_id[:8]}",
            decision=f"研讨收口（{title}）：{clean_summary}",
            why="授权边界内研讨自主抉择闭环入账",
            evidence=evidence,
            result="adopted",
            reframe=mode if mode in ("light", "full") else "none",
            decided_by="seminar",
        )
        return True
    except Exception:
        return False


def open_seminar(
    root: Path,
    *,
    actor: str,
    title: str,
    members: list[str],
    trigger: str = "autonomous",
    opening: str,
    dedupe_key: str = "",
    source_events: list[str] | None = None,
    mention: str | None = None,
    reframe: str = "auto",
    extra_dbs: list[Path] | None = None,
) -> dict[str, Any]:
    """Open a new autonomous seminar room and post its opening brief."""
    roster = build_roster(root)
    creator = resolve_actor(roster, actor)
    resolved_members: list[dict[str, Any]] = []
    seen: set[str] = set()
    for tok in [creator["id"], *members]:
        m = resolve_actor(roster, tok)
        if m["id"] not in seen:
            seen.add(m["id"])
            resolved_members.append(m)
    if len(resolved_members) < 2:
        raise ValueError("Seminar requires at least 2 distinct active members")

    mention_id = None
    if mention:
        m_act = resolve_actor(roster, mention)
        if m_act["id"] not in seen:
            raise ValueError("Mentioned member must be in the seminar room")
        mention_id = m_act["id"]

    index = _load_index(root)
    if dedupe_key:
        for existing in index["rooms"]:
            if existing.get("dedupeKey") == dedupe_key and not existing.get("closed"):
                return {"ok": True, "reused": True, "roomId": existing["roomId"], "title": existing["title"]}

    room_id = str(uuid.uuid4())
    created_ms = _now_ms()
    reframe_mode = _resolve_reframe_mode(root, reframe, default_tier="full")
    attached_skills = _resolve_attached_skills(root, "seminar_open")
    clean_title = title.strip()[:96]
    clean_opening = _attach_reframe_prompt(
        opening,
        reframe_mode,
        is_round=False,
        attached_skills=attached_skills,
    )
    if not clean_title or not clean_opening:
        raise ValueError("Title and opening message must be non-empty")

    dbs = extra_dbs if extra_dbs is not None else _discover_room_dbs(root)
    synced_dbs: list[str] = []
    seq = 1
    for db in dbs:
        _mirror_create_room(db, room_id, clean_title, creator["id"], resolved_members, created_ms)
        seq = _mirror_post(db, room_id, creator["id"], clean_opening, mention_id, None, created_ms)
        synced_dbs.append(str(db))

    record = {
        "schema": 1,
        "roomId": room_id,
        "title": clean_title,
        "trigger": trigger.strip() or "autonomous",
        "reframeMode": reframe_mode,
        "attachedSkills": attached_skills,
        "dedupeKey": dedupe_key.strip() or None,
        "sourceEvents": source_events or [],
        "createdAt": _now_iso(),
        "createdMs": created_ms,
        "creator": creator["id"],
        "moderator": creator["id"],
        "round": 1,
        "maxRounds": 3,
        "pendingSpeakers": [],
        "dispatches": [],
        "closed": False,
        "closedAt": None,
        "summary": None,
        "members": [{"id": m["id"], "laneId": m["lane_id"], "label": m["label"]} for m in resolved_members],
        "posts": [
            {
                "seq": seq,
                "actor": creator["id"],
                "laneId": creator["lane_id"],
                "label": creator["label"],
                "text": clean_opening,
                "mention": mention_id,
                "replyTo": None,
                "atMs": created_ms,
                "atIso": _now_iso(),
            }
        ],
    }
    _atomic_write_json(_seminar_dir(root) / f"{room_id}.json", record)
    index["rooms"].append({
        "roomId": room_id,
        "title": clean_title,
        "trigger": record["trigger"],
        "dedupeKey": record["dedupeKey"],
        "createdAt": record["createdAt"],
        "closed": False,
        "postCount": 1,
    })
    _save_index(root, index)
    return {
        "ok": True,
        "reused": False,
        "roomId": room_id,
        "title": clean_title,
        "seq": seq,
        "syncedDbs": synced_dbs,
    }


def reply_seminar(
    root: Path,
    *,
    room_id: str,
    actor: str,
    text: str,
    mention: str | None = None,
    reply_to: int | None = None,
    extra_dbs: list[Path] | None = None,
) -> dict[str, Any]:
    """Post an authentic reply from a roster member into an open seminar."""
    roster = build_roster(root)
    speaker = resolve_actor(roster, actor)
    clean_text = text.strip()[:3000]
    if not clean_text:
        raise ValueError("Reply text must be non-empty")

    rec_path = _seminar_dir(root) / f"{room_id}.json"
    record = json.loads(rec_path.read_text(encoding="utf-8")) if rec_path.is_file() else None
    if record and record.get("closed"):
        raise ValueError(f"Seminar {room_id} is closed")

    mention_id = None
    if mention:
        mention_id = resolve_actor(roster, mention)["id"]

    at_ms = _now_ms()
    dbs = extra_dbs if extra_dbs is not None else _discover_room_dbs(root)
    synced_dbs: list[str] = []
    seq: int | None = None
    for db in dbs:
        # Make sure the speaker is a member if room exists in SQLite
        conn = sqlite3.connect(str(db), timeout=5.0)
        try:
            exists = conn.execute("SELECT 1 FROM rooms WHERE id = ?", (room_id,)).fetchone()
            if exists:
                conn.execute(
                    "INSERT OR IGNORE INTO members(room, actor, label, fetched) VALUES(?, ?, ?, 0)",
                    (room_id, speaker["id"], speaker["label"]),
                )
                conn.commit()
        finally:
            conn.close()
        seq = _mirror_post(db, room_id, speaker["id"], clean_text, mention_id, reply_to, at_ms)
        synced_dbs.append(str(db))

    if record is not None:
        next_seq = seq if seq is not None else (len(record.get("posts") or []) + 1)
        if not any(m["id"] == speaker["id"] for m in record.get("members") or []):
            record.setdefault("members", []).append({
                "id": speaker["id"],
                "laneId": speaker["lane_id"],
                "label": speaker["label"],
            })
        record.setdefault("posts", []).append({
            "seq": next_seq,
            "actor": speaker["id"],
            "laneId": speaker["lane_id"],
            "label": speaker["label"],
            "text": clean_text,
            "mention": mention_id,
            "replyTo": reply_to,
            "atMs": at_ms,
            "atIso": _now_iso(),
        })
        pending = [
            p for p in (record.get("pendingSpeakers") or [])
            if p not in (speaker["lane_id"], speaker["id"])
        ]
        record["pendingSpeakers"] = pending
        _atomic_write_json(rec_path, record)
        index = _load_index(root)
        for item in index["rooms"]:
            if item.get("roomId") == room_id:
                item["postCount"] = len(record["posts"])
                item["round"] = int(record.get("round") or 1)
                item["pendingSpeakers"] = list(pending)
        _save_index(root, index)
        seq = next_seq

    return {
        "ok": True,
        "roomId": room_id,
        "seq": seq,
        "actor": speaker["id"],
        "label": speaker["label"],
        "syncedDbs": synced_dbs,
    }


def close_seminar(
    root: Path,
    *,
    room_id: str,
    summary: str,
    record_decision: bool = True,
    extra_dbs: list[Path] | None = None,
) -> dict[str, Any]:
    """Close an existing seminar (both local archive and Byte Desktop rooms.sqlite)."""
    clean_summary = summary.strip()[:2000]
    if not clean_summary:
        raise ValueError("Closing summary is required")
    closed_ms = _now_ms()
    dbs = extra_dbs if extra_dbs is not None else _discover_room_dbs(root)
    synced_dbs: list[str] = []
    for db in dbs:
        if _mirror_close_room(db, room_id, clean_summary, closed_ms):
            synced_dbs.append(str(db))

    rec_path = _seminar_dir(root) / f"{room_id}.json"
    recorded_decision = False
    if rec_path.is_file():
        record = json.loads(rec_path.read_text(encoding="utf-8"))
        record["closed"] = True
        record["closedAt"] = _now_iso()
        record["summary"] = clean_summary
        _atomic_write_json(rec_path, record)
        if record_decision:
            recorded_decision = _record_seminar_decision(root, record, clean_summary)

    index = _load_index(root)
    for item in index["rooms"]:
        if item.get("roomId") == room_id:
            item["closed"] = True
    _save_index(root, index)

    return {
        "ok": True,
        "roomId": room_id,
        "closed": True,
        "recordedDecision": recorded_decision,
        "syncedDbs": synced_dbs,
    }


def _recent_lane_events(
    root: Path,
    prog: dict[str, Any],
    max_age_hours: float = 18.0,
    since_ts: float = 0.0,
) -> list[dict[str, Any]]:
    cutoff = max(since_ts, time.time() - max_age_hours * 3600.0)
    out: list[dict[str, Any]] = []
    for lane in prog.get("lanes") or []:
        lid = str(lane.get("id") or "")
        ldir = str(lane.get("dir") or "")
        if not ldir:
            continue
        ev_dir = root / ldir / "events"
        if not ev_dir.is_dir():
            continue
        for p in sorted(ev_dir.glob("[!.]*.md"), key=lambda x: x.stat().st_mtime, reverse=True)[:10]:
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_mtime < cutoff:
                continue
            try:
                head = p.read_text(encoding="utf-8", errors="ignore")[:4000]
            except OSError:
                head = ""
            out.append({
                "lane": lid,
                "id": p.stem,
                "path": str(p.relative_to(root)),
                "mtime": st.st_mtime,
                "head": head,
            })
    out.sort(key=lambda x: x["mtime"], reverse=True)
    return out


def evaluate_triggers(root: Path, max_age_hours: float = 12.0, since_ts: float = 0.0) -> dict[str, Any]:
    """Zero-token event-driven detector for autonomous seminar triggers (never clock-based)."""
    roster = build_roster(root)
    prog = roster["program"]
    index = _load_index(root)
    handled_keys = {r.get("dedupeKey") for r in index["rooms"] if r.get("dedupeKey")}
    handled_keys.update(index.get("dismissedKeys") or [])
    covered_sources: set[str] = set()
    for r in index["rooms"]:
        rec_path = _seminar_dir(root) / f"{r.get('roomId')}.json"
        if rec_path.is_file():
            try:
                rec = json.loads(rec_path.read_text(encoding="utf-8"))
                covered_sources.update(rec.get("sourceEvents") or [])
            except (OSError, ValueError):
                pass

    events = _recent_lane_events(root, prog, max_age_hours=max_age_hours, since_ts=since_ts)
    triggers: list[dict[str, Any]] = []

    def _pick_members(candidates: list[str]) -> list[str]:
        picked: list[str] = []
        seen_ids: set[str] = set()
        for c in candidates:
            if c in roster["aliases"]:
                oid = roster["aliases"][c]
                if oid not in seen_ids:
                    seen_ids.add(oid)
                    picked.append(roster["actors"][oid]["lane_id"])
        return picked

    # 1. Explicit agent-initiated seminar requests (`SEMINAR_REQUEST:` or `needs_seminar: true`)
    for ev in events:
        if ev["path"] in covered_sources:
            continue
        m = re.search(r"(?:SEMINAR_REQUEST\s*[:：]\s*(.+)|needs_seminar\s*:\s*true)", ev["head"], re.IGNORECASE)
        if m:
            key = f"explicit:{ev['id']}"
            if key not in handled_keys:
                topic = (m.group(1) or f"{ev['lane']} 发起专题研讨 ({ev['id']})").strip()[:80]
                triggers.append({
                    "kind": "explicit_request",
                    "dedupeKey": key,
                    "title": topic,
                    "sourceEvent": ev["path"],
                    "initiator": ev["lane"],
                    "recommendedMembers": _pick_members(["lead", ev["lane"]]),
                    "reason": f"{ev['lane']} 在 {ev['id']} 中主动请求召开研讨",
                })

    # 2. Statistical/method decision pivot in editor reviews (二选一 / 撤回保证 / 换向 / 立项)
    pivot_re = re.compile(r"(二选一|撤回.*保证|否决|换向|改道|收窄为开发描述|HOLD.*两件事|最短复签路径)")
    for ev in events:
        if ev["lane"] != "editor" or ev["path"] in covered_sources:
            continue
        if pivot_re.search(ev["head"]):
            key = f"pivot:{ev['id']}"
            if key not in handled_keys:
                is_t3 = bool(re.search(r"(课题\s*3|-t3-|v10\.0|stage0)", ev["head"] + " " + ev["id"], re.IGNORECASE))
                is_t1 = bool(re.search(r"(课题\s*1|-t1-|v20\.0|state|scgpt)", ev["head"] + " " + ev["id"], re.IGNORECASE))
                cands = ["lead", "editor"]
                if is_t3:
                    cands.extend(["t3", "t8", "thinker8"])
                if is_t1:
                    cands.extend(["ag", "t7", "thinker7"])
                first_line = ev["head"].splitlines()[0].lstrip("# ").strip() if ev["head"] else ev["id"]
                triggers.append({
                    "kind": "decision_pivot",
                    "dedupeKey": key,
                    "title": f"拐点研讨 · {first_line[:68]}",
                    "sourceEvent": ev["path"],
                    "initiator": "lead",
                    "recommendedMembers": _pick_members(cands),
                    "reason": f"独立编辑 {ev['id']} 出现统计/方法边界重大拐点，需相关主力与搭档对齐路线",
                })

    # 3. Repeated HOLD on same topic (>= 2 recent editor HOLDs on same track)
    topic_holds: dict[str, list[dict[str, Any]]] = {"t1": [], "t3": []}
    for ev in events:
        if ev["lane"] != "editor" or ev["path"] in covered_sources:
            continue
        if "HOLD" in ev["head"]:
            if re.search(r"(课题\s*3|-t3-)", ev["head"] + " " + ev["id"], re.IGNORECASE):
                topic_holds["t3"].append(ev)
            elif re.search(r"(课题\s*1|-t1-)", ev["head"] + " " + ev["id"], re.IGNORECASE):
                topic_holds["t1"].append(ev)
    for tk, holds in topic_holds.items():
        if len(holds) >= 2:
            latest_pair = sorted([h["id"] for h in holds[:2]])
            key = f"repeated_hold:{tk}:{latest_pair[-1]}"
            if key not in handled_keys:
                cands = ["lead", "editor"] + (["ag", "t7", "thinker7"] if tk == "t1" else ["t3", "t8", "thinker8"])
                triggers.append({
                    "kind": "repeated_hold",
                    "dedupeKey": key,
                    "title": f"{'课题 1' if tk == 't1' else '课题 3'} 连续 HOLD 根因会诊 ({latest_pair[-1][:16]})",
                    "sourceEvent": holds[0]["path"],
                    "initiator": "lead",
                    "recommendedMembers": _pick_members(cands),
                    "reason": f"近期连续 {len(holds)} 轮审稿仍为 HOLD（最新 {holds[0]['id']}），触发双主力交叉会诊",
                })

    # 4. Major sealed execution milestone (SEALED / 首折 / 封存)
    for ev in events:
        if ev["lane"] == "editor" or ev["path"] in covered_sources:
            continue
        if re.search(r"(SEALED_FIRST_FOLD|首折.*封存|全绿完训封存|里程碑封存)", ev["head"]):
            key = f"milestone:{ev['id']}"
            if key not in handled_keys:
                cands = ["lead", ev["lane"], "editor"]
                if ev["lane"] in ("t7", "thinker7", "ag"):
                    cands.extend(["ag", "t7", "thinker7"])
                elif ev["lane"] in ("t8", "thinker8", "t3"):
                    cands.extend(["t3", "t8", "thinker8"])
                triggers.append({
                    "kind": "milestone_handoff",
                    "dedupeKey": key,
                    "title": f"实卡里程碑协同研讨 · {ev['id']}",
                    "sourceEvent": ev["path"],
                    "initiator": ev["lane"],
                    "recommendedMembers": _pick_members(cands),
                    "reason": f"{ev['lane']} 完成重大实卡封存 {ev['id']}，触发后续全折/算力与并行线排期对齐",
                })

    active_lanes = sorted({ev["lane"] for ev in events if ev.get("lane") and ev["lane"] != "editor"})
    if len(active_lanes) >= 2:
        roster = build_roster(root)
        participants = list(active_lanes)
        try:
            resolve_actor(roster, "editor")
            if "editor" not in participants:
                participants.append("editor")
        except Exception:
            pass
        dedupe = f"cross_topic:{':'.join(active_lanes)}"
        already_open = any(
            not r.get("closed") and r.get("dedupeKey") == dedupe
            for r in index.get("rooms", [])
        )
        if not already_open:
            triggers.append({
                "kind": "cross_topic_exchange",
                "trigger": "cross_topic_exchange",
                "dedupeKey": dedupe,
                "title": f"跨轨道协同高频研讨 ({', '.join(participants)})",
                "reason": "各轨道围绕近期事件中的交叉发现、口径对比与反例边界展开高频互评。",
                "members": participants,
                "recommendedMembers": participants,
                "sourceEvents": [ev["path"] for ev in events if ev.get("lane") in active_lanes][:4],
                "suggestedOpening": "各轨道围绕近期事件中的交叉发现、口径对比与反例边界展开高频互评。",
            })
    # 5. Governance / doc churn without new empirical or build evidence (>= 2 recent worker events)
    non_editor_events = [ev for ev in events if ev.get("lane") != "editor"]
    gov_re = re.compile(r"(协调|规则|治理|policy|skill|reframe|governance|handoff|文档|同步)", re.I)
    emp_re = re.compile(r"(实跑|实测|sha256|loss|mse|accuracy|pytest|benchmark|fold|gpu|metric|实验结果)", re.I)
    stall_hits = [
        ev for ev in non_editor_events[:4]
        if gov_re.search(ev.get("head") or "") and not emp_re.search(ev.get("head") or "")
    ]
    if len(stall_hits) >= 2:
        key = f"stall:{':'.join(sorted(ev['id'] for ev in stall_hits[:2]))}"
        if key not in handled_keys:
            triggers.append({
                "kind": "governance_stall",
                "trigger": "governance_stall",
                "dedupeKey": key,
                "title": "连续治理停滞纠偏研讨（缺新实证/构建产出）",
                "sourceEvent": stall_hits[0]["path"],
                "initiator": "lead",
                "recommendedMembers": _pick_members(["lead", *[ev["lane"] for ev in stall_hits[:2]]]),
                "reason": f"近期连续 {len(stall_hits)} 条非审稿事件偏治理/文档而无新增实证产出，自动触发 Full Reframe 与自主抉择破局。",
            })

    for trig in triggers:
        tkind = trig.get("kind") or ""
        trig.setdefault(
            "recommendedReframe",
            "full" if tkind in ("decision_pivot", "repeated_hold", "governance_stall", "cross_topic_exchange") else "light",
        )
        trig.setdefault("autonomousDecision", True)

    return {
        "ok": True,
        "triggerCount": len(triggers),
        "triggers": triggers,
        "activeSeminars": [r for r in index["rooms"] if not r.get("closed")],
    }


def list_seminars(root: Path) -> dict[str, Any]:
    """List seminars from both local `.byte-os/seminars` and live Byte Desktop SQLite."""
    index = _load_index(root)
    live_rooms: list[dict[str, Any]] = []
    dbs = _discover_room_dbs(root)
    if dbs:
        conn = sqlite3.connect(f"file:{dbs[0]}?mode=ro", uri=True, timeout=2.0)
        try:
            for rid, title, created, creator, closed, summary in conn.execute(
                "SELECT id, title, created, creator, closed, summary FROM rooms ORDER BY rowid DESC"
            ).fetchall():
                cnt = conn.execute("SELECT count(*) FROM posts WHERE room = ?", (rid,)).fetchone()[0]
                mems = [r[0] for r in conn.execute("SELECT actor FROM members WHERE room = ?", (rid,)).fetchall()]
                live_rooms.append({
                    "roomId": rid,
                    "title": title,
                    "creator": creator,
                    "closed": closed is not None,
                    "postCount": cnt,
                    "members": mems,
                })
        finally:
            conn.close()
    return {"ok": True, "indexed": index["rooms"], "live": live_rooms}


def read_seminar(root: Path, *, room_id: str, after_seq: int = 0) -> dict[str, Any]:
    """Read posts in a seminar room strictly after `after_seq`."""
    rec_path = root / SEMINAR_DIR_REL / f"{room_id}.json"
    if not rec_path.is_file():
        return {"ok": False, "error": f"Seminar room not found: {room_id}", "roomId": room_id, "posts": []}
    record = json.loads(rec_path.read_text(encoding="utf-8"))
    all_posts = record.get("posts") or []
    filtered = [p for p in all_posts if int(p.get("seq") or 0) > int(after_seq)]
    return {
        "ok": True,
        "roomId": room_id,
        "title": record.get("title"),
        "closed": bool(record.get("closed")),
        "round": int(record.get("round") or 1),
        "maxRounds": int(record.get("maxRounds") or 3),
        "pendingSpeakers": list(record.get("pendingSpeakers") or []),
        "totalPosts": len(all_posts),
        "posts": filtered,
    }


def dispatch_round(
    root: Path,
    *,
    room_id: str,
    targets: list[str],
    prompt: str,
    actor: str = "lead",
    max_rounds: int | None = None,
    reframe: str = "auto",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Moderator posts guidance into a room and dispatches each target via Bridge."""
    import subprocess
    import sys

    rec_path = root / SEMINAR_DIR_REL / f"{room_id}.json"
    if not rec_path.is_file():
        raise FileNotFoundError(f"Seminar room not found: {room_id}")
    record = json.loads(rec_path.read_text(encoding="utf-8"))
    if record.get("closed"):
        return {"ok": False, "error": "seminar_closed", "roomId": room_id}

    cap = int(max_rounds) if max_rounds is not None else int(record.get("maxRounds") or 3)
    prev_dispatches = record.get("dispatches") or []
    next_round = 1 if not prev_dispatches else (int(record.get("round") or 1) + 1)
    if next_round > cap:
        return {
            "ok": False,
            "error": "max_rounds_reached",
            "roomId": room_id,
            "round": int(record.get("round") or 1),
            "maxRounds": cap,
        }

    roster = build_roster(root)
    if len(targets) == 1 and targets[0] == "all":
        mod_id = str(record.get("moderator") or record.get("creator") or "")
        resolved_targets = []
        for m in record.get("members") or []:
            mid = str(m.get("id") or "")
            if mid and mid != mod_id:
                tok = str(m.get("laneId") or mid)
                resolved_targets.append(resolve_actor(roster, tok))
    else:
        resolved_targets = [resolve_actor(roster, t) for t in targets]

    default_tier = "full" if next_round >= 2 else "light"
    reframe_mode = _resolve_reframe_mode(root, reframe, default_tier=default_tier)
    attached_skills = _resolve_attached_skills(root, "seminar_open")
    clean_prompt = _attach_reframe_prompt(
        prompt,
        reframe_mode,
        is_round=True,
        attached_skills=attached_skills,
    )
    guide_text = f"[Round {next_round}/{cap}] {clean_prompt}"
    post_res = reply_seminar(root, room_id=room_id, actor=actor, text=guide_text)
    record = json.loads(rec_path.read_text(encoding="utf-8"))
    record["round"] = next_round
    record["maxRounds"] = cap
    record["reframeMode"] = reframe_mode
    if attached_skills:
        record["attachedSkills"] = attached_skills

    script_self = Path(__file__).resolve()
    bridge_py = script_self.parent / "bridge.py"
    pending = list(record.get("pendingSpeakers") or [])
    dispatch_results: list[dict[str, Any]] = []

    for tgt in resolved_targets:
        lane_id = str(tgt["lane_id"])
        oid = str(tgt["id"])
        if lane_id not in pending:
            pending.append(lane_id)
        reply_cmd = (
            f'python3 -B "{script_self}" reply --project "{root}" '
            f'--room "{room_id}" --actor "{lane_id}" --text "<你的简明学术互评/反例/建议>"'
        )
        msg = (
            f"【研讨间 Round {next_round}/{cap} 派发 · {record.get('title')}】\n"
            f"Room: {room_id}\n"
            f"议题：{prompt.strip()}\n"
            f"请用下方命令直接回帖参与互评（完成后无需人工确认）：\n{reply_cmd}"
        )
        status = "dry_run" if dry_run else "local_pending"
        delivery_id = None
        if not dry_run and oid.startswith("codex:") and bridge_py.is_file():
            short_id = oid.split(":")[-1].split("-")[0]
            try:
                proc = subprocess.run(
                    [sys.executable, "-B", str(bridge_py), "exec", "say", short_id, msg, "--wait=0", "--json"],
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    data = json.loads(proc.stdout)
                    status = "dispatched" if data.get("ok", True) else "bridge_error"
                    delivery_id = data.get("deliveryId") or data.get("delivery") or data.get("id")
                else:
                    status = f"bridge_rc_{proc.returncode}"
            except Exception as exc:
                status = f"bridge_exc:{exc}"
        dispatch_results.append({
            "actor": lane_id,
            "id": oid,
            "round": next_round,
            "status": status,
            "deliveryId": delivery_id,
            "replyCmd": reply_cmd,
        })

    record["pendingSpeakers"] = pending
    record.setdefault("dispatches", []).append({
        "round": next_round,
        "atIso": _now_iso(),
        "prompt": prompt.strip(),
        "targets": [d["actor"] for d in dispatch_results],
        "dryRun": bool(dry_run),
        "results": dispatch_results,
    })
    _atomic_write_json(rec_path, record)
    index = _load_index(root)
    for item in index["rooms"]:
        if item.get("roomId") == room_id:
            item["round"] = next_round
            item["maxRounds"] = cap
            item["pendingSpeakers"] = list(pending)
            item["postCount"] = len(record.get("posts") or [])
    _save_index(root, index)

    return {
        "ok": True,
        "roomId": room_id,
        "round": next_round,
        "maxRounds": cap,
        "guideSeq": post_res.get("seq"),
        "pendingSpeakers": pending,
        "dispatches": dispatch_results,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ev = sub.add_parser("evaluate", help="Evaluate zero-token event-driven seminar triggers")
    p_ev.add_argument("--project", default=".")
    p_ev.add_argument("--max-age-hours", type=float, default=12.0)
    p_ev.add_argument("--since-ts", type=float, default=0.0, help="Only evaluate lane events newer than this epoch")
    p_ev.add_argument("--json", action="store_true")

    p_ls = sub.add_parser("list", help="List seminars")
    p_ls.add_argument("--project", default=".")
    p_ls.add_argument("--json", action="store_true")

    p_op = sub.add_parser("open", help="Open a new seminar room")
    p_op.add_argument("--project", default=".")
    p_op.add_argument("--actor", required=True, help="Initiator lane_id or endpoint (e.g. lead, ag, t3, thinker7)")
    p_op.add_argument("--title", required=True)
    p_op.add_argument("--members", nargs="+", required=True, help="Participant lane_ids or endpoints")
    p_op.add_argument("--trigger", default="autonomous")
    p_op.add_argument("--dedupe-key", default="")
    p_op.add_argument("--source-event", action="append", default=[])
    p_op.add_argument("--mention", default=None)
    p_op.add_argument("--reframe", choices=("auto", "full", "light", "skip"), default="auto")
    p_op.add_argument("--opening", required=True)

    p_rp = sub.add_parser("reply", help="Post an authentic reply into an open seminar")
    p_rp.add_argument("--project", default=".")
    p_rp.add_argument("--room", required=True, help="Room UUID")
    p_rp.add_argument("--actor", required=True)
    p_rp.add_argument("--text", required=True)
    p_rp.add_argument("--mention", default=None)
    p_rp.add_argument("--reply-to", type=int, default=None)

    p_cl = sub.add_parser("close", help="Close a seminar with a summary")
    p_cl.add_argument("--project", default=".")
    p_cl.add_argument("--room", required=True)
    p_cl.add_argument("--summary", required=True)
    p_cl.add_argument("--no-record-decision", action="store_true")

    p_rd = sub.add_parser("read", help="Read posts in a seminar room")
    p_rd.add_argument("--project", default=".")
    p_rd.add_argument("--room", required=True)
    p_rd.add_argument("--after-seq", type=int, default=0)

    p_dp = sub.add_parser("dispatch-round", help="Moderator dispatches a high-frequency seminar round to target chats")
    p_dp.add_argument("--project", default=".")
    p_dp.add_argument("--room", required=True)
    p_dp.add_argument("--actor", default="lead")
    p_dp.add_argument("--targets", nargs="+", required=True)
    p_dp.add_argument("--prompt", required=True)
    p_dp.add_argument("--max-rounds", type=int, default=None)
    p_dp.add_argument("--reframe", choices=("auto", "full", "light", "skip"), default="auto")
    p_dp.add_argument("--dry-run", action="store_true")

    args = ap.parse_args()
    root = Path(args.project).resolve()

    if args.cmd == "evaluate":
        out = evaluate_triggers(root, max_age_hours=args.max_age_hours, since_ts=args.since_ts)
    elif args.cmd == "list":
        out = list_seminars(root)
    elif args.cmd == "open":
        out = open_seminar(
            root,
            actor=args.actor,
            title=args.title,
            members=args.members,
            trigger=args.trigger,
            opening=args.opening,
            dedupe_key=args.dedupe_key,
            source_events=args.source_event,
            mention=args.mention,
            reframe=args.reframe,
        )
    elif args.cmd == "reply":
        out = reply_seminar(
            root,
            room_id=args.room,
            actor=args.actor,
            text=args.text,
            mention=args.mention,
            reply_to=args.reply_to,
        )
    elif args.cmd == "close":
        out = close_seminar(
            root,
            room_id=args.room,
            summary=args.summary,
            record_decision=not args.no_record_decision,
        )
    elif args.cmd == "read":
        out = read_seminar(root, room_id=args.room, after_seq=args.after_seq)
    elif args.cmd == "dispatch-round":
        out = dispatch_round(
            root,
            room_id=args.room,
            targets=args.targets,
            prompt=args.prompt,
            actor=args.actor,
            max_rounds=args.max_rounds,
            reframe=args.reframe,
            dry_run=args.dry_run,
        )
    else:
        raise ValueError(args.cmd)

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
