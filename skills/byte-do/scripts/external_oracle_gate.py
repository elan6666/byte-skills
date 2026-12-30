#!/usr/bin/env python3
"""Record and audit external Oracle / Web Gemini / Deep Research consultations.

Enforces evidence hygiene for external web consultations:
  - Must pass `sanitized_only: true` and contain zero sealed-truth/credential terms.
  - Captures `topic`, `source_url_or_thread`, `key_counterexamples`, `oral_levers`,
    and `dispatched_to`.
  - Checks freshness per active track (`check-freshness --max-age-hours 48`) so
    projects never silently stall without high-leverage external critique.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CONSULT_DIR_REL = ".byte-os/oracle-consults"
FORBIDDEN_TERMS_RE = re.compile(
    r"(heldout_labels|test_labels|blind_panel|sk-[A-Za-z0-9]{20,}|hf_[A-Za-z0-9]{20,}|AIza[A-Za-z0-9_-]{20,})"
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_iso(ts: str | None) -> float | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".tmp-{os.getpid()}-{int(time.time() * 1000)}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def record_consult(
    project_root: Path,
    *,
    consult_id: str,
    topic: str,
    source: str,
    report_path: str,
    key_counterexamples: list[str],
    oral_levers: list[str],
    dispatched_to: list[str],
    sanitized_only: bool = True,
    consulted_at: str | None = None,
) -> dict[str, Any]:
    if not sanitized_only:
        raise ValueError("External oracle consultations MUST be strictly sanitized (`sanitized_only=True`).")
    if not consult_id.strip() or not re.match(r"^[a-zA-Z0-9._-]+$", consult_id.strip()):
        raise ValueError(f"Invalid consult_id: {consult_id!r}")
    if not source.strip():
        raise ValueError("source_url_or_thread is required")
    if not key_counterexamples and not oral_levers:
        raise ValueError("Provide at least one key_counterexamples or oral_levers item")

    blob = json.dumps(
        {
            "topic": topic,
            "source": source,
            "report_path": report_path,
            "key_counterexamples": key_counterexamples,
            "oral_levers": oral_levers,
        },
        ensure_ascii=False,
    )
    bad = FORBIDDEN_TERMS_RE.search(blob)
    if bad:
        raise ValueError(f"Sanitization check failed (forbidden token matched): {bad.group(1)[:12]}...")

    ts = consulted_at or _now_iso()
    if _parse_iso(ts) is None:
        raise ValueError(f"Invalid ISO timestamp: {ts}")

    payload = {
        "schema": 1,
        "id": consult_id.strip(),
        "topic": topic.strip(),
        "source_url_or_thread": source.strip(),
        "report_path": report_path.strip(),
        "consulted_at": ts,
        "sanitized_only": True,
        "key_counterexamples": [x.strip() for x in key_counterexamples if x.strip()],
        "oral_levers": [x.strip() for x in oral_levers if x.strip()],
        "dispatched_to": [x.strip() for x in dispatched_to if x.strip()],
    }
    dest = project_root.resolve() / CONSULT_DIR_REL / f"{payload['id']}.json"
    _atomic_write_json(dest, payload)
    return {
        "ok": True,
        "path": str(dest.relative_to(project_root.resolve())),
        "consult": payload,
    }


def check_freshness(
    project_root: Path,
    *,
    topics: list[str] | None = None,
    max_age_hours: float = 48.0,
) -> dict[str, Any]:
    root = project_root.resolve()
    cdir = root / CONSULT_DIR_REL
    now = time.time()
    records: list[dict[str, Any]] = []
    if cdir.is_dir():
        for fp in sorted(cdir.glob("*.json")):
            try:
                rec = json.loads(fp.read_text(encoding="utf-8"))
                ts = _parse_iso(rec.get("consulted_at"))
                if ts is not None and rec.get("sanitized_only") is True:
                    rec["_age_hours"] = max(0.0, (now - ts) / 3600.0)
                    records.append(rec)
            except (OSError, ValueError):
                continue

    req_topics = [t.strip() for t in (topics or []) if t.strip()]
    if not req_topics:
        board = root / ".byte-os/research-board.json"
        if board.is_file():
            try:
                bd = json.loads(board.read_text(encoding="utf-8"))
                req_topics = [str(k) for k in (bd.get("topics") or {}).keys()]
            except (OSError, ValueError):
                pass
    if not req_topics:
        return {
            "ok": True,
            "skipped": True,
            "reason": "no_research_board_or_topics",
            "max_age_hours": max_age_hours,
            "stale_topics": [],
            "topics": {},
            "total_consults": len(records),
        }

    per_topic: dict[str, Any] = {}
    stale_topics: list[str] = []
    for tk in req_topics:
        matching = [
            r for r in records
            if tk == "default" or str(r.get("topic", "")).lower() == tk.lower() or tk.lower() in str(r.get("id", "")).lower()
        ]
        matching.sort(key=lambda r: r["_age_hours"])
        if not matching:
            per_topic[tk] = {"fresh": False, "reason": "never_consulted", "age_hours": None}
            stale_topics.append(tk)
        else:
            newest = matching[0]
            age_h = round(newest["_age_hours"], 2)
            fresh = age_h <= max_age_hours
            per_topic[tk] = {
                "fresh": fresh,
                "latest_id": newest.get("id"),
                "consulted_at": newest.get("consulted_at"),
                "age_hours": age_h,
                "source_url_or_thread": newest.get("source_url_or_thread"),
            }
            if not fresh:
                stale_topics.append(tk)

    return {
        "ok": len(stale_topics) == 0,
        "max_age_hours": max_age_hours,
        "stale_topics": stale_topics,
        "topics": per_topic,
        "total_consults": len(records),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_rec = sub.add_parser("record", help="Record a sanitized external oracle consultation")
    p_rec.add_argument("--project", default=".")
    p_rec.add_argument("--id", required=True)
    p_rec.add_argument("--topic", required=True)
    p_rec.add_argument("--source", required=True)
    p_rec.add_argument("--report-path", default="")
    p_rec.add_argument("--counterexample", action="append", default=[])
    p_rec.add_argument("--oral-lever", action="append", default=[])
    p_rec.add_argument("--dispatch", action="append", default=[])
    p_rec.add_argument("--consulted-at", default=None)

    p_chk = sub.add_parser("check-freshness", help="Check external oracle consultation freshness")
    p_chk.add_argument("--project", default=".")
    p_chk.add_argument("--topic", action="append", default=[])
    p_chk.add_argument("--max-age-hours", type=float, default=48.0)
    p_chk.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "record":
        out = record_consult(
            Path(args.project),
            consult_id=args.id,
            topic=args.topic,
            source=args.source,
            report_path=args.report_path,
            key_counterexamples=args.counterexample,
            oral_levers=args.oral_lever,
            dispatched_to=args.dispatch,
            consulted_at=args.consulted_at,
        )
    else:
        out = check_freshness(
            Path(args.project),
            topics=args.topic or None,
            max_age_hours=args.max_age_hours,
        )
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
