from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFRAME_SCRIPT = ROOT / "skills" / "byte-reframe" / "scripts" / "reframe_check.py"


def test_reframe_shared_reference_sync_and_byte_do_hooks() -> None:
    canonical = ROOT / "shared" / "unanchored-reframe.md"
    do_copy = ROOT / "skills" / "byte-do" / "references" / "unanchored-reframe.md"
    reframe_copy = ROOT / "skills" / "byte-reframe" / "references" / "unanchored-reframe.md"
    assert canonical.is_file()
    assert do_copy.read_bytes() == canonical.read_bytes()
    assert reframe_copy.read_bytes() == canonical.read_bytes()

    byte_do_skill = (ROOT / "skills" / "byte-do" / "SKILL.md").read_text(encoding="utf-8")
    assert "unanchored-reframe" in byte_do_skill
    assert "byte-reframe" in byte_do_skill
    for mode in ("brainstorm.md", "research.md", "plan.md"):
        text = (ROOT / "skills" / "byte-do" / "references" / "modes" / mode).read_text(encoding="utf-8")
        assert "unanchored-reframe.md" in text


def test_reframe_check_cli_accepts_complete_and_rejects_sycophantic(tmp_path: Path) -> None:
    good = tmp_path / "good.md"
    good.write_text(
        "\n".join([
            "# Analysis",
            "## Premise Audit",
            "- Merged A and B because both measure the same confounder; dropped C as out of scope.",
            "## MECE Dimensions",
            "- Dimension 1: Data custody and split independence.",
            "- Dimension 2: Model calibration and centering invariance.",
            "## Sharpen & Reframe",
            "- Rawest source: original counts matrix and equation proof.",
            "- External verification gate: pre-registered orthogonal control.",
            "- Analogy boundary: cross-field signal processing analogy breaks under missing rows.",
        ]),
        encoding="utf-8",
    )
    ok_res = subprocess.run(
        [sys.executable, "-B", str(REFRAME_SCRIPT), "--check-file", str(good), "--mode", "full", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok_res.returncode == 0, ok_res.stderr
    assert json.loads(ok_res.stdout)["ok"] is True

    weak = tmp_path / "weak.md"
    weak.write_text("Yes, I totally agree with both A and B. Let's do A and B as asked.\n", encoding="utf-8")
    bad_res = subprocess.run(
        [sys.executable, "-B", str(REFRAME_SCRIPT), "--check-file", str(weak), "--mode", "full", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad_res.returncode == 1
    payload = json.loads(bad_res.stdout)
    assert payload["ok"] is False
    assert "mece_dimensions" in payload["missing"]
    assert "external_judge" in payload["missing"]
