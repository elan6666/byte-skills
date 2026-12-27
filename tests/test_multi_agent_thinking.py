from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = ROOT / "shared" / "multi-agent-thinking.md"
CONSUMERS = (
    "byte-brainstorm",
    "byte-discuss",
    "byte-do",
    "byte-plan",
    "byte-research",
    "byte-review",
    "byte-team",
)


def test_multi_agent_thinking_reference_is_synced():
    assert CANONICAL.exists(), "canonical multi-agent-thinking.md missing"
    expected = CANONICAL.read_bytes()
    for quota in [b"per session", b"hard cap", b"depth 1", b"15-minute"]:
        assert quota not in expected.lower()
    assert b"read-only" not in expected.lower()
    assert b"invoke_subagent" in expected
    assert b"spawn_agent" in expected

    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "sync_shared_references.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr

    for skill in CONSUMERS:
        target = ROOT / "skills" / skill / "references" / "multi-agent-thinking.md"
        assert target.exists(), f"missing synced reference in {skill}"
        assert target.read_bytes() == expected, f"drift in {skill}"


def test_core_thinking_skills_reference_multi_agent_thinking():
    for rel in (
        "skills/byte-do/SKILL.md",
        "skills/byte-team/SKILL.md",
        "skills/byte-brainstorm/SKILL.md",
        "skills/byte-research/SKILL.md",
        "skills/byte-review/SKILL.md",
        "skills/byte-do/references/native-capabilities.md",
    ):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "multi-agent-thinking.md" in text, f"{rel} does not reference multi-agent-thinking.md"
