#!/usr/bin/env python3
"""Append-only decision and cross-chat feedback closure ledger (TSV).

Inspired by pstack's show-me-your-work decision trail and extended with a
source-keyed closure lifecycle so editor scores, counterexamples, and peer
suggestions are never silently dropped across multi-agent chats.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

COLUMNS = ["ts", "phase", "source", "decision", "why", "evidence", "result"]
CLOSED_STATUSES = ("adopted", "deferred_slow_track", "rejected_with_reason")
OPEN_STATUS = "open"
FORMULA_PREFIXES = ("=", "+", "-", "@")


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def sanitize_cell(value: str) -> str:
    text = str(value).replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()
    if text and text[0] in FORMULA_PREFIXES:
        text = "'" + text
    return text


def unescape_cell(value: str) -> str:
    text = str(value)
    if len(text) >= 2 and text[0] == "'" and text[1] in FORMULA_PREFIXES:
        return text[1:]
    return text


def ensure_header(path: Path) -> None:
    if path.exists() and path.stat().st_size > 0:
        first_line = path.read_text(encoding="utf-8").splitlines()[0]
        if first_line.split("\t") != COLUMNS:
            raise ValueError(
                f"Header mismatch in {path}: expected {COLUMNS}, got {first_line.split(chr(9))}"
            )
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        fh.write("\t".join(COLUMNS) + "\n")


def _format_decision_text(decision: str, reframe: str = "none", decided_by: str = "") -> str:
    tags: list[str] = []
    rf = (reframe or "none").strip().lower()
    if rf in ("light", "full") and f"[reframe:{rf}]" not in decision:
        tags.append(f"[reframe:{rf}]")
    db = (decided_by or "").strip().lower()
    if db and f"[{db}]" not in decision:
        tags.append(f"[{db}]")
    return f"{''.join(tags)} {decision}".strip() if tags else decision


def append_row(
    path: Path,
    phase: str,
    source: str,
    decision: str,
    why: str,
    evidence: str,
    result: str,
    ts: str | None = None,
    reframe: str = "none",
    decided_by: str = "",
) -> dict[str, str]:
    ensure_header(path)
    formatted_decision = _format_decision_text(decision, reframe=reframe, decided_by=decided_by)
    row = {
        "ts": sanitize_cell(ts or now_iso()),
        "phase": sanitize_cell(phase),
        "source": sanitize_cell(source),
        "decision": sanitize_cell(formatted_decision),
        "why": sanitize_cell(why),
        "evidence": sanitize_cell(evidence),
        "result": sanitize_cell(result),
    }
    with path.open("a", encoding="utf-8", newline="") as fh:
        fh.write("\t".join(row[col] for col in COLUMNS) + "\n")
    return row


def load_rows(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    errors: list[str] = []
    if not path.exists():
        return [], [f"ledger not found: {path}"]
    raw_lines = path.read_text(encoding="utf-8").splitlines()
    if not raw_lines:
        return [], [f"ledger is empty: {path}"]
    header = raw_lines[0].split("\t")
    if header != COLUMNS:
        return [], [f"header mismatch: expected {COLUMNS}, got {header}"]
    rows: list[dict[str, str]] = []
    for idx, line in enumerate(raw_lines[1:], start=2):
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) != len(COLUMNS):
            errors.append(f"line {idx}: expected {len(COLUMNS)} columns, got {len(parts)}")
            continue
        item = {col: unescape_cell(val) for col, val in zip(COLUMNS, parts)}
        item["_line"] = str(idx)
        rows.append(item)
    return rows, errors


def looks_like_local_path(token: str) -> bool:
    if not token or token.startswith(("http://", "https://", "conversation://", "sidecar://")):
        return False
    if "/" not in token:
        return False
    # Ignore prose phrases containing slashes like "adopted/deferred" or "B/U/D".
    if " " in token:
        return False
    return True


def extract_evidence_paths(evidence: str) -> list[str]:
    paths: list[str] = []
    for chunk in evidence.replace(";", ",").split(","):
        tok = chunk.strip()
        if not tok:
            continue
        # Strip optional :line suffix.
        if ":" in tok and not tok.startswith(("http://", "https://")):
            head, tail = tok.rsplit(":", 1)
            if tail.isdigit() or (
                "-" in tail and all(p.isdigit() for p in tail.split("-", 1))
            ):
                tok = head
        if looks_like_local_path(tok):
            paths.append(tok)
    return paths


def verify_ledger(path: Path, project_root: Path | None = None) -> dict[str, object]:
    rows, errors = load_rows(path)
    source_status: dict[str, dict[str, str]] = {}
    missing_evidence: list[dict[str, object]] = []
    root = project_root.resolve() if project_root else None

    for row in rows:
        src = row["source"].strip()
        res = row["result"].strip()
        line_no = int(row["_line"])
        if src:
            if res == OPEN_STATUS:
                source_status[src] = {
                    "source": src,
                    "status": OPEN_STATUS,
                    "line": row["_line"],
                    "decision": row["decision"],
                    "why": row["why"],
                    "evidence": row["evidence"],
                    "ts": row["ts"],
                }
            elif res in CLOSED_STATUSES:
                source_status[src] = {
                    "source": src,
                    "status": res,
                    "line": row["_line"],
                    "decision": row["decision"],
                    "why": row["why"],
                    "evidence": row["evidence"],
                    "ts": row["ts"],
                }
        if root is not None:
            for rel in extract_evidence_paths(row["evidence"]):
                candidate = Path(rel)
                target = candidate if candidate.is_absolute() else (root / candidate)
                if not target.exists():
                    missing_evidence.append(
                        {"line": line_no, "source": src, "path": rel}
                    )

    open_items = [item for item in source_status.values() if item["status"] == OPEN_STATUS]
    closed_items = [item for item in source_status.values() if item["status"] in CLOSED_STATUSES]

    return {
        "ok": not errors,
        "file": str(path),
        "total_rows": len(rows),
        "format_errors": errors,
        "open_count": len(open_items),
        "closed_count": len(closed_items),
        "open_items": open_items,
        "closed_items": closed_items,
        "missing_evidence": missing_evidence,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Create ledger with header if absent.")
    p_init.add_argument("--file", required=True, type=Path)

    p_start = sub.add_parser("start", help="Append a session handoff/start row.")
    p_start.add_argument("--file", required=True, type=Path)
    p_start.add_argument("--agent", required=True)
    p_start.add_argument("--prior-range", default="none")
    p_start.add_argument("--why", default="session pickup or ledger start")

    p_append = sub.add_parser("append", help="Append a general decision row.")
    p_append.add_argument("--file", required=True, type=Path)
    p_append.add_argument("--phase", required=True)
    p_append.add_argument("--source", required=True)
    p_append.add_argument("--decision", required=True)
    p_append.add_argument("--why", required=True)
    p_append.add_argument("--evidence", required=True)
    p_append.add_argument("--result", required=True)
    p_append.add_argument("--reframe", choices=("none", "light", "full"), default="none")
    p_append.add_argument("--decided-by", choices=("", "autonomous", "seminar", "user"), default="")

    p_fb = sub.add_parser(
        "register-feedback",
        help="Register an editor/peer feedback item as open for closure.",
    )
    p_fb.add_argument("--file", required=True, type=Path)
    p_fb.add_argument("--source", required=True)
    p_fb.add_argument("--item", required=True)
    p_fb.add_argument("--owner", required=True)
    p_fb.add_argument("--evidence", required=True)

    p_res = sub.add_parser(
        "resolve",
        help="Append a closure row superseding an open feedback item.",
    )
    p_res.add_argument("--file", required=True, type=Path)
    p_res.add_argument("--source", required=True)
    p_res.add_argument("--decision", required=True)
    p_res.add_argument("--why", required=True)
    p_res.add_argument("--evidence", required=True)
    p_res.add_argument("--status", required=True, choices=CLOSED_STATUSES)

    p_tail = sub.add_parser("tail", help="Print the last N rows.")
    p_tail.add_argument("--file", required=True, type=Path)
    p_tail.add_argument("-n", type=int, default=20)

    p_ver = sub.add_parser("verify", help="Validate TSV format, open items, and evidence paths.")
    p_ver.add_argument("--file", required=True, type=Path)
    p_ver.add_argument("--project", type=Path, default=None)
    p_ver.add_argument("--fail-on-open", action="store_true")
    p_ver.add_argument("--fail-on-missing-evidence", action="store_true")
    p_ver.add_argument("--json", action="store_true")

    return parser


def main(argv: Iterable[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.cmd == "init":
        ensure_header(args.file)
        print(f"initialized {args.file}")
        return 0

    if args.cmd == "start":
        row = append_row(
            args.file,
            phase="start",
            source=f"agent:{args.agent}",
            decision=f"run started (prior rows: {args.prior_range})",
            why=args.why,
            evidence=args.agent,
            result="active",
        )
        print(json.dumps(row, ensure_ascii=False))
        return 0

    if args.cmd == "append":
        row = append_row(
            args.file,
            phase=args.phase,
            source=args.source,
            decision=args.decision,
            why=args.why,
            evidence=args.evidence,
            result=args.result,
            reframe=args.reframe,
            decided_by=args.decided_by,
        )
        print(json.dumps(row, ensure_ascii=False))
        return 0

    if args.cmd == "register-feedback":
        row = append_row(
            args.file,
            phase="feedback",
            source=args.source,
            decision=args.item,
            why=f"owner={args.owner}",
            evidence=args.evidence,
            result=OPEN_STATUS,
        )
        print(json.dumps(row, ensure_ascii=False))
        return 0

    if args.cmd == "resolve":
        row = append_row(
            args.file,
            phase="closure",
            source=args.source,
            decision=args.decision,
            why=args.why,
            evidence=args.evidence,
            result=args.status,
        )
        print(json.dumps(row, ensure_ascii=False))
        return 0

    if args.cmd == "tail":
        rows, errors = load_rows(args.file)
        if errors:
            for err in errors:
                print(err, file=sys.stderr)
            return 1
        print("\t".join(COLUMNS))
        for row in rows[-max(1, args.n) :]:
            print("\t".join(row[col] for col in COLUMNS))
        return 0

    if args.cmd == "verify":
        report = verify_ledger(args.file, args.project)
        ok = bool(report["ok"])
        if args.fail_on_open and report["open_count"]:
            ok = False
        if args.fail_on_missing_evidence and report["missing_evidence"]:
            ok = False
        report["ok"] = ok
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(
                f"rows={report['total_rows']} open={report['open_count']} "
                f"closed={report['closed_count']} missing_evidence={len(report['missing_evidence'])} "
                f"errors={len(report['format_errors'])}"
            )
            for item in report["open_items"]:
                print(f"OPEN [{item['source']}] (L{item['line']}) {item['decision']} ({item['why']})")
            for miss in report["missing_evidence"]:
                print(f"MISSING_EVIDENCE (L{miss['line']} {miss['source']}) {miss['path']}")
            for err in report["format_errors"]:
                print(f"ERROR {err}")
        return 0 if ok else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
