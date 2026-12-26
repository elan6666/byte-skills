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
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

HARNESS_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
ALLOWED_ACTIONS = {"pause_all"}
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


def evaluate_project(project: Path, *, apply: bool = False) -> dict[str, Any]:
    root_real = project.resolve()
    cfg_path = _config_path(root_real)
    cfg = _load_or_init(root_real)
    enabled = bool(cfg.get("enabled", False))
    breached: list[str] = []
    reasons: list[str] = []

    if enabled:
        for h_name, info in sorted((cfg.get("harnesses") or {}).items()):
            if not isinstance(info, dict):
                continue
            cur = info.get("currentRemainingPct")
            floor = info.get("minRemainingPct")
            if cur is not None and floor is not None:
                if float(floor) > 0.0 and float(cur) <= float(floor):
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

    active_fallbacks = _collect_active_fallbacks(cfg) if enabled else []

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
        "paused": bool(ps.get("paused", False)),
        "breachedHarnesses": list(ps.get("breachedHarnesses") or []),
        "activeFallbacks": active_fallbacks,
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


def resume_project(project: Path) -> dict[str, Any]:
    root_real = project.resolve()
    cfg_path = _config_path(root_real)
    if not cfg_path.is_file() or cfg_path.is_symlink():
        return {"ok": True, "configured": False, "enabled": False, "paused": False, "activeFallbacks": [], "programStatus": None}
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
        "paused": bool(ps.get("paused", False)),
        "breachedHarnesses": list(ps.get("breachedHarnesses") or []),
        "activeFallbacks": _collect_active_fallbacks(cfg) if enabled else [],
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
