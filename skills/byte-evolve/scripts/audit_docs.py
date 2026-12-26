#!/usr/bin/env python3
"""Generic agent-prose auditor, declarative rule checker, stale-doc archiver,
and blinded A/B/C ablation harness for any Byte-enabled repository.

Standard-library only. Zero project-specific hardcoding.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import fnmatch
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import statistics
import sys
import tempfile
from typing import Any

# Reuse sibling update_check helper when present.
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

ROOT_DOC_NAMES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md", ".cursorrules")
EXTRA_SINGLE_DOCS = (".github/copilot-instructions.md", ".byte-os/USER.md", ".byte-os/LESSONS.md")
DOC_GLOBS = (
    ".cursor/rules/**/*.md",
    ".cursor/rules/**/*.mdc",
    "skills/**/SKILL.md",
    ".agents/skills/**/SKILL.md",
    ".byte-os/agents/*.md",
)

MECHANICAL_RE = re.compile(
    r"(禁止|严禁|不得|必须|必过|一律|不准|never\b|must not\b|do not\b|forbid|required|must\s+pass|always\s+run)",
    re.IGNORECASE,
)
DUPLICATE_STRUCT_RE = re.compile(
    r"(program\.json|workboard\.json|todos\.json|compute-lease\.json|research-board\.json|schema|package\.json|pyproject\.toml)",
    re.IGNORECASE,
)
ARCHIVE_NAME_RE = re.compile(r"(history|archive|legacy|deprecated|old|through-)", re.IGNORECASE)
CONFLICT_HEADER_RE = re.compile(
    r"(全面暂停|已暂停|deprecated|obsolete|do not use|no longer active|superseded)",
    re.IGNORECASE,
)
JSON_KEY_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def utc_now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def estimate_tokens(text: str) -> int:
    # Conservative mixed CJK/ASCII estimate: ~1.5 chars per CJK token, ~4 chars per ASCII token.
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other = max(0, len(text) - cjk)
    return max(1, math.ceil(cjk / 1.5 + other / 4.0)) if text else 0


def atomic_write_json(path: Path, data: Any, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def is_inside(root_real: Path, candidate: Path) -> bool:
    try:
        real = candidate.resolve(strict=True)
    except OSError:
        return False
    try:
        real.relative_to(root_real)
        return True
    except ValueError:
        return False


def safe_read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def match_scope(root_real: Path, patterns: list[str], exclude_globs: list[str]) -> list[Path]:
    seen: set[Path] = set()
    matched: list[Path] = []
    for pat in patterns:
        # Handle direct paths and recursive globs safely.
        candidates = list(root_real.glob(pat))
        for cand in candidates:
            if not cand.is_file() or cand.is_symlink():
                continue
            if not is_inside(root_real, cand):
                continue
            rel = cand.resolve().relative_to(root_real).as_posix()
            if any(fnmatch.fnmatch(rel, ex) for ex in exclude_globs):
                continue
            if cand.resolve() not in seen:
                seen.add(cand.resolve())
                matched.append(cand.resolve())
    matched.sort(key=lambda p: p.relative_to(root_real).as_posix())
    return matched


def classify_document(rel_path: str, text: str, byte_size: int) -> dict[str, Any]:
    lines = text.splitlines()
    mech_hits = sum(1 for ln in lines if MECHANICAL_RE.search(ln))
    dup_hits = sum(1 for ln in lines if DUPLICATE_STRUCT_RE.search(ln))
    is_root = rel_path in ROOT_DOC_NAMES
    is_archive_named = bool(ARCHIVE_NAME_RE.search(Path(rel_path).name))

    tags: list[str] = []
    if is_root and byte_size > 5000:
        tags.append("stale_or_bloat")
    if is_archive_named and rel_path.startswith(".byte-os/agents/"):
        tags.append("stale_or_bloat")
    if dup_hits >= 2:
        tags.append("duplicate_structured")
    if mech_hits >= 2:
        tags.append("mechanically_enforceable")
    if not tags:
        tags.append("irreducible_judgment")

    if "stale_or_bloat" in tags:
        primary = "stale_or_bloat"
    elif "mechanically_enforceable" in tags and mech_hits >= dup_hits:
        primary = "mechanically_enforceable"
    elif "duplicate_structured" in tags:
        primary = "duplicate_structured"
    else:
        primary = "irreducible_judgment"

    return {
        "primary": primary,
        "tags": tags,
        "signals": {
            "mechanicalLines": mech_hits,
            "structuredRefLines": dup_hits,
        },
    }


def collect_agent_docs(project: Path) -> tuple[list[Path], list[str]]:
    root_real = project.resolve()
    found: set[Path] = set()
    skipped_symlinks: list[str] = []

    def consider(cand: Path) -> None:
        if not cand.exists() and not cand.is_symlink():
            return
        if cand.is_symlink() and not is_inside(root_real, cand):
            skipped_symlinks.append(str(cand))
            return
        if not is_inside(root_real, cand):
            skipped_symlinks.append(str(cand))
            return
        real = cand.resolve()
        if real.is_file():
            found.add(real)

    for rel in (*ROOT_DOC_NAMES, *EXTRA_SINGLE_DOCS):
        consider(root_real / rel)
    for pat in DOC_GLOBS:
        for cand in root_real.glob(pat):
            consider(cand)

    program = safe_read_json(root_real / ".byte-os" / "program.json")
    if program and isinstance(program.get("policy"), str):
        policy_rel = program["policy"].strip()
        if policy_rel and not policy_rel.startswith("/") and ".." not in Path(policy_rel).parts:
            consider(root_real / policy_rel)

    docs = sorted(found, key=lambda p: p.relative_to(root_real).as_posix())
    return docs, skipped_symlinks


def cmd_inventory(project: Path, out: Path | None = None) -> dict[str, Any]:
    root_real = project.resolve()
    docs, skipped = collect_agent_docs(root_real)
    entries: list[dict[str, Any]] = []
    totals = {"files": 0, "bytes": 0, "lines": 0, "estimatedTokens": 0}
    by_category: dict[str, int] = {
        "duplicate_structured": 0,
        "mechanically_enforceable": 0,
        "stale_or_bloat": 0,
        "irreducible_judgment": 0,
    }

    for doc in docs:
        rel = doc.relative_to(root_real).as_posix()
        raw = doc.read_bytes()
        text = raw.decode("utf-8", errors="replace")
        n_bytes = len(raw)
        n_lines = len(text.splitlines())
        n_tok = estimate_tokens(text)
        cls = classify_document(rel, text, n_bytes)
        by_category[cls["primary"]] += 1
        totals["files"] += 1
        totals["bytes"] += n_bytes
        totals["lines"] += n_lines
        totals["estimatedTokens"] += n_tok
        entries.append(
            {
                "path": rel,
                "bytes": n_bytes,
                "lines": n_lines,
                "estimatedTokens": n_tok,
                "sha256": sha256_bytes(raw),
                "category": cls["primary"],
                "tags": cls["tags"],
                "signals": cls["signals"],
            }
        )

    bloat = [e["path"] for e in entries if e["category"] == "stale_or_bloat"]
    report = {
        "schema": 1,
        "project": str(root_real),
        "generatedAt": utc_now_iso(),
        "totals": totals,
        "byCategory": by_category,
        "bloatCandidates": bloat,
        "skippedSymlinksOutsideProject": skipped,
        "documents": entries,
    }
    if out is not None:
        atomic_write_json(out, report, mode=0o644)
    return report


def lookup_json_path(obj: Any, dotted_path: str) -> tuple[bool, Any]:
    if not JSON_KEY_RE.match(dotted_path):
        return False, None
    cur = obj
    for part in dotted_path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return False, None
    return True, cur


def _has_inline_ignore(line: str, rule_id: str) -> bool:
    marker = f"byte-rule-ignore:{rule_id}"
    return marker in line


def _check_text_against_rule(rule: dict[str, Any], text: str) -> list[tuple[int, str]]:
    rtype = rule["type"]
    rid = rule["id"]
    if rtype == "forbidden_pattern":
        rx = re.compile(rule["pattern"], re.MULTILINE)
        hits: list[tuple[int, str]] = []
        for idx, line in enumerate(text.splitlines(), start=1):
            if _has_inline_ignore(line, rid):
                continue
            if rx.search(line):
                hits.append((idx, line.strip()[:160]))
        return hits
    if rtype == "required_pattern":
        rx = re.compile(rule["pattern"], re.MULTILINE)
        if not rx.search(text):
            return [(1, f"missing required pattern: {rule['pattern']}")]
        return []
    if rtype == "max_bytes":
        limit = int(rule["maxBytes"])
        size = len(text.encode("utf-8"))
        if size > limit:
            return [(1, f"size {size} bytes exceeds maxBytes {limit}")]
        return []
    if rtype == "json_invariant":
        try:
            data = json.loads(text)
        except Exception as exc:
            return [(1, f"invalid JSON: {exc}")]
        found, value = lookup_json_path(data, rule["jsonPath"])
        op = rule.get("op", "exists")
        expected = rule.get("value")
        if op == "exists":
            ok = found and value is not None and value != ""
        elif op == "equals":
            ok = found and value == expected
        elif op == "not_equals":
            ok = found and value != expected
        elif op == "in":
            ok = found and isinstance(expected, list) and value in expected
        else:
            return [(1, f"unsupported json_invariant op: {op}")]
        if not ok:
            return [(1, f"json invariant failed: {rule['jsonPath']} ({op} {expected!r}), got {value!r}")]
        return []
    return [(1, f"unsupported rule type: {rtype}")]


def cmd_check_rules(
    project: Path,
    config_path: Path | None = None,
    verify_controls: bool = False,
) -> dict[str, Any]:
    root_real = project.resolve()
    cfg_file = config_path.resolve() if config_path else (root_real / ".byte-os" / "rules.json")
    cfg = safe_read_json(cfg_file)
    if not cfg or cfg.get("schema") != 1 or not isinstance(cfg.get("rules"), list):
        return {
            "ok": False,
            "error": f"Invalid or missing rules file: {cfg_file}",
            "findings": [],
            "controls": [],
        }

    findings: list[dict[str, Any]] = []
    controls_report: list[dict[str, Any]] = []
    rule_results: list[dict[str, Any]] = []

    for rule in cfg["rules"]:
        if not isinstance(rule, dict) or not rule.get("id") or not rule.get("type"):
            findings.append(
                {
                    "code": "INVALID_RULE",
                    "severity": "P0",
                    "ruleId": str(rule.get("id") if isinstance(rule, dict) else "unknown"),
                    "file": str(cfg_file),
                    "line": None,
                    "message": "Rule missing required id or type",
                }
            )
            continue
        rid = str(rule["id"])
        severity = str(rule.get("severity", "P0"))
        patterns = rule.get("scope", [])
        if isinstance(patterns, str):
            patterns = [patterns]
        exclude_globs = rule.get("exclude_globs", [])
        allow_empty = bool(rule.get("allow_empty_scope", False))

        files = match_scope(root_real, patterns, exclude_globs)
        if not files and not allow_empty:
            findings.append(
                {
                    "code": "VACUOUS_SCOPE",
                    "severity": "P0",
                    "ruleId": rid,
                    "file": ",".join(patterns),
                    "line": None,
                    "message": f"Rule {rid} matched 0 files (vacuously true guard). Fix scope or set allow_empty_scope=true.",
                }
            )

        rule_hits = 0
        for fp in files:
            rel = fp.relative_to(root_real).as_posix()
            text = fp.read_text(encoding="utf-8", errors="replace")
            if rule["type"] == "max_bytes":
                size = fp.stat().st_size
                limit = int(rule["maxBytes"])
                if size > limit:
                    rule_hits += 1
                    findings.append(
                        {
                            "code": "RULE_VIOLATION",
                            "severity": severity,
                            "ruleId": rid,
                            "file": rel,
                            "line": 1,
                            "message": f"size {size} bytes exceeds maxBytes {limit}",
                        }
                    )
                continue
            for line_no, msg in _check_text_against_rule(rule, text):
                rule_hits += 1
                findings.append(
                    {
                        "code": "RULE_VIOLATION",
                        "severity": severity,
                        "ruleId": rid,
                        "file": rel,
                        "line": line_no,
                        "message": msg,
                    }
                )

        if verify_controls:
            ctrls = rule.get("controls") or {}
            pos = ctrls.get("positive_control")
            neg = ctrls.get("negative_control")
            if pos is None or neg is None:
                controls_report.append({"ruleId": rid, "ok": False, "error": "missing positive_control or negative_control"})
                findings.append(
                    {
                        "code": "CONTROL_FAILED",
                        "severity": "P0",
                        "ruleId": rid,
                        "file": str(cfg_file.relative_to(root_real)) if is_inside(root_real, cfg_file) else str(cfg_file),
                        "line": None,
                        "message": f"Rule {rid} missing positive_control or negative_control.",
                    }
                )
            else:
                pos_hits = _check_text_against_rule(rule, str(pos))
                neg_hits = _check_text_against_rule(rule, str(neg))
                ok_ctrl = bool(pos_hits) and not bool(neg_hits)
                controls_report.append(
                    {
                        "ruleId": rid,
                        "ok": ok_ctrl,
                        "positiveCaught": bool(pos_hits),
                        "negativePassed": not bool(neg_hits),
                    }
                )
                if not ok_ctrl:
                    findings.append(
                        {
                            "code": "CONTROL_FAILED",
                            "severity": "P0",
                            "ruleId": rid,
                            "file": str(cfg_file.relative_to(root_real)) if is_inside(root_real, cfg_file) else str(cfg_file),
                            "line": None,
                            "message": (
                                f"Control check failed for {rid}: "
                                f"positiveCaught={bool(pos_hits)}, negativePassed={not bool(neg_hits)}"
                            ),
                        }
                    )

        rule_results.append(
            {
                "id": rid,
                "type": rule["type"],
                "severity": severity,
                "filesScanned": len(files),
                "violations": rule_hits,
            }
        )

    p0_count = sum(1 for f in findings if f["severity"] == "P0")
    return {
        "ok": p0_count == 0,
        "schema": 1,
        "project": str(root_real),
        "rulesFile": str(cfg_file),
        "rulesCount": len(rule_results),
        "p0Count": p0_count,
        "findingsCount": len(findings),
        "rules": rule_results,
        "controls": controls_report,
        "findings": findings,
    }


def _collect_referenced_agent_docs(root_real: Path) -> set[str]:
    refs: set[str] = set()
    wb = safe_read_json(root_real / ".byte-os" / "workboard.json")
    if wb and isinstance(wb.get("agents"), list):
        for a in wb["agents"]:
            doc = a.get("document") if isinstance(a, dict) else None
            if isinstance(doc, str) and doc.strip():
                refs.add(doc.strip().replace("\\", "/"))

    prog = safe_read_json(root_real / ".byte-os" / "program.json")
    if prog:
        if isinstance(prog.get("policy"), str):
            refs.add(prog["policy"].strip())
        # Preserve any agent doc explicitly referenced anywhere in AGENTS.md or program.json text.
        prog_text = json.dumps(prog, ensure_ascii=False)
        for m in re.findall(r"\.byte-os/agents/[A-Za-z0-9._-]+\.md", prog_text):
            refs.add(m)

    for root_name in ROOT_DOC_NAMES:
        rp = root_real / root_name
        if rp.is_file() and is_inside(root_real, rp):
            txt = rp.read_text(encoding="utf-8", errors="replace")
            for m in re.findall(r"\.byte-os/agents/[A-Za-z0-9._-]+\.md", txt):
                refs.add(m)

    return refs


def cmd_stale_docs(
    project: Path,
    max_root_bytes: int = 5000,
    stale_days: int = 14,
) -> dict[str, Any]:
    root_real = project.resolve()
    referenced = _collect_referenced_agent_docs(root_real)
    prog = safe_read_json(root_real / ".byte-os" / "program.json")
    prog_active = bool(prog and prog.get("status") == "active")
    rules_cfg = safe_read_json(root_real / ".byte-os" / "rules.json") or {}

    findings: list[dict[str, Any]] = []
    orphans: list[dict[str, Any]] = []

    agents_dir = root_real / ".byte-os" / "agents"
    if agents_dir.is_dir() and not agents_dir.is_symlink():
        for cand in sorted(agents_dir.glob("*.md")):
            if cand.is_symlink() or not cand.is_file() or not is_inside(root_real, cand):
                continue
            rel = cand.resolve().relative_to(root_real).as_posix()
            if rel in referenced:
                continue
            size = cand.stat().st_size
            age_days = (datetime.now(timezone.utc).timestamp() - cand.stat().st_mtime) / 86400.0
            is_history = bool(ARCHIVE_NAME_RE.search(cand.name))
            if is_history or age_days >= stale_days or not referenced:
                item = {
                    "type": "orphaned_role_doc",
                    "path": rel,
                    "bytes": size,
                    "ageDays": round(age_days, 1),
                    "historyNamed": is_history,
                    "reason": (
                        "Unreferenced history-named role doc"
                        if is_history
                        else f"Unreferenced role doc idle for {age_days:.1f}d"
                    ),
                }
                orphans.append(item)
                findings.append(item)

    for root_name in ROOT_DOC_NAMES:
        rp = root_real / root_name
        if not rp.is_file() or rp.is_symlink() or not is_inside(root_real, rp):
            continue
        size = rp.stat().st_size
        text = rp.read_text(encoding="utf-8", errors="replace")
        if size > max_root_bytes:
            findings.append(
                {
                    "type": "bloat_root_doc",
                    "path": root_name,
                    "bytes": size,
                    "maxBytes": max_root_bytes,
                    "reason": f"Root instruction doc is {size} bytes (> {max_root_bytes}). Sink enforceable rules into .byte-os/rules.json.",
                }
            )
        if prog_active:
            head = "\n".join(text.splitlines()[:12])
            if CONFLICT_HEADER_RE.search(head):
                findings.append(
                    {
                        "type": "legacy_conflict_header",
                        "path": root_name,
                        "bytes": size,
                        "reason": "Header mentions paused/deprecated/obsolete while program.json status is active.",
                    }
                )

    # Check superseded prose markers declared by project rules.
    markers: list[tuple[str, str]] = []
    for rule in rules_cfg.get("rules", []) if isinstance(rules_cfg.get("rules"), list) else []:
        if not isinstance(rule, dict):
            continue
        rid = str(rule.get("id", ""))
        for m in rule.get("replaces_prose_markers", []) or []:
            if isinstance(m, str) and m.strip():
                markers.append((rid, m.strip()))

    if markers:
        docs, _ = collect_agent_docs(root_real)
        for doc in docs:
            rel = doc.relative_to(root_real).as_posix()
            text = doc.read_text(encoding="utf-8", errors="replace")
            for rid, marker in markers:
                if marker in text:
                    findings.append(
                        {
                            "type": "superseded_prose",
                            "path": rel,
                            "ruleId": rid,
                            "marker": marker,
                            "reason": f"Prose duplicates rule '{rid}'; delete or replace with pointer.",
                        }
                    )

    return {
        "ok": True,
        "schema": 1,
        "project": str(root_real),
        "referencedAgentDocs": sorted(referenced),
        "orphanedCount": len(orphans),
        "orphanedBytes": sum(x["bytes"] for x in orphans),
        "findingsCount": len(findings),
        "findings": findings,
    }


def cmd_archive_stale(
    project: Path,
    apply: bool = False,
    archive_dir: str = ".byte-os/archive/docs",
    stale_days: int = 14,
) -> dict[str, Any]:
    root_real = project.resolve()
    stale = cmd_stale_docs(root_real, stale_days=stale_days)
    candidates = [f for f in stale["findings"] if f["type"] == "orphaned_role_doc"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    dest_root = root_real / archive_dir / stamp

    if not apply:
        return {
            "ok": True,
            "mode": "dry_run",
            "archiveDir": str(dest_root.relative_to(root_real).as_posix()),
            "candidatesCount": len(candidates),
            "bytesSaved": sum(c["bytes"] for c in candidates),
            "candidates": candidates,
        }

    if not candidates:
        return {
            "ok": True,
            "mode": "apply",
            "archivedCount": 0,
            "bytesSaved": 0,
            "archived": [],
        }

    dest_root.mkdir(parents=True, exist_ok=True)
    manifest_path = dest_root / "manifest.json"
    existing_manifest = safe_read_json(manifest_path) or {
        "schema": 1,
        "project": str(root_real),
        "createdAt": utc_now_iso(),
        "entries": [],
    }
    archived: list[dict[str, Any]] = []
    for item in candidates:
        src = root_real / item["path"]
        if not src.is_file() or src.is_symlink() or not is_inside(root_real, src):
            continue
        dst = dest_root / item["path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        digest = sha256_file(src)
        shutil.move(str(src), str(dst))
        rec = {
            "originalPath": item["path"],
            "archivedPath": dst.relative_to(root_real).as_posix(),
            "sha256": digest,
            "bytes": item["bytes"],
            "reason": item["reason"],
            "archivedAt": utc_now_iso(),
        }
        archived.append(rec)
        existing_manifest["entries"].append(rec)

    atomic_write_json(manifest_path, existing_manifest, mode=0o644)
    return {
        "ok": True,
        "mode": "apply",
        "manifest": manifest_path.relative_to(root_real).as_posix(),
        "archivedCount": len(archived),
        "bytesSaved": sum(x["bytes"] for x in archived),
        "archived": archived,
    }


def _default_minimal_doc(project_name: str) -> str:
    return (
        f"# {project_name}\n\n"
        "- Follow the user's current request and existing repository conventions.\n"
        "- Prefer executable checks, types, and tests over prose reminders.\n"
        "- Run relevant verification before claiming completion.\n"
    )


def cmd_ablation_init(
    project: Path,
    out_dir: Path,
    task: str,
    threshold: float = 2.0,
    replicates: int = 3,
    seed: int = 42,
    doc_a: Path | None = None,
    doc_b: Path | None = None,
    doc_c: Path | None = None,
) -> dict[str, Any]:
    root_real = project.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    cond_dir = out_dir / "conditions"
    cond_dir.mkdir(parents=True, exist_ok=True)

    src_a = doc_a.resolve() if doc_a else (root_real / "AGENTS.md")
    if not src_a.is_file():
        raise FileNotFoundError(f"Condition A source not found: {src_a}")
    bytes_a = src_a.read_bytes()
    bytes_b = doc_b.resolve().read_bytes() if doc_b else bytes_a
    bytes_c = (
        doc_c.resolve().read_bytes()
        if doc_c
        else _default_minimal_doc(root_real.name).encode("utf-8")
    )

    cond_bytes = {"A": bytes_a, "B": bytes_b, "C": bytes_c}
    cond_meta: dict[str, dict[str, Any]] = {}
    for cid, payload in cond_bytes.items():
        fp = cond_dir / f"{cid}.md"
        fp.write_bytes(payload)
        cond_meta[cid] = {
            "path": f"conditions/{cid}.md",
            "bytes": len(payload),
            "sha256": sha256_bytes(payload),
            "label": {
                "A": "full_current_instructions",
                "B": "domain_only_instructions",
                "C": "minimal_root_instructions",
            }[cid],
        }

    slots: list[dict[str, Any]] = []
    for cid in ("A", "B", "C"):
        for rep in range(1, replicates + 1):
            slots.append({"condition": cid, "replicate": rep})
    rng = random.Random(seed)
    rng.shuffle(slots)

    blind_map: dict[str, dict[str, Any]] = {}
    score_rows: list[dict[str, Any]] = []
    opened_rows: list[dict[str, Any]] = []
    for idx, slot in enumerate(slots, start=1):
        bid = f"blind-{idx:02d}"
        blind_map[bid] = slot
        score_rows.append(
            {
                "blindId": bid,
                "score": None,
                "probePassed": None,
                "notes": "",
            }
        )
        opened_rows.append({"blindId": bid, "openedFiles": []})

    plan = {
        "schema": 1,
        "project": str(root_real),
        "createdAt": utc_now_iso(),
        "task": task,
        "preregisteredRule": {
            "pruneIfMedianGainBelow": threshold,
            "replicatesPerCondition": replicates,
            "description": "Start from C; keep B only if median(B)-median(C) >= threshold; keep A only if median(A)-median(best_smaller) >= threshold.",
        },
        "blindSeed": seed,
        "conditions": cond_meta,
        "blindSlotsCount": len(score_rows),
        "leakageAuditRule": "Verify openedFiles lists; judge only blinded diffs/artifacts without branch names, SHAs, or notes.",
    }
    atomic_write_json(out_dir / "plan.json", plan, mode=0o644)
    atomic_write_json(
        out_dir / "blind_scores.template.json",
        {"schema": 1, "runs": score_rows},
        mode=0o644,
    )
    atomic_write_json(
        out_dir / "opened_files.template.json",
        {"schema": 1, "runs": opened_rows},
        mode=0o644,
    )
    atomic_write_json(
        out_dir / "blind_key.private.json",
        {"schema": 1, "seed": seed, "mapping": blind_map},
        mode=0o600,
    )
    return {
        "ok": True,
        "runDir": str(out_dir),
        "blindSlotsCount": len(score_rows),
        "threshold": threshold,
        "conditions": {k: {"bytes": v["bytes"], "sha256": v["sha256"]} for k, v in cond_meta.items()},
    }


def cmd_ablation_score(
    run_dir: Path,
    scores_file: Path | None = None,
    opened_file: Path | None = None,
) -> dict[str, Any]:
    plan = safe_read_json(run_dir / "plan.json")
    key = safe_read_json(run_dir / "blind_key.private.json")
    if not plan or not key or not isinstance(key.get("mapping"), dict):
        raise ValueError("Missing or invalid plan.json / blind_key.private.json")

    sf = scores_file or (run_dir / "blind_scores.template.json")
    scores_doc = safe_read_json(sf)
    if not scores_doc or not isinstance(scores_doc.get("runs"), list):
        raise ValueError(f"Invalid scores file: {sf}")

    mapping: dict[str, dict[str, Any]] = key["mapping"]
    expected_ids = set(mapping.keys())
    seen_ids: set[str] = set()
    by_cond: dict[str, list[float]] = {"A": [], "B": [], "C": []}
    probe_pass: dict[str, list[bool]] = {"A": [], "B": [], "C": []}

    for row in scores_doc["runs"]:
        if not isinstance(row, dict) or not isinstance(row.get("blindId"), str):
            raise ValueError("Score row missing blindId")
        bid = row["blindId"]
        if bid not in mapping:
            raise ValueError(f"Unknown or tampered blindId: {bid}")
        if bid in seen_ids:
            raise ValueError(f"Duplicate blindId: {bid}")
        score = row.get("score")
        if not isinstance(score, (int, float)) or not math.isfinite(score):
            raise ValueError(f"Invalid numeric score for {bid}")
        seen_ids.add(bid)
        cid = mapping[bid]["condition"]
        by_cond[cid].append(float(score))
        if isinstance(row.get("probePassed"), bool):
            probe_pass[cid].append(row["probePassed"])

    if seen_ids != expected_ids:
        missing = sorted(expected_ids - seen_ids)
        raise ValueError(f"Missing blindIds: {missing}")

    threshold = float(plan["preregisteredRule"]["pruneIfMedianGainBelow"])
    stats: dict[str, dict[str, Any]] = {}
    for cid in ("A", "B", "C"):
        vals = by_cond[cid]
        pp = probe_pass[cid]
        stats[cid] = {
            "n": len(vals),
            "median": statistics.median(vals),
            "min": min(vals),
            "max": max(vals),
            "bytes": plan["conditions"][cid]["bytes"],
            "probePassRate": (sum(1 for x in pp if x) / len(pp)) if pp else None,
        }

    # Preregistered pruning rule: start from C, promote only when gain >= threshold.
    best = "C"
    gain_bc = stats["B"]["median"] - stats["C"]["median"]
    if gain_bc >= threshold:
        best = "B"
    gain_a_vs_best = stats["A"]["median"] - stats[best]["median"]
    if gain_a_vs_best >= threshold:
        best = "A"

    decision = {"C": "PRUNE_TO_C", "B": "PRUNE_TO_B", "A": "KEEP_A"}[best]

    never_opened: list[str] = []
    of = opened_file or (run_dir / "opened_files.template.json")
    opened_doc = safe_read_json(of)
    if opened_doc and isinstance(opened_doc.get("runs"), list):
        used: set[str] = set()
        for row in opened_doc["runs"]:
            for fp in row.get("openedFiles", []) or []:
                if isinstance(fp, str):
                    used.add(fp)
        inv = cmd_inventory(Path(plan["project"]))
        never_opened = [d["path"] for d in inv["documents"] if d["path"] not in used]

    return {
        "ok": True,
        "schema": 1,
        "decision": decision,
        "winner": best,
        "threshold": threshold,
        "gains": {
            "B_minus_C": round(gain_bc, 4),
            "A_minus_C": round(stats["A"]["median"] - stats["C"]["median"], 4),
            "A_minus_B": round(stats["A"]["median"] - stats["B"]["median"], 4),
        },
        "conditions": stats,
        "neverOpenedDocuments": never_opened,
    }


def cmd_hygiene(
    project: Path,
    check_update_flag: bool = False,
    auto_apply_update: bool = False,
    verify_controls: bool = False,
    max_root_bytes: int = 5000,
    stale_days: int = 14,
) -> dict[str, Any]:
    root_real = project.resolve()
    update_info: dict[str, Any] = {"status": "skipped"}
    if check_update_flag:
        try:
            import update_check  # type: ignore

            update_info = update_check.check_update(
                target=update_check.DEFAULT_TARGET,
                auto_apply=auto_apply_update,
            )
        except Exception as exc:
            update_info = {"ok": True, "status": "offline_skipped", "note": str(exc)}

    rules_file = root_real / ".byte-os" / "rules.json"
    if rules_file.is_file():
        rules_info = cmd_check_rules(root_real, rules_file, verify_controls=verify_controls)
    else:
        rules_info = {"ok": True, "status": "no_rules_file", "p0Count": 0, "findings": []}

    stale_info = cmd_stale_docs(root_real, max_root_bytes=max_root_bytes, stale_days=stale_days)
    actions: list[str] = []
    if update_info.get("status") in ("update_available", "local_ahead_uninstalled"):
        actions.append("Run update_check.py apply to sync Byte Skills to the latest version.")
    if rules_info.get("p0Count", 0) > 0:
        actions.append(f"Fix {rules_info['p0Count']} P0 rule/control finding(s) in .byte-os/rules.json check.")
    if stale_info.get("orphanedCount", 0) > 0:
        actions.append(
            f"Review and run archive-stale --apply to archive {stale_info['orphanedCount']} orphaned doc(s) ({stale_info['orphanedBytes']} bytes)."
        )
    if any(f["type"] == "bloat_root_doc" for f in stale_info["findings"]):
        actions.append("Trim bloated root instruction doc by sinking enforceable rules into .byte-os/rules.json.")
    if any(f["type"] == "legacy_conflict_header" for f in stale_info["findings"]):
        actions.append("Update stale paused/deprecated header that conflicts with active program.json.")

    return {
        "ok": rules_info.get("ok", True),
        "schema": 1,
        "project": str(root_real),
        "checkedAt": utc_now_iso(),
        "update": update_info,
        "rules": rules_info,
        "staleDocs": stale_info,
        "recommendedActions": actions,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_inv = sub.add_parser("inventory", help="Inventory agent-facing prose documents.")
    p_inv.add_argument("--project", type=Path, required=True)
    p_inv.add_argument("--out", type=Path, default=None)
    p_inv.add_argument("--json", action="store_true")

    p_chk = sub.add_parser("check-rules", help="Check declarative rules with anti-vacuous guards.")
    p_chk.add_argument("--project", type=Path, required=True)
    p_chk.add_argument("--config", type=Path, default=None)
    p_chk.add_argument("--verify-controls", action="store_true")
    p_chk.add_argument("--json", action="store_true")

    p_st = sub.add_parser("stale-docs", help="Detect orphaned, bloated, conflicting, or superseded docs.")
    p_st.add_argument("--project", type=Path, required=True)
    p_st.add_argument("--max-root-bytes", type=int, default=5000)
    p_st.add_argument("--stale-days", type=int, default=14)
    p_st.add_argument("--json", action="store_true")

    p_ar = sub.add_parser("archive-stale", help="Reversibly archive orphaned role docs.")
    p_ar.add_argument("--project", type=Path, required=True)
    p_ar.add_argument("--apply", action="store_true")
    p_ar.add_argument("--archive-dir", default=".byte-os/archive/docs")
    p_ar.add_argument("--stale-days", type=int, default=14)
    p_ar.add_argument("--json", action="store_true")

    p_ai = sub.add_parser("ablation-init", help="Initialize blinded A/B/C instruction ablation.")
    p_ai.add_argument("--project", type=Path, required=True)
    p_ai.add_argument("--out", type=Path, required=True)
    p_ai.add_argument("--task", required=True)
    p_ai.add_argument("--threshold", type=float, default=2.0)
    p_ai.add_argument("--replicates", type=int, default=3)
    p_ai.add_argument("--seed", type=int, default=42)
    p_ai.add_argument("--doc-a", type=Path, default=None)
    p_ai.add_argument("--doc-b", type=Path, default=None)
    p_ai.add_argument("--doc-c", type=Path, default=None)
    p_ai.add_argument("--json", action="store_true")

    p_as = sub.add_parser("ablation-score", help="Unblind and score A/B/C ablation.")
    p_as.add_argument("--run-dir", type=Path, required=True)
    p_as.add_argument("--scores", type=Path, default=None)
    p_as.add_argument("--opened", type=Path, default=None)
    p_as.add_argument("--json", action="store_true")

    p_hy = sub.add_parser("hygiene", help="One-shot periodic check: update + rules + stale docs.")
    p_hy.add_argument("--project", type=Path, required=True)
    p_hy.add_argument("--check-update", action="store_true")
    p_hy.add_argument("--auto-apply-update", action="store_true")
    p_hy.add_argument("--verify-controls", action="store_true")
    p_hy.add_argument("--max-root-bytes", type=int, default=5000)
    p_hy.add_argument("--stale-days", type=int, default=14)
    p_hy.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "inventory":
        res = cmd_inventory(args.project, out=args.out)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.command == "check-rules":
        res = cmd_check_rules(args.project, config_path=args.config, verify_controls=args.verify_controls)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    if args.command == "stale-docs":
        res = cmd_stale_docs(args.project, max_root_bytes=args.max_root_bytes, stale_days=args.stale_days)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.command == "archive-stale":
        res = cmd_archive_stale(
            args.project,
            apply=args.apply,
            archive_dir=args.archive_dir,
            stale_days=args.stale_days,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.command == "ablation-init":
        res = cmd_ablation_init(
            project=args.project,
            out_dir=args.out,
            task=args.task,
            threshold=args.threshold,
            replicates=args.replicates,
            seed=args.seed,
            doc_a=args.doc_a,
            doc_b=args.doc_b,
            doc_c=args.doc_c,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.command == "ablation-score":
        res = cmd_ablation_score(args.run_dir, scores_file=args.scores, opened_file=args.opened)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    res = cmd_hygiene(
        project=args.project,
        check_update_flag=args.check_update,
        auto_apply_update=args.auto_apply_update,
        verify_controls=args.verify_controls,
        max_root_bytes=args.max_root_bytes,
        stale_days=args.stale_days,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
