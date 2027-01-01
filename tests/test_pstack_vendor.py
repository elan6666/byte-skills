from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
VENDOR_DIR = ROOT / "skills" / "byte-do" / "references" / "pstack"
MANIFEST = VENDOR_DIR / "manifest.json"
PSTACK_CLI = ROOT / "skills" / "byte-do" / "scripts" / "pstack.mjs"
VENDOR_SCRIPT = ROOT / "scripts" / "vendor_pstack.py"
SPARSE_CLONE = Path(
    "/Users/elan/.gemini/antigravity/brain/50578295-55e5-4d36-aef9-0af7bea012f0/scratch/cursor-plugins"
)


def run_node(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["node", str(PSTACK_CLI), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_vendor_check_matches_upstream_when_present() -> None:
    if not (SPARSE_CLONE / ".git").exists():
        pytest.skip("upstream sparse clone not present in scratch directory")
    res = subprocess.run(
        [sys.executable, "-B", str(VENDOR_SCRIPT), "--check", "--source", str(SPARSE_CLONE)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr + res.stdout


def test_pstack_verify_and_no_stray_skill_md() -> None:
    res = run_node("verify")
    assert res.returncode == 0, res.stderr + res.stdout
    payload = json.loads(res.stdout)
    assert payload["ok"] is True
    assert payload["straySkillMd"] == 0
    assert list(VENDOR_DIR.rglob("SKILL.md")) == []


def test_manifest_files_license_and_exclusions() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert manifest["schema"] == 1
    assert manifest["upstream"]["license"] == "MIT"
    for entry in manifest["entries"]:
        target = VENDOR_DIR / entry["file"]
        assert target.is_file(), f"Missing {target}"
        assert target.name != "SKILL.md"

    license_text = (VENDOR_DIR / "LICENSE").read_text(encoding="utf-8")
    assert "Lauren Tan" in license_text

    excluded = [
        VENDOR_DIR / "skills" / "setup-pstack",
        VENDOR_DIR / "skills" / "poteto-help",
        VENDOR_DIR / "skills" / "statechart",
        VENDOR_DIR / "skills" / "ketchup-video",
        VENDOR_DIR / "skills" / "make-bot-ui",
        VENDOR_DIR / "skills" / "no-comments",
        VENDOR_DIR / "skills" / "recall",
        VENDOR_DIR / "skills" / "poteto-mode" / "playbooks" / "babysit.md",
        VENDOR_DIR / "skills" / "poteto-mode" / "playbooks" / "opening-a-pr.md",
        VENDOR_DIR / "skills" / "poteto-mode" / "playbooks" / "shipping.md",
        VENDOR_DIR / "agents" / "comment-sicko.md",
    ]
    for path in excluded:
        assert not path.exists(), f"Excluded path should not be vendored: {path}"


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("这个提速是真的吗 benchmark", "benchmark-checklist"),
        ("how does the rooms service work", "how"),
        ("帮我对抗审查这段代码", "interrogate"),
        ("现在什么情况，catch me up", "ketchup"),
        ("围绕一个指标持续爬坡优化", "playbook-hillclimb"),
    ],
)
def test_pstack_route_delegates_selection(query: str, expected: str) -> None:
    data = json.loads(run_node("route", query).stdout)
    assert data == json.loads(run_node("route").stdout)
    assert data["decisionOwner"] == "model" and data["matches"] == []
    assert expected in {e["name"] for e in data["catalog"]}
    assert all("triggers" not in e for e in data["catalog"])


def test_pstack_explicit_combination_and_unknown() -> None:
    names = ["benchmark-checklist", "how", "interrogate", "ketchup", "playbook-hillclimb"]
    args = [arg for name in [*names, names[0]] for arg in ("--use", name)]
    data = json.loads(run_node("route", *args).stdout)
    assert [m["name"] for m in data["matches"]] == names
    assert all((ROOT / m["file"]).is_file() for m in data["matches"])
    assert run_node("route", "--use", "missing").returncode != 0


def test_pstack_route_unmatched_and_path() -> None:
    res = run_node("route", "随便聊聊天气")
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)
    assert data["matches"] == []

    path_res = run_node("path", "how")
    assert path_res.returncode == 0, path_res.stderr
    resolved = Path(path_res.stdout.strip())
    assert resolved.is_file()
    assert resolved.name == "SKILL.pstack.md"
