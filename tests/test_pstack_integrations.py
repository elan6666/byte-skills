from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DECISION_LOG = ROOT / "skills" / "byte-workflow" / "scripts" / "decision_log.py"


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(DECISION_LOG), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_decision_log_full_lifecycle_and_sanitization(tmp_path: Path) -> None:
    ledger = tmp_path / ".byte-os" / "decisions.tsv"
    sample_doc = tmp_path / "evidence.md"
    sample_doc.write_text("ok\n", encoding="utf-8")

    assert run_cli("init", "--file", str(ledger)).returncode == 0
    assert run_cli("start", "--file", str(ledger), "--agent", "lead:test", "--prior-range", "none").returncode == 0

    # Sanitization: tabs, newlines, formula prefixes.
    res = run_cli(
        "append",
        "--file",
        str(ledger),
        "--phase",
        "decision",
        "--source",
        "ed-001",
        "--decision",
        "=SUM(A1:A2)\tline2\nline3",
        "--why",
        "+inject",
        "--evidence",
        "evidence.md",
        "--result",
        "adopted",
    )
    assert res.returncode == 0, res.stderr
    raw_lines = ledger.read_text(encoding="utf-8").splitlines()
    assert len(raw_lines) == 3
    cols = raw_lines[2].split("\t")
    assert len(cols) == 7
    assert cols[3].startswith("'=")
    assert cols[4].startswith("'+")

    # Register open feedback and ensure --fail-on-open blocks.
    assert (
        run_cli(
            "register-feedback",
            "--file",
            str(ledger),
            "--source",
            "ed-173:item-orth",
            "--item",
            "Run orthogonal direction check",
            "--owner",
            "t9",
            "--evidence",
            "evidence.md",
        ).returncode
        == 0
    )
    ver_open = run_cli(
        "verify",
        "--file",
        str(ledger),
        "--project",
        str(tmp_path),
        "--fail-on-open",
        "--json",
    )
    assert ver_open.returncode == 1
    payload = json.loads(ver_open.stdout)
    assert payload["open_count"] == 1
    assert payload["open_items"][0]["source"] == "ed-173:item-orth"
    assert payload["missing_evidence"] == []

    # Resolve append-only and verify closed.
    assert (
        run_cli(
            "resolve",
            "--file",
            str(ledger),
            "--source",
            "ed-173:item-orth",
            "--decision",
            "Deferred to slow track after 13:45 cutoff",
            "--why",
            "Compute window exceeded cutoff",
            "--evidence",
            "evidence.md",
            "--status",
            "deferred_slow_track",
        ).returncode
        == 0
    )
    ver_closed = run_cli(
        "verify",
        "--file",
        str(ledger),
        "--project",
        str(tmp_path),
        "--fail-on-open",
        "--json",
    )
    assert ver_closed.returncode == 0, ver_closed.stdout
    payload2 = json.loads(ver_closed.stdout)
    assert payload2["open_count"] == 0
    assert payload2["closed_count"] == 2
    assert payload2["total_rows"] == 4


def test_decision_log_missing_evidence_detection(tmp_path: Path) -> None:
    ledger = tmp_path / "decisions.tsv"
    assert (
        run_cli(
            "register-feedback",
            "--file",
            str(ledger),
            "--source",
            "ed-999:missing",
            "--item",
            "Check file",
            "--owner",
            "t8",
            "--evidence",
            "does/not/exist.md:12",
        ).returncode
        == 0
    )
    ver = run_cli(
        "verify",
        "--file",
        str(ledger),
        "--project",
        str(tmp_path),
        "--fail-on-missing-evidence",
        "--json",
    )
    assert ver.returncode == 1
    data = json.loads(ver.stdout)
    assert len(data["missing_evidence"]) == 1
    assert data["missing_evidence"][0]["path"] == "does/not/exist.md"


def test_pstack_reference_docs_present() -> None:
    assert (ROOT / "skills" / "byte-bridge" / "references" / "arena-and-interrogate.md").is_file()
    assert "Mistake-Class Elimination Ladder" in (
        ROOT / "skills" / "byte-evolve" / "references" / "prose-ablation-and-invariants.md"
    ).read_text(encoding="utf-8")
    assert "Blinding Non-Negotiables" in (
        ROOT / "skills" / "byte-evolve" / "references" / "prose-ablation-and-invariants.md"
    ).read_text(encoding="utf-8")
    assert "Benchmark Checklist" in (
        ROOT / "skills" / "byte-do" / "references" / "modes" / "research.md"
    ).read_text(encoding="utf-8")
    assert "Blast Radius" in (
        ROOT / "skills" / "byte-do" / "references" / "modes" / "review.md"
    ).read_text(encoding="utf-8")
    assert "Decision & Feedback Closure Ledger" in (
        ROOT / "skills" / "byte-workflow" / "references" / "long-running-work.md"
    ).read_text(encoding="utf-8")
