from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/byte-evolve/scripts"))
sys.path.insert(0, str(ROOT / "skills/byte-workflow/scripts"))

import colab_pool  # noqa: E402
import expectation_audit  # noqa: E402
import self_evolve  # noqa: E402


def test_four_super_skills_layout_and_compact_descriptions():
    skills_dir = ROOT / "skills"
    names = sorted(p.name for p in skills_dir.iterdir() if p.is_dir())
    assert names == ["byte-bridge", "byte-do", "byte-evolve", "byte-reframe", "byte-workflow"]
    for name in names:
        sm = skills_dir / name / "SKILL.md"
        assert sm.is_file()
        lines = sm.read_text(encoding="utf-8").splitlines()
        desc = next((ln.split(":", 1)[1].strip() for ln in lines[:8] if ln.startswith("description:")), "")
        assert 10 <= len(desc) <= 200


def test_expectation_audit_scans_multi_harness_and_auto_tick(tmp_path: Path):
    proj = tmp_path / "demo_proj"
    (proj / ".byte-os").mkdir(parents=True)
    (proj / ".byte-os/program.json").write_text(
        json.dumps({"status": "active", "completionCriteria": {"autonomousNoHumanGate": False}}),
        encoding="utf-8",
    )

    # Mock Codex SQLite + rollout
    codex_home = tmp_path / "codex_home"
    codex_home.mkdir()
    rollout = codex_home / "rollout.jsonl"
    rollout.write_text(
        json.dumps({
            "timestamp": "2099-01-01T00:00:00Z",
            "type": "response_item",
            "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "不要每次都说自进化，也不用定时任务"}]},
        }) + "\n",
        encoding="utf-8",
    )
    con = sqlite3.connect(codex_home / "state_5.sqlite")
    con.execute("CREATE TABLE threads (id TEXT, title TEXT, cwd TEXT, updated_at INTEGER, rollout_path TEXT)")
    con.execute(
        "INSERT INTO threads VALUES (?, ?, ?, ?, ?)",
        ("01aabbcc", "t", str(proj), 4102444800, str(rollout)),
    )
    con.commit()
    con.close()

    # Mock Antigravity transcript
    ag_dir = tmp_path / "ag_brain" / "sess1234" / ".system_generated" / "logs"
    ag_dir.mkdir(parents=True)
    (ag_dir / "transcript.jsonl").write_text(
        json.dumps({
            "type": "USER_INPUT",
            "created_at": "2099-01-01T01:00:00Z",
            "content": f"<USER_REQUEST>在 {proj.name} 合并太多 skills 借鉴 super agent</USER_REQUEST>",
        }) + "\n",
        encoding="utf-8",
    )

    skill_root = tmp_path / "skills_home"
    (skill_root / "byte-do").mkdir(parents=True)
    (skill_root / "byte-bridge").mkdir(parents=True)
    (skill_root / "byte-workflow").mkdir(parents=True)
    (skill_root / "byte-evolve" / "scripts").mkdir(parents=True)
    (skill_root / "byte-evolve" / "scripts" / "self_evolve.py").write_text("# stub\n", encoding="utf-8")

    res = expectation_audit.scan_project(
        proj,
        days=3.0,
        write=True,
        codex_home=codex_home,
        brain_dir=tmp_path / "ag_brain",
        claude_projects_dir=tmp_path / "claude_missing",
        skill_roots=[skill_root],
    )
    assert res["harnesses"]["codex"]["userRequests"] == 1
    assert res["harnesses"]["antigravity"]["userRequests"] == 1
    by_id = {c["id"]: c for c in res["categories"]}
    assert by_id["self_evolve_auto"]["status"] == "gap"
    assert by_id["skill_minimalism"]["status"] == "met"
    assert (proj / ".byte-os/expectation-audit.json").is_file()

    # Test zero-cron auto-tick runs once then skips when fresh
    t1 = self_evolve.cmd_auto_tick(proj, event_threshold=2, cadence_hours=6.0)
    assert t1["due"] is True
    t2 = self_evolve.cmd_auto_tick(proj, event_threshold=2, cadence_hours=6.0)
    assert t2["due"] is False and t2["status"] == "not_due"


def test_colab_stop_all_uses_session_flag_and_verifies_zero_active():
    cmds: list[list[str]] = []
    usage_calls = 0

    def _fake_run(cmd, **kw):
        nonlocal usage_calls
        cmds.append(list(cmd))
        if cmd[1] == "usage":
            usage_calls += 1
            if usage_calls == 1:
                return SimpleNamespace(returncode=0, stdout="Current balance: 100.0 compute units\nUsage rate: 2.7/hr\nActive assignments: 1\n", stderr="")
            return SimpleNamespace(returncode=0, stdout="Current balance: 100.0 compute units\nUsage rate: 0.0/hr\nActive assignments: 0\n", stderr="")
        if cmd[1] == "sessions":
            return SimpleNamespace(returncode=0, stdout="[?] gpu-g4-xyz | Hardware: G4 | Shape: Standard\n", stderr="")
        if cmd[1] == "stop":
            assert cmd[2] == "-s" and cmd[3] == "gpu-g4-xyz"
            return SimpleNamespace(returncode=0, stdout="Session terminated.", stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr="unexpected")

    with patch.object(colab_pool.subprocess, "run", side_effect=_fake_run):
        res = colab_pool.stop_all_sessions(cli_bin="/usr/local/bin/colab", dry_run=False)
    assert res["ok"] is True
    assert res["remainingActive"] == 0
    assert res["stopped"] == ["gpu-g4-xyz"]
    assert any(c[:4] == ["/usr/local/bin/colab", "stop", "-s", "gpu-g4-xyz"] for c in cmds)
