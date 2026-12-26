#!/usr/bin/env python3
"""Zero-token per-harness quota guard and automatic pause/resume controller.

Works for any Byte-enabled project. Stores configuration and runtime pause
state in `<project>/.byte-os/quota-guard.json` (schema v1).

When enabled and any harness reports `currentRemainingPct <= minRemainingPct`:
  - Marks `pauseState.paused = true` with exact breach details.
  - Atomically transitions `.byte-os/program.json` from `active` to `paused`,
    recording `programPausedByGuard = true` so it can safely resume later
    without ever overriding a manual user pause.
"""

from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

HARNESS_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
ALLOWED_ACTIONS = {"pause_all", "pause_harness_and_failover"}
ALLOWED_FAILOVER_ACTIONS = {"activate_and_handover", "absorb_into_active", "pause_only"}
DEFAULT_HARNESSES = {
    "codex": 20.0,
    "antigravity": 50.0,
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _safe_read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file() or path.is_symlink():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _safe_atomic_write_json(path: Path, data: dict[str, Any], mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def _validate_harness(name: str) -> str:
    clean = str(name or "").strip().lower()
    if not HARNESS_RE.match(clean):
        raise ValueError(f"Invalid harness name: {name!r}")
    return clean


def _validate_pct(val: Any) -> float:
    try:
        num = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid percentage value: {val!r}") from exc
    if num != num or num < 0.0 or num > 100.0:
        raise ValueError(f"Percentage must be within 0..100, got {val!r}")
    return round(num, 2)


def _validate_target_session(val: Any) -> str:
    clean = str(val or "").strip()
    if not clean or len(clean) > 128:
        raise ValueError(f"Invalid target session: {val!r}")
    return clean


def _validate_handoff_doc(val: Any) -> str | None:
    if val is None:
        return None
    clean = str(val).strip()
    if not clean:
        return None
    if len(clean) > 256:
        raise ValueError(f"Handoff doc path too long: {val!r}")
    parts = Path(clean).parts
    if ".." in parts:
        raise ValueError(f"Handoff doc path must not contain '..': {val!r}")
    return clean


def _normalize_fallback(fb: Any) -> dict[str, Any] | None:
    if not isinstance(fb, dict):
        return None
    target_session = str(fb.get("targetSession") or "").strip()
    if not target_session:
        return None
    try:
        trig = _validate_pct(fb.get("triggerPct", 0.0))
    except ValueError:
        trig = 0.0
    return {
        "triggerPct": trig,
        "targetSession": target_session,
        "targetLabel": str(fb.get("targetLabel") or "").strip() or None,
        "handoffDoc": str(fb.get("handoffDoc") or "").strip() or None,
        "activated": bool(fb.get("activated", False)),
        "activatedAt": str(fb.get("activatedAt")).strip() if fb.get("activatedAt") else None,
        "reason": str(fb.get("reason")).strip() if fb.get("reason") else None,
    }


def _collect_active_fallbacks(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    active: list[dict[str, Any]] = []
    for h_name, info in sorted((cfg.get("harnesses") or {}).items()):
        if not isinstance(info, dict):
            continue
        fb = _normalize_fallback(info.get("fallback"))
        if fb and fb["activated"]:
            active.append(
                {
                    "harness": h_name,
                    "targetSession": fb["targetSession"],
                    "targetLabel": fb["targetLabel"],
                    "handoffDoc": fb["handoffDoc"],
                    "triggerPct": fb["triggerPct"],
                    "activatedAt": fb["activatedAt"],
                    "reason": fb["reason"],
                }
            )
    return active


def _normalize_failover_route(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    from_lane = str(raw.get("fromLane") or "").strip()
    to_lane = str(raw.get("toLane") or "").strip()
    to_session = str(raw.get("toSession") or "").strip()
    action = str(raw.get("action") or "activate_and_handover").strip()
    if action not in ALLOWED_FAILOVER_ACTIONS:
        action = "activate_and_handover"
    if not from_lane:
        return None
    if action != "pause_only" and (not to_lane or not to_session):
        return None
    return {
        "fromLane": from_lane,
        "fromSession": str(raw.get("fromSession") or "").strip() or None,
        "toLane": to_lane or None,
        "toSession": to_session or None,
        "toLabel": str(raw.get("toLabel") or "").strip() or None,
        "action": action,
        "preserveRules": bool(raw.get("preserveRules", True)),
        "handoffDoc": str(raw.get("handoffDoc") or "").strip() or None,
        "inheritDir": bool(raw.get("inheritDir", False)),
        "note": str(raw.get("note") or "").strip() or None,
    }


def _normalize_failover_policy(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    routes_raw = raw.get("routes")
    if not isinstance(routes_raw, list):
        routes_raw = []
    routes = [r for r in (_normalize_failover_route(item) for item in routes_raw) if r is not None]
    try:
        trig = _validate_pct(raw.get("triggerPct", 8.0))
    except ValueError:
        trig = 8.0
    mode = str(raw.get("mode") or "pause_harness_and_failover").strip()
    if mode not in ALLOWED_ACTIONS:
        mode = "pause_harness_and_failover"
    return {
        "triggerPct": trig,
        "mode": mode,
        "activated": bool(raw.get("activated", False)),
        "activatedAt": str(raw.get("activatedAt")).strip() if raw.get("activatedAt") else None,
        "reason": str(raw.get("reason")).strip() if raw.get("reason") else None,
        "routes": routes,
    }


def _collect_active_failovers(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    active: list[dict[str, Any]] = []
    fs = cfg.get("failoverState") if isinstance(cfg.get("failoverState"), dict) else {}
    paused_snaps = fs.get("pausedLaneSnapshots") if isinstance(fs.get("pausedLaneSnapshots"), dict) else {}
    for h_name, info in sorted((cfg.get("harnesses") or {}).items()):
        if not isinstance(info, dict):
            continue
        fp = _normalize_failover_policy(info.get("failoverPolicy"))
        if fp and fp["activated"]:
            h_snaps = paused_snaps.get(h_name) if isinstance(paused_snaps.get(h_name), dict) else {}
            active.append(
                {
                    "harness": h_name,
                    "triggerPct": fp["triggerPct"],
                    "mode": fp["mode"],
                    "activatedAt": fp["activatedAt"],
                    "reason": fp["reason"],
                    "pausedLanes": sorted(h_snaps.keys()),
                    "routes": fp["routes"],
                }
            )
    return active


def _default_config() -> dict[str, Any]:
    return {
        "schema": 1,
        "enabled": False,
        "actionOnBreach": "pause_all",
        "updatedAt": _utc_now_iso(),
        "harnesses": {
            k: {
                "minRemainingPct": v,
                "currentRemainingPct": None,
                "lastCheckedAt": None,
                "source": None,
            }
            for k, v in DEFAULT_HARNESSES.items()
        },
        "pauseState": {
            "paused": False,
            "reason": None,
            "breachedHarnesses": [],
            "pausedAt": None,
            "programPausedByGuard": False,
            "programPreviousStatus": None,
        },
        "failoverState": {
            "pausedLaneSnapshots": {},
            "activatedLaneSnapshots": {},
        },
    }


def _config_path(root_real: Path) -> Path:
    return root_real / ".byte-os" / "quota-guard.json"


def _load_or_init(root_real: Path) -> dict[str, Any]:
    data = _safe_read_json(_config_path(root_real))
    if not data or data.get("schema") != 1:
        return _default_config()
    if not isinstance(data.get("harnesses"), dict):
        data["harnesses"] = _default_config()["harnesses"]
    if not isinstance(data.get("pauseState"), dict):
        data["pauseState"] = _default_config()["pauseState"]
    if not isinstance(data.get("failoverState"), dict):
        data["failoverState"] = _default_config()["failoverState"]
    data["failoverState"].setdefault("pausedLaneSnapshots", {})
    data["failoverState"].setdefault("activatedLaneSnapshots", {})
    return data


def _update_program_status(root_real: Path, cfg: dict[str, Any], should_pause: bool) -> str | None:
    prog_path = root_real / ".byte-os" / "program.json"
    if not prog_path.is_file() or prog_path.is_symlink():
        return None
    prog = _safe_read_json(prog_path)
    if not prog:
        return None
    ps = cfg["pauseState"]
    cur_status = prog.get("status")
    if should_pause:
        if cur_status == "active":
            ps["programPausedByGuard"] = True
            ps["programPreviousStatus"] = "active"
            prog["status"] = "paused"
            _safe_atomic_write_json(prog_path, prog)
            return "paused"
    else:
        if ps.get("programPausedByGuard") and cur_status == "paused":
            prev = str(ps.get("programPreviousStatus") or "active")
            prog["status"] = prev
            _safe_atomic_write_json(prog_path, prog)
            ps["programPausedByGuard"] = False
            ps["programPreviousStatus"] = None
            return prev
    return str(cur_status) if isinstance(cur_status, str) else None


def _apply_harness_failover_to_program(
    root_real: Path,
    cfg: dict[str, Any],
    h_name: str,
    routes: list[dict[str, Any]],
    *,
    active: bool,
) -> bool:
    prog_path = root_real / ".byte-os" / "program.json"
    if not prog_path.is_file() or prog_path.is_symlink():
        return False
    prog = _safe_read_json(prog_path)
    if not prog or not isinstance(prog.get("lanes"), list):
        return False

    fs = cfg.setdefault("failoverState", {})
    paused_snaps_all = fs.setdefault("pausedLaneSnapshots", {})
    act_snaps_all = fs.setdefault("activatedLaneSnapshots", {})
    h_paused_snaps = paused_snaps_all.setdefault(h_name, {})
    h_act_snaps = act_snaps_all.setdefault(h_name, {})

    lanes: list[dict[str, Any]] = list(prog.get("lanes") or [])
    paused_lanes: list[dict[str, Any]] = list(prog.get("pausedLanes") or [])
    changed = False
    now_iso = _utc_now_iso()

    if active:
        route_by_from = {r["fromLane"]: r for r in routes if r.get("fromLane")}
        route_by_session = {r["fromSession"]: r for r in routes if r.get("fromSession")}
        kept_lanes: list[dict[str, Any]] = []
        paused_by_id = {str(p.get("id")): p for p in paused_lanes if isinstance(p, dict) and p.get("id")}

        for lane in lanes:
            if not isinstance(lane, dict):
                kept_lanes.append(lane)
                continue
            lid = str(lane.get("id") or "")
            owner = str(lane.get("owner") or "")
            matched_route = route_by_from.get(lid) or route_by_session.get(owner)
            is_harness_lane = owner.startswith(f"{h_name}:")
            if matched_route or is_harness_lane:
                if lid and lid not in h_paused_snaps:
                    h_paused_snaps[lid] = copy.deepcopy(lane)
                p_item = copy.deepcopy(lane)
                p_item["mode"] = "paused"
                p_item["pausedByQuotaGuard"] = True
                p_item["quotaPausedHarness"] = h_name
                p_item["pausedAt"] = now_iso
                if matched_route:
                    if matched_route.get("toLane"):
                        p_item["handedOverTo"] = matched_route["toLane"]
                    if matched_route.get("toSession"):
                        p_item["handedOverSession"] = matched_route["toSession"]
                if lid not in paused_by_id:
                    paused_lanes.append(p_item)
                    paused_by_id[lid] = p_item
                changed = True
            else:
                kept_lanes.append(lane)

        lanes = kept_lanes
        active_by_id = {str(l.get("id")): l for l in lanes if isinstance(l, dict) and l.get("id")}

        for r in routes:
            if r.get("action") != "activate_and_handover":
                continue
            to_lane = str(r.get("toLane") or "")
            from_lane = str(r.get("fromLane") or "")
            from_snap = h_paused_snaps.get(from_lane) or {}
            if not to_lane or to_lane in active_by_id:
                if to_lane in active_by_id:
                    tgt = active_by_id[to_lane]
                    if not tgt.get("activatedByQuotaGuard"):
                        tgt["activatedByQuotaGuard"] = True
                        tgt["quotaFailoverHarness"] = h_name
                        tgt["takenOverFrom"] = from_lane
                        if r.get("handoffDoc") and r.get("preserveRules", True):
                            tgt["preservedRulesDoc"] = r["handoffDoc"]
                        changed = True
                continue
            p_src = paused_by_id.get(to_lane)
            if p_src is None:
                continue
            if to_lane not in h_act_snaps:
                h_act_snaps[to_lane] = copy.deepcopy(p_src)
            paused_lanes = [p for p in paused_lanes if not (isinstance(p, dict) and p.get("id") == to_lane)]
            paused_by_id.pop(to_lane, None)
            hist = p_src.get("history") if isinstance(p_src.get("history"), dict) else {}
            new_lane = {
                "id": to_lane,
                "owner": r.get("toSession") or p_src.get("owner"),
                "title": r.get("toLabel") or p_src.get("title") or to_lane,
            }
            handoff = p_src.get("handoff") or hist.get("handoff") or from_snap.get("handoff")
            req_sha = p_src.get("requestSha256") or hist.get("requestSha256") or from_snap.get("requestSha256")
            handoff_from = p_src.get("handoffFrom") or hist.get("handoffFrom")
            if handoff:
                new_lane["handoff"] = handoff
            if req_sha:
                new_lane["requestSha256"] = req_sha
            if handoff_from:
                new_lane["handoffFrom"] = handoff_from
            if r.get("inheritDir") and from_snap.get("dir"):
                new_lane["dir"] = from_snap["dir"]
            else:
                new_lane["dir"] = p_src.get("dir") or hist.get("dir") or from_snap.get("dir")
            new_lane["activatedByQuotaGuard"] = True
            new_lane["quotaFailoverHarness"] = h_name
            new_lane["takenOverFrom"] = from_lane
            if r.get("handoffDoc") and r.get("preserveRules", True):
                new_lane["preservedRulesDoc"] = r["handoffDoc"]
            lanes.append(new_lane)
            active_by_id[to_lane] = new_lane
            changed = True

        for r in routes:
            if r.get("action") != "absorb_into_active":
                continue
            to_lane = str(r.get("toLane") or "")
            from_lane = str(r.get("fromLane") or "")
            from_snap = h_paused_snaps.get(from_lane) or {}
            tgt = active_by_id.get(to_lane)
            if not tgt:
                continue
            absorbed = tgt.get("absorbedLanes")
            if not isinstance(absorbed, list):
                absorbed = []
            entry = {
                "fromLane": from_lane,
                "fromSession": r.get("fromSession") or from_snap.get("owner"),
                "handoffDoc": r.get("handoffDoc"),
                "note": r.get("note"),
                "harness": h_name,
                "at": now_iso,
            }
            existing_idx = next(
                (idx for idx, item in enumerate(absorbed) if isinstance(item, dict) and item.get("fromLane") == from_lane),
                None,
            )
            if existing_idx is None:
                absorbed.append(entry)
                tgt["absorbedLanes"] = absorbed
                changed = True
            else:
                prev = dict(absorbed[existing_idx])
                prev_cmp = {k: v for k, v in prev.items() if k != "at"}
                entry_cmp = {k: v for k, v in entry.items() if k != "at"}
                if prev_cmp != entry_cmp:
                    absorbed[existing_idx] = entry
                    tgt["absorbedLanes"] = absorbed
                    changed = True
    else:
        if not h_paused_snaps and not h_act_snaps:
            for lane in lanes:
                if isinstance(lane, dict) and isinstance(lane.get("absorbedLanes"), list):
                    kept_abs = [it for it in lane["absorbedLanes"] if not (isinstance(it, dict) and it.get("harness") == h_name)]
                    if len(kept_abs) != len(lane["absorbedLanes"]):
                        if kept_abs:
                            lane["absorbedLanes"] = kept_abs
                        else:
                            lane.pop("absorbedLanes", None)
                        changed = True
        else:
            # 1. Remove guard-activated lanes and restore their paused snapshots
            act_ids = set(h_act_snaps.keys())
            lanes = [l for l in lanes if not (isinstance(l, dict) and l.get("id") in act_ids and l.get("quotaFailoverHarness") == h_name)]
            paused_by_id = {str(p.get("id")): p for p in paused_lanes if isinstance(p, dict) and p.get("id")}
            for lid, snap in h_act_snaps.items():
                if lid not in paused_by_id:
                    paused_lanes.append(copy.deepcopy(snap))
                    paused_by_id[lid] = paused_lanes[-1]
            # 2. Restore guard-paused lanes back to active lanes
            paused_ids = set(h_paused_snaps.keys())
            paused_lanes = [
                p for p in paused_lanes
                if not (isinstance(p, dict) and p.get("id") in paused_ids and p.get("quotaPausedHarness") == h_name)
            ]
            active_ids = {str(l.get("id")) for l in lanes if isinstance(l, dict) and l.get("id")}
            for lid, snap in h_paused_snaps.items():
                if lid not in active_ids:
                    lanes.append(copy.deepcopy(snap))
                    active_ids.add(lid)
            # 3. Clean absorbedLanes tags added by this harness
            for lane in lanes:
                if isinstance(lane, dict) and isinstance(lane.get("absorbedLanes"), list):
                    kept_abs = [it for it in lane["absorbedLanes"] if not (isinstance(it, dict) and it.get("harness") == h_name)]
                    if kept_abs:
                        lane["absorbedLanes"] = kept_abs
                    else:
                        lane.pop("absorbedLanes", None)
            paused_snaps_all.pop(h_name, None)
            act_snaps_all.pop(h_name, None)
            changed = True

    if changed:
        prog["lanes"] = lanes
        prog["pausedLanes"] = paused_lanes
        _safe_atomic_write_json(prog_path, prog)
    return changed


def evaluate_project(project: Path, *, apply: bool = False) -> dict[str, Any]:
    root_real = project.resolve()
    cfg_path = _config_path(root_real)
    cfg = _load_or_init(root_real)
    enabled = bool(cfg.get("enabled", False))
    action_on_breach = str(cfg.get("actionOnBreach") or "pause_all")
    breached: list[str] = []
    reasons: list[str] = []

    if enabled:
        for h_name, info in sorted((cfg.get("harnesses") or {}).items()):
            if not isinstance(info, dict):
                continue
            cur = info.get("currentRemainingPct")
            floor = info.get("minRemainingPct")
            fp = info.get("failoverPolicy")
            has_failover = isinstance(fp, dict) and bool(fp.get("routes"))

            if cur is not None and floor is not None:
                if float(floor) > 0.0 and float(cur) <= float(floor):
                    if not (action_on_breach == "pause_harness_and_failover" and has_failover):
                        breached.append(h_name)
                        reasons.append(f"{h_name} {float(cur):.1f}% <= {float(floor):.1f}%")

            fb = info.get("fallback")
            if isinstance(fb, dict) and str(fb.get("targetSession") or "").strip():
                try:
                    trig = _validate_pct(fb.get("triggerPct", 0.0))
                except ValueError:
                    trig = 0.0
                if cur is not None and float(cur) <= trig:
                    fb["activated"] = True
                    if not fb.get("activatedAt"):
                        fb["activatedAt"] = _utc_now_iso()
                    cur_reason = str(fb.get("reason") or "")
                    if not cur_reason or not cur_reason.startswith("manual:"):
                        fb["reason"] = f"{h_name} {float(cur):.1f}% <= {trig:.1f}%"
                elif cur is not None and float(cur) > trig and fb.get("activated"):
                    if not str(fb.get("reason") or "").startswith("manual:"):
                        fb["activated"] = False
                        fb["activatedAt"] = None
                        fb["reason"] = None

            if isinstance(fp, dict) and isinstance(fp.get("routes"), list) and fp["routes"]:
                try:
                    fp_trig = _validate_pct(fp.get("triggerPct", 8.0))
                except ValueError:
                    fp_trig = 8.0
                cur_reason = str(fp.get("reason") or "")
                is_manual = cur_reason.startswith("manual:")
                if cur is not None and float(cur) <= fp_trig:
                    fp["activated"] = True
                    if not fp.get("activatedAt"):
                        fp["activatedAt"] = _utc_now_iso()
                    if not is_manual:
                        fp["reason"] = f"{h_name} {float(cur):.1f}% <= {fp_trig:.1f}%"
                elif cur is not None and float(cur) > fp_trig and fp.get("activated") and not is_manual:
                    fp["activated"] = False
                    fp["activatedAt"] = None
                    fp["reason"] = None
                if apply:
                    norm_fp = _normalize_failover_policy(fp)
                    routes = norm_fp["routes"] if norm_fp else []
                    _apply_harness_failover_to_program(root_real, cfg, h_name, routes, active=bool(fp.get("activated")))
            elif apply:
                fs = cfg.get("failoverState") or {}
                if (fs.get("pausedLaneSnapshots") or {}).get(h_name) or (fs.get("activatedLaneSnapshots") or {}).get(h_name):
                    _apply_harness_failover_to_program(root_real, cfg, h_name, [], active=False)

    active_fallbacks = _collect_active_fallbacks(cfg) if enabled else []
    active_failovers = _collect_active_failovers(cfg) if enabled else []

    ps = cfg["pauseState"]
    program_status: str | None = None
    if enabled and breached:
        ps["paused"] = True
        ps["breachedHarnesses"] = breached
        ps["reason"] = "; ".join(reasons)
        if not ps.get("pausedAt"):
            ps["pausedAt"] = _utc_now_iso()
        if apply:
            program_status = _update_program_status(root_real, cfg, should_pause=True)
    else:
        ps["paused"] = False
        ps["breachedHarnesses"] = []
        ps["reason"] = None
        ps["pausedAt"] = None
        if apply:
            program_status = _update_program_status(root_real, cfg, should_pause=False)

    cfg["updatedAt"] = _utc_now_iso()
    if apply or cfg_path.is_file():
        _safe_atomic_write_json(cfg_path, cfg)

    return {
        "ok": True,
        "schema": 1,
        "configured": True,
        "enabled": enabled,
        "actionOnBreach": action_on_breach,
        "paused": bool(ps.get("paused", False)),
        "breachedHarnesses": list(ps.get("breachedHarnesses") or []),
        "activeFallbacks": active_fallbacks,
        "activeFailovers": active_failovers,
        "reason": ps.get("reason"),
        "programStatus": program_status,
        "quota": cfg,
    }


def configure_project(
    project: Path,
    *,
    enabled: bool | None = None,
    sets: list[str] | None = None,
    action: str | None = None,
) -> dict[str, Any]:
    root_real = project.resolve()
    cfg = _load_or_init(root_real)
    if enabled is not None:
        cfg["enabled"] = bool(enabled)
    if action is not None:
        if action not in ALLOWED_ACTIONS:
            raise ValueError(f"Unsupported action: {action!r}")
        cfg["actionOnBreach"] = action
    for item in sets or []:
        if "=" not in item:
            raise ValueError(f"Expected harness=pct, got {item!r}")
        raw_name, raw_pct = item.split("=", 1)
        h_name = _validate_harness(raw_name)
        pct = _validate_pct(raw_pct)
        existing = cfg["harnesses"].get(h_name)
        if not isinstance(existing, dict):
            existing = {
                "minRemainingPct": pct,
                "currentRemainingPct": None,
                "lastCheckedAt": None,
                "source": None,
            }
        else:
            existing = dict(existing)
            existing["minRemainingPct"] = pct
        cfg["harnesses"][h_name] = existing
    cfg["updatedAt"] = _utc_now_iso()
    _safe_atomic_write_json(_config_path(root_real), cfg)
    return evaluate_project(root_real, apply=True)


def report_quota(
    project: Path,
    *,
    harness: str,
    remaining_pct: float,
    source: str | None = None,
) -> dict[str, Any]:
    root_real = project.resolve()
    h_name = _validate_harness(harness)
    pct = _validate_pct(remaining_pct)
    cfg = _load_or_init(root_real)
    existing = cfg["harnesses"].get(h_name)
    if not isinstance(existing, dict):
        existing = {
            "minRemainingPct": float(DEFAULT_HARNESSES.get(h_name, 20.0)),
            "currentRemainingPct": pct,
            "lastCheckedAt": _utc_now_iso(),
            "source": source or "reported",
        }
    else:
        existing = dict(existing)
        existing["currentRemainingPct"] = pct
        existing["lastCheckedAt"] = _utc_now_iso()
        if source:
            existing["source"] = source
    cfg["harnesses"][h_name] = existing
    cfg["updatedAt"] = _utc_now_iso()
    _safe_atomic_write_json(_config_path(root_real), cfg)
    return evaluate_project(root_real, apply=True)


def set_fallback(
    project: Path,
    *,
    harness: str,
    target_session: str,
    target_label: str | None = None,
    handoff_doc: str | None = None,
    trigger_pct: float = 5.0,
) -> dict[str, Any]:
    root_real = project.resolve()
    h_name = _validate_harness(harness)
    sid = _validate_target_session(target_session)
    doc = _validate_handoff_doc(handoff_doc)
    trig = _validate_pct(trigger_pct)
    label = str(target_label).strip() if target_label and str(target_label).strip() else None

    cfg = _load_or_init(root_real)
    existing = cfg["harnesses"].get(h_name)
    if not isinstance(existing, dict):
        existing = {
            "minRemainingPct": 0.0,
            "currentRemainingPct": None,
            "lastCheckedAt": None,
            "source": None,
        }
    else:
        existing = dict(existing)

    prev_fb = existing.get("fallback") if isinstance(existing.get("fallback"), dict) else {}
    existing["fallback"] = {
        "triggerPct": trig,
        "targetSession": sid,
        "targetLabel": label,
        "handoffDoc": doc,
        "activated": bool(prev_fb.get("activated", False)),
        "activatedAt": prev_fb.get("activatedAt"),
        "reason": prev_fb.get("reason"),
    }
    cfg["harnesses"][h_name] = existing
    cfg["updatedAt"] = _utc_now_iso()
    _safe_atomic_write_json(_config_path(root_real), cfg)
    return evaluate_project(root_real, apply=True)


def trigger_fallback(
    project: Path,
    *,
    harness: str,
    activate: bool = True,
    reason: str | None = None,
) -> dict[str, Any]:
    root_real = project.resolve()
    h_name = _validate_harness(harness)
    cfg = _load_or_init(root_real)
    existing = cfg["harnesses"].get(h_name)
    if not isinstance(existing, dict) or not isinstance(existing.get("fallback"), dict) or not str(existing["fallback"].get("targetSession") or "").strip():
        raise ValueError(f"Harness {h_name!r} has no fallback configured")
    fb = dict(existing["fallback"])
    if activate:
        fb["activated"] = True
        fb["activatedAt"] = _utc_now_iso()
        fb["reason"] = f"manual: {reason.strip()}" if reason and reason.strip() else "manual: quota exhausted"
    else:
        fb["activated"] = False
        fb["activatedAt"] = None
        fb["reason"] = None
    existing = dict(existing)
    existing["fallback"] = fb
    cfg["harnesses"][h_name] = existing
    cfg["updatedAt"] = _utc_now_iso()
    _safe_atomic_write_json(_config_path(root_real), cfg)
    return evaluate_project(root_real, apply=True)


def set_failover_route(
    project: Path,
    *,
    harness: str,
    from_lane: str,
    from_session: str | None = None,
    to_lane: str | None = None,
    to_session: str | None = None,
    to_label: str | None = None,
    action: str = "activate_and_handover",
    handoff_doc: str | None = None,
    trigger_pct: float = 8.0,
    inherit_dir: bool = False,
    preserve_rules: bool = True,
    note: str | None = None,
) -> dict[str, Any]:
    root_real = project.resolve()
    h_name = _validate_harness(harness)
    from_clean = str(from_lane or "").strip()
    if not from_clean:
        raise ValueError("from_lane is required")
    if action not in ALLOWED_FAILOVER_ACTIONS:
        raise ValueError(f"Unsupported failover action: {action!r}")
    if action != "pause_only":
        to_lane_clean = _validate_target_session(to_lane)
        to_session_clean = _validate_target_session(to_session)
    else:
        to_lane_clean = str(to_lane or "").strip() or None
        to_session_clean = str(to_session or "").strip() or None
    doc = _validate_handoff_doc(handoff_doc)
    trig = _validate_pct(trigger_pct)

    cfg = _load_or_init(root_real)
    existing = cfg["harnesses"].get(h_name)
    if not isinstance(existing, dict):
        existing = {
            "minRemainingPct": 0.0,
            "currentRemainingPct": None,
            "lastCheckedAt": None,
            "source": None,
        }
    else:
        existing = dict(existing)

    prev_fp = _normalize_failover_policy(existing.get("failoverPolicy")) or {
        "triggerPct": trig,
        "mode": "pause_harness_and_failover",
        "activated": False,
        "activatedAt": None,
        "reason": None,
        "routes": [],
    }
    route_entry = {
        "fromLane": from_clean,
        "fromSession": str(from_session).strip() if from_session and str(from_session).strip() else None,
        "toLane": to_lane_clean,
        "toSession": to_session_clean,
        "toLabel": str(to_label).strip() if to_label and str(to_label).strip() else None,
        "action": action,
        "preserveRules": bool(preserve_rules),
        "handoffDoc": doc,
        "inheritDir": bool(inherit_dir),
        "note": str(note).strip() if note and str(note).strip() else None,
    }
    routes = [r for r in prev_fp["routes"] if r.get("fromLane") != from_clean]
    routes.append(route_entry)
    prev_fp["triggerPct"] = trig
    prev_fp["routes"] = routes
    existing["failoverPolicy"] = prev_fp
    cfg["harnesses"][h_name] = existing
    cfg["updatedAt"] = _utc_now_iso()
    _safe_atomic_write_json(_config_path(root_real), cfg)
    return evaluate_project(root_real, apply=True)


def clear_failover_routes(project: Path, *, harness: str) -> dict[str, Any]:
    root_real = project.resolve()
    h_name = _validate_harness(harness)
    cfg = _load_or_init(root_real)
    _apply_harness_failover_to_program(root_real, cfg, h_name, [], active=False)
    existing = cfg["harnesses"].get(h_name)
    if isinstance(existing, dict) and "failoverPolicy" in existing:
        existing = dict(existing)
        existing.pop("failoverPolicy", None)
        cfg["harnesses"][h_name] = existing
    cfg["updatedAt"] = _utc_now_iso()
    _safe_atomic_write_json(_config_path(root_real), cfg)
    return evaluate_project(root_real, apply=True)


def trigger_failover(
    project: Path,
    *,
    harness: str,
    activate: bool = True,
    reason: str | None = None,
) -> dict[str, Any]:
    root_real = project.resolve()
    h_name = _validate_harness(harness)
    cfg = _load_or_init(root_real)
    existing = cfg["harnesses"].get(h_name)
    if not isinstance(existing, dict) or not isinstance(existing.get("failoverPolicy"), dict) or not existing["failoverPolicy"].get("routes"):
        raise ValueError(f"Harness {h_name!r} has no failoverPolicy routes configured")
    fp = dict(existing["failoverPolicy"])
    if activate:
        fp["activated"] = True
        fp["activatedAt"] = _utc_now_iso()
        fp["reason"] = f"manual: {reason.strip()}" if reason and reason.strip() else "manual: quota exhausted failover"
    else:
        fp["activated"] = False
        fp["activatedAt"] = None
        fp["reason"] = None
        _apply_harness_failover_to_program(root_real, cfg, h_name, [], active=False)
    existing = dict(existing)
    existing["failoverPolicy"] = fp
    cfg["harnesses"][h_name] = existing
    cfg["updatedAt"] = _utc_now_iso()
    _safe_atomic_write_json(_config_path(root_real), cfg)
    return evaluate_project(root_real, apply=True)


def _read_tail_lines(path: Path, max_lines: int = 160) -> list[str]:
    try:
        size = path.stat().st_size
        with path.open("rb") as fh:
            if size > 256 * 1024:
                fh.seek(-256 * 1024, os.SEEK_END)
            raw = fh.read().decode("utf-8", errors="replace")
        return raw.splitlines()[-max_lines:]
    except OSError:
        return []


def probe_harness_quota(
    harness: str,
    *,
    codex_sessions_dir: Path | None = None,
) -> dict[str, Any]:
    h_name = _validate_harness(harness)
    if h_name != "codex":
        return {"ok": False, "harness": h_name, "reason": "unsupported_probe_harness"}
    sessions_root = codex_sessions_dir or (Path.home() / ".codex" / "sessions")
    if not sessions_root.is_dir():
        return {"ok": False, "harness": h_name, "reason": "sessions_dir_missing"}
    candidates = sorted(
        sessions_root.rglob("*.jsonl"),
        key=lambda p: p.stat().st_mtime if p.exists() else 0.0,
        reverse=True,
    )[:8]
    for path in candidates:
        latest_rl: dict[str, Any] | None = None
        exhausted_signal = False
        for line in _read_tail_lines(path, max_lines=160):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            rec_type = str(rec.get("type") or "").lower()
            payload = rec.get("payload") if isinstance(rec.get("payload"), dict) else {}
            payload_type = str(payload.get("type") or "").lower()
            if rec_type in ("usage_limit_reached", "rate_limit_exceeded") or payload_type in ("usage_limit_reached", "rate_limit_exceeded"):
                exhausted_signal = True
            rl = payload.get("rate_limits") or rec.get("rate_limits")
            if isinstance(rl, dict):
                latest_rl = rl
                if rl.get("rate_limit_reached_type"):
                    exhausted_signal = True
        if latest_rl is not None or exhausted_signal:
            used_vals: list[float] = []
            resets_at = None
            plan_type = None
            if latest_rl:
                plan_type = latest_rl.get("plan_type")
                for key in ("primary", "secondary"):
                    bucket = latest_rl.get(key)
                    if isinstance(bucket, dict) and bucket.get("used_percent") is not None:
                        try:
                            used_vals.append(float(bucket["used_percent"]))
                        except (TypeError, ValueError):
                            pass
                        if resets_at is None and bucket.get("resets_at") is not None:
                            resets_at = bucket.get("resets_at")
            max_used = max(used_vals) if used_vals else (100.0 if exhausted_signal else 0.0)
            remaining = 0.0 if exhausted_signal else round(max(0.0, min(100.0, 100.0 - max_used)), 2)
            return {
                "ok": True,
                "harness": "codex",
                "remainingPct": remaining,
                "usedPct": round(max_used, 2),
                "resetsAt": resets_at,
                "planType": plan_type,
                "rateLimitReached": exhausted_signal,
                "source": "auto_probe_codex_rollout",
                "rolloutFile": str(path),
            }
    return {"ok": False, "harness": "codex", "reason": "no_rollout_found"}


def probe_project(
    project: Path,
    *,
    harnesses: list[str] | None = None,
    apply: bool = True,
    codex_sessions_dir: Path | None = None,
) -> dict[str, Any]:
    root_real = project.resolve()
    targets = [_validate_harness(h) for h in (harnesses or ["codex"])]
    probes: dict[str, Any] = {}
    cfg = _load_or_init(root_real)
    any_updated = False
    for h_name in targets:
        res = probe_harness_quota(h_name, codex_sessions_dir=codex_sessions_dir)
        probes[h_name] = res
        if res.get("ok") and apply:
            existing = cfg["harnesses"].get(h_name)
            if not isinstance(existing, dict):
                existing = {
                    "minRemainingPct": float(DEFAULT_HARNESSES.get(h_name, 0.0)),
                    "currentRemainingPct": None,
                    "lastCheckedAt": None,
                    "source": None,
                }
            else:
                existing = dict(existing)
            existing["currentRemainingPct"] = float(res["remainingPct"])
            existing["lastCheckedAt"] = _utc_now_iso()
            existing["source"] = str(res.get("source") or "auto_probe")
            cfg["harnesses"][h_name] = existing
            any_updated = True
    if any_updated and apply:
        cfg["updatedAt"] = _utc_now_iso()
        _safe_atomic_write_json(_config_path(root_real), cfg)
    eval_res = evaluate_project(root_real, apply=apply) if apply else status_project(root_real)
    eval_res["probes"] = probes
    return eval_res


def resume_project(project: Path) -> dict[str, Any]:
    root_real = project.resolve()
    cfg_path = _config_path(root_real)
    if not cfg_path.is_file() or cfg_path.is_symlink():
        return {"ok": True, "configured": False, "enabled": False, "paused": False, "activeFallbacks": [], "activeFailovers": [], "programStatus": None}
    cfg = _load_or_init(root_real)
    ps = cfg["pauseState"]
    ps["paused"] = False
    ps["breachedHarnesses"] = []
    ps["reason"] = None
    ps["pausedAt"] = None
    program_status = _update_program_status(root_real, cfg, should_pause=False)
    cfg["updatedAt"] = _utc_now_iso()
    _safe_atomic_write_json(cfg_path, cfg)
    return {
        "ok": True,
        "schema": 1,
        "configured": True,
        "enabled": bool(cfg.get("enabled", False)),
        "paused": False,
        "activeFallbacks": _collect_active_fallbacks(cfg) if bool(cfg.get("enabled", False)) else [],
        "activeFailovers": _collect_active_failovers(cfg) if bool(cfg.get("enabled", False)) else [],
        "programStatus": program_status,
        "quota": cfg,
    }


def status_project(project: Path) -> dict[str, Any]:
    root_real = project.resolve()
    cfg_path = _config_path(root_real)
    if not cfg_path.is_file() or cfg_path.is_symlink():
        return {
            "ok": True,
            "schema": 1,
            "configured": False,
            "enabled": False,
            "paused": False,
            "breachedHarnesses": [],
            "activeFallbacks": [],
            "activeFailovers": [],
            "reason": None,
            "quota": None,
        }
    cfg = _load_or_init(root_real)
    ps = cfg.get("pauseState") or {}
    enabled = bool(cfg.get("enabled", False))
    return {
        "ok": True,
        "schema": 1,
        "configured": True,
        "enabled": enabled,
        "actionOnBreach": str(cfg.get("actionOnBreach") or "pause_all"),
        "paused": bool(ps.get("paused", False)),
        "breachedHarnesses": list(ps.get("breachedHarnesses") or []),
        "activeFallbacks": _collect_active_fallbacks(cfg) if enabled else [],
        "activeFailovers": _collect_active_failovers(cfg) if enabled else [],
        "reason": ps.get("reason"),
        "quota": cfg,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Per-harness quota guard controller")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_cfg = sub.add_parser("configure", help="Enable/disable guard and set per-harness thresholds")
    p_cfg.add_argument("--project", required=True)
    group = p_cfg.add_mutually_exclusive_group()
    group.add_argument("--enable", action="store_true")
    group.add_argument("--disable", action="store_true")
    p_cfg.add_argument("--set", dest="sets", action="append", default=[], help="harness=minPct (0..100)")
    p_cfg.add_argument("--action", default=None, choices=sorted(ALLOWED_ACTIONS))
    p_cfg.add_argument("--json", action="store_true")

    p_rep = sub.add_parser("report", help="Report latest observed remaining quota % for a harness")
    p_rep.add_argument("--project", required=True)
    p_rep.add_argument("--harness", required=True)
    p_rep.add_argument("--remaining", required=True, type=float)
    p_rep.add_argument("--source", default=None)
    p_rep.add_argument("--json", action="store_true")

    p_eval = sub.add_parser("evaluate", help="Evaluate quota guard rules")
    p_eval.add_argument("--project", required=True)
    p_eval.add_argument("--apply", action="store_true")
    p_eval.add_argument("--json", action="store_true")

    p_res = sub.add_parser("resume", help="Manually clear quota pause and restore program if paused by guard")
    p_res.add_argument("--project", required=True)
    p_res.add_argument("--json", action="store_true")

    p_sfb = sub.add_parser("set-fallback", help="Configure per-harness role fallback when quota is exhausted")
    p_sfb.add_argument("--project", required=True)
    p_sfb.add_argument("--harness", required=True)
    p_sfb.add_argument("--target-session", required=True)
    p_sfb.add_argument("--target-label", default=None)
    p_sfb.add_argument("--handoff-doc", default=None)
    p_sfb.add_argument("--trigger-pct", type=float, default=5.0)
    p_sfb.add_argument("--json", action="store_true")

    p_fb = sub.add_parser("fallback", help="Manually activate or deactivate a configured fallback")
    p_fb.add_argument("--project", required=True)
    p_fb.add_argument("--harness", required=True)
    p_fb.add_argument("--deactivate", action="store_true")
    p_fb.add_argument("--reason", default=None)
    p_fb.add_argument("--json", action="store_true")

    p_sfr = sub.add_parser("set-failover-route", help="Configure per-lane role takeover route on harness exhaustion")
    p_sfr.add_argument("--project", required=True)
    p_sfr.add_argument("--harness", required=True)
    p_sfr.add_argument("--from-lane", required=True)
    p_sfr.add_argument("--from-session", default=None)
    p_sfr.add_argument("--to-lane", default=None)
    p_sfr.add_argument("--to-session", default=None)
    p_sfr.add_argument("--to-label", default=None)
    p_sfr.add_argument("--action", default="activate_and_handover", choices=sorted(ALLOWED_FAILOVER_ACTIONS))
    p_sfr.add_argument("--handoff-doc", default=None)
    p_sfr.add_argument("--trigger-pct", type=float, default=8.0)
    p_sfr.add_argument("--inherit-dir", action="store_true")
    p_sfr.add_argument("--preserve-rules", action="store_true", default=True)
    p_sfr.add_argument("--no-preserve-rules", dest="preserve_rules", action="store_false")
    p_sfr.add_argument("--note", default=None)
    p_sfr.add_argument("--json", action="store_true")

    p_cfr = sub.add_parser("clear-failover-routes", help="Clear failover routes for a harness and restore snapshots")
    p_cfr.add_argument("--project", required=True)
    p_cfr.add_argument("--harness", required=True)
    p_cfr.add_argument("--json", action="store_true")

    p_tfo = sub.add_parser("trigger-failover", help="Manually activate or deactivate failover routes for a harness")
    p_tfo.add_argument("--project", required=True)
    p_tfo.add_argument("--harness", required=True)
    p_tfo.add_argument("--deactivate", action="store_true")
    p_tfo.add_argument("--reason", default=None)
    p_tfo.add_argument("--json", action="store_true")

    p_prb = sub.add_parser("probe", help="Auto-probe harness remaining quota from local state and apply rules")
    p_prb.add_argument("--project", required=True)
    p_prb.add_argument("--harness", action="append", default=[])
    p_prb.add_argument("--codex-sessions-dir", default=None)
    p_prb.add_argument("--apply", action="store_true")
    p_prb.add_argument("--json", action="store_true")

    p_st = sub.add_parser("status", help="Read current quota guard status")
    p_st.add_argument("--project", required=True)
    p_st.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "configure":
            en = True if args.enable else (False if args.disable else None)
            res = configure_project(Path(args.project), enabled=en, sets=args.sets, action=args.action)
        elif args.cmd == "report":
            res = report_quota(Path(args.project), harness=args.harness, remaining_pct=args.remaining, source=args.source)
        elif args.cmd == "evaluate":
            res = evaluate_project(Path(args.project), apply=args.apply)
        elif args.cmd == "resume":
            res = resume_project(Path(args.project))
        elif args.cmd == "set-fallback":
            res = set_fallback(
                Path(args.project),
                harness=args.harness,
                target_session=args.target_session,
                target_label=args.target_label,
                handoff_doc=args.handoff_doc,
                trigger_pct=args.trigger_pct,
            )
        elif args.cmd == "fallback":
            res = trigger_fallback(
                Path(args.project),
                harness=args.harness,
                activate=not args.deactivate,
                reason=args.reason,
            )
        elif args.cmd == "set-failover-route":
            res = set_failover_route(
                Path(args.project),
                harness=args.harness,
                from_lane=args.from_lane,
                from_session=args.from_session,
                to_lane=args.to_lane,
                to_session=args.to_session,
                to_label=args.to_label,
                action=args.action,
                handoff_doc=args.handoff_doc,
                trigger_pct=args.trigger_pct,
                inherit_dir=args.inherit_dir,
                preserve_rules=args.preserve_rules,
                note=args.note,
            )
        elif args.cmd == "clear-failover-routes":
            res = clear_failover_routes(Path(args.project), harness=args.harness)
        elif args.cmd == "trigger-failover":
            res = trigger_failover(
                Path(args.project),
                harness=args.harness,
                activate=not args.deactivate,
                reason=args.reason,
            )
        elif args.cmd == "probe":
            res = probe_project(
                Path(args.project),
                harnesses=args.harness or None,
                apply=args.apply,
                codex_sessions_dir=Path(args.codex_sessions_dir) if args.codex_sessions_dir else None,
            )
        elif args.cmd == "status":
            res = status_project(Path(args.project))
        else:
            return 2
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1

    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
