from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/byte-reframe/scripts"))
sys.path.insert(0, str(ROOT / "skills/byte-bridge/scripts"))
sys.path.insert(0, str(ROOT / "skills/byte-evolve/scripts"))
sys.path.insert(0, str(ROOT / "skills/byte-workflow/scripts"))

import decision_log  # noqa: E402
import reframe_check  # noqa: E402
import self_evolve  # noqa: E402
import seminar_ctl  # noqa: E402
import skill_hooks  # noqa: E402
import zero_token_watch  # noqa: E402


def _make_linked_project(tmp_path: Path) -> Path:
    import hashlib
    proj = tmp_path / "linked_proj"
    byte_os = proj / ".byte-os"
    byte_os.mkdir(parents=True)
    (proj / "README.md").write_text("# Demo\n", encoding="utf-8")
    readme_sha = hashlib.sha256(b"# Demo\n").hexdigest()
    lead = "antigravity:app:11111111-1111-1111-1111-111111111111"
    owner = "codex:app:22222222-2222-2222-2222-222222222222"
    handoff_dir = byte_os / "handoffs" / "role-t9"
    handoff_dir.mkdir(parents=True)
    prep_obj = {
        "id": "role-t9",
        "state": "prepared",
        "version": 1,
        "at": "2026-12-31T00:00:00Z",
        "from": lead,
        "to": owner,
        "task": "Verify linkage",
        "brief": {"path": "README.md", "sha256": readme_sha},
    }
    prep_bytes = json.dumps(prep_obj, ensure_ascii=False, indent=2).encode("utf-8")
    (handoff_dir / "prepared.json").write_bytes(prep_bytes)
    req_sha = hashlib.sha256(prep_bytes).hexdigest()
    prog = {
        "version": 1,
        "status": "active",
        "objective": "Verify 5-skill code linkage",
        "lead": lead,
        "policy": "README.md",
        "reframePolicy": {"enabled": True, "seminarOpeningRequired": True},
        "autonomousDecisionPolicy": {"enabled": True, "defaultMode": "autonomous_within_scope"},
        "lanes": [
            {
                "id": "t9",
                "title": "Worker T9",
                "dir": "lanes/t9",
                "owner": owner,
                "handoff": "role-t9",
                "requestSha256": req_sha,
            }
        ],
    }
    (byte_os / "program.json").write_text(json.dumps(prog, ensure_ascii=False, indent=2), encoding="utf-8")
    (proj / "lanes/t9/events").mkdir(parents=True)
    return proj


def test_reframe_recommend_tiers(tmp_path: Path) -> None:
    proj = _make_linked_project(tmp_path)
    r_skip = reframe_check.recommend_tier("fix typo in lint format", project=proj, context="auto")
    assert r_skip["tier"] == "skip"
    r_light = reframe_check.recommend_tier("diagnose bottleneck in API latency", project=proj, context="auto")
    assert r_light["tier"] == "light"
    r_full = reframe_check.recommend_tier("新版本立项与方向抉择", project=proj, context="auto")
    assert r_full["tier"] == "full"
    assert r_full["autonomousDecisionRecommended"] is True
    assert r_full["elevationOrder"] == [
        "whole_system",
        "long_horizon",
        "generalize_before_specialize",
        "tactical_execution",
    ]
    r_arch = reframe_check.recommend_tier("优化整体协作与持续加接口调度机制", project=proj, context="auto")
    assert r_arch["antiBandAidCheck"] is True
    assert r_skip["elevationOrder"] == []
    assert r_skip["antiBandAidCheck"] is False


def test_seminar_open_reframe_close_records_ledger_and_stall_trigger(tmp_path: Path) -> None:
    proj = _make_linked_project(tmp_path)
    ledger = proj / ".byte-os" / "decisions.tsv"
    decision_log.ensure_header(ledger)
    # Two governance-only events without empirical metrics trigger governance_stall
    ev_dir = proj / "lanes/t9/events"
    (ev_dir / "ev-1.md").write_text("# 协调治理同步\n更新规则文档与技能清单。\n", encoding="utf-8")
    (ev_dir / "ev-2.md").write_text("# 规则与交接文档\n调整 policy 与 handoff 说明。\n", encoding="utf-8")

    trig = seminar_ctl.evaluate_triggers(proj)
    kinds = {t["kind"] for t in trig["triggers"]}
    assert "governance_stall" in kinds
    stall_t = next(t for t in trig["triggers"] if t["kind"] == "governance_stall")
    assert stall_t["recommendedReframe"] == "full"
    assert stall_t["autonomousDecision"] is True

    opened = seminar_ctl.open_seminar(
        proj,
        actor="lead",
        title="架构抉择研讨",
        members=["t9"],
        opening="对比方案 A 与方案 B，选出波次 1 执行方案。",
        reframe="auto",
        extra_dbs=[],
    )
    rid = opened["roomId"]
    room_rec = json.loads((proj / ".byte-os" / "seminars" / f"{rid}.json").read_text(encoding="utf-8"))
    assert room_rec["reframeMode"] == "full"
    assert "Reframe:full" in room_rec["posts"][0]["text"]

    closed = seminar_ctl.close_seminar(
        proj,
        room_id=rid,
        summary="选定方案 B 并启动实跑。",
        extra_dbs=[],
    )
    assert closed["recordedDecision"] is True
    rows, errs = decision_log.load_rows(ledger)
    assert not errs and len(rows) == 1
    assert rows[0]["decision"].startswith("[reframe:full][seminar]")


def test_self_evolve_detects_unused_capability_watch_and_program_status(tmp_path: Path) -> None:
    proj = _make_linked_project(tmp_path)
    ledger = proj / ".byte-os" / "decisions.tsv"
    decision_log.append_row(
        ledger,
        phase="plan",
        source="lead",
        decision="ordinary update without reframe tag",
        why="test dead-link detection",
        evidence="README.md",
        result="adopted",
    )
    ev_dir = proj / "lanes/t9/events"
    (ev_dir / "ev-g1.md").write_text("# 协调文档\n只更新了治理与规则。\n", encoding="utf-8")
    (ev_dir / "ev-g2.md").write_text("# 再一轮文档\n继续写协调手账。\n", encoding="utf-8")

    pulse = self_evolve.cmd_pulse(proj, force=True, verify_controls=False)
    assert pulse["reframeSignal"]["recommendedTier"] == "full"
    unused_ids = {u["id"] for u in pulse["featureUtilization"]["unused"]}
    assert "reframe_not_logged_in_decisions" in unused_ids
    prop_kinds = {p["kind"] for p in pulse["proposals"]}
    assert "reframe_trigger" in prop_kinds
    assert "unused_capability" in prop_kinds

    # program.mjs status surfaces policies & cached selfEvolve reframe/linkage fields
    prog_mjs = ROOT / "skills/byte-do/scripts/program.mjs"
    proc = subprocess.run(
        ["node", str(prog_mjs), "status"],
        cwd=str(proj),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode in (0, 2)
    status_data = json.loads(proc.stdout)
    assert status_data["reframePolicy"]["enabled"] is True
    assert status_data["autonomousDecisionPolicy"]["enabled"] is True
    assert status_data["selfEvolve"]["reframeRecommended"] == "full"
    assert status_data["resolvedSkillHooks"]["post_task"] == ["byte-evolve:learn"]
    assert status_data["learning"]["action"] == "reflect-if-useful"
    assert status_data["selfEvolve"]["unusedCapabilitiesCount"] >= 1

    # zero_token_watch surfaces the same reframe signal when auto-tick runs
    fake_tick = json.dumps({
        "due": True,
        "status": "action_needed",
        "proposals": [1],
        "seminarTriggers": [1],
        "reframeSignal": {"recommendedTier": "full"},
        "featureUtilization": {"unusedCount": 2},
    })
    orig_run = zero_token_watch.subprocess.run
    zero_token_watch.subprocess.run = lambda *a, **kw: subprocess.CompletedProcess(a[0], 0, stdout=fake_tick, stderr="")  # type: ignore[assignment]
    try:
        zt = zero_token_watch.trigger_self_evolve_auto_tick(proj)
    finally:
        zero_token_watch.subprocess.run = orig_run  # type: ignore[assignment]
    assert zt is not None
    assert zt["reframeRecommended"] == "full"
    assert zt["unusedCapabilitiesCount"] == 2
    assert zt["seminarTriggersCount"] == 1


def test_skill_hooks_spi_overlay_seminar_and_dead_link_audit(tmp_path: Path) -> None:
    proj = _make_linked_project(tmp_path)
    # 1. Generic zero-config defaults work out of the box
    default_res = skill_hooks.resolve_hooks(proj)
    assert default_res["hooks"]["seminar_open"] == ["byte-reframe:full"]
    assert default_res["hooks"]["post_decision"] == ["decision-log", "self-evolve"]

    # 2. Add project local skills + domain overlay (one mounted, one unmounted, one missing)
    mounted = proj / ".agents" / "skills" / "domain-planner"
    mounted.mkdir(parents=True)
    (mounted / "SKILL.md").write_text("# Domain Planner\n", encoding="utf-8")
    unmounted = proj / ".agents" / "skills" / "unused-local-skill"
    unmounted.mkdir(parents=True)
    (unmounted / "SKILL.md").write_text("# Unused\n", encoding="utf-8")

    prog_file = proj / ".byte-os" / "program.json"
    prog_obj = json.loads(prog_file.read_text(encoding="utf-8"))
    prog_obj["skillHooks"] = {
        "seminar_open": ["domain-planner"],
        "pre_review": ["nonexistent-skill-xyz"],
    }
    prog_file.write_text(json.dumps(prog_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    res = skill_hooks.resolve_hooks(proj)
    assert res["hooks"]["seminar_open"] == ["byte-reframe:full", "domain-planner"]
    assert res["projectOverlayCount"] == 2

    val = skill_hooks.validate_hooks(proj)
    assert val["ok"] is False
    assert val["missingSkills"] == [{"slot": "pre_review", "skill": "nonexistent-skill-xyz"}]
    assert val["unmountedProjectSkills"] == ["unused-local-skill"]

    # 3. seminar_ctl attaches domain overlay skills into room record & opening prompt
    opened = seminar_ctl.open_seminar(
        proj,
        actor="lead",
        title="Hook Overlay Test",
        members=["t9"],
        opening="Check overlay mounting.",
        extra_dbs=[],
    )
    room_rec = json.loads((proj / ".byte-os" / "seminars" / f"{opened['roomId']}.json").read_text(encoding="utf-8"))
    assert room_rec["attachedSkills"] == ["domain-planner"]
    assert "domain-planner" in room_rec["posts"][0]["text"]

    # 4. self_evolve surfaces broken hook & unmounted local skill; program.mjs exposes resolvedSkillHooks
    pulse = self_evolve.cmd_pulse(proj, force=True, verify_controls=False)
    unused_ids = {u["id"] for u in pulse["featureUtilization"]["unused"]}
    assert "broken_skill_hook" in unused_ids
    assert "unmounted_project_skills" in unused_ids

    prog_mjs = ROOT / "skills/byte-do/scripts/program.mjs"
    proc = subprocess.run(
        ["node", str(prog_mjs), "status"],
        cwd=str(proj),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode in (0, 2)
    status_data = json.loads(proc.stdout)
    assert status_data["resolvedSkillHooks"]["seminar_open"] == ["byte-reframe:full", "domain-planner"]


def test_open_hooks_frontmatter_autodiscovery_and_team_compose(tmp_path: Path) -> None:
    proj = _make_linked_project(tmp_path)
    # 1. Generic defaults include team_compose out of the box
    base = skill_hooks.resolve_hooks(proj)
    assert base["hooks"]["team_compose"] == ["byte-reframe:light", "byte-bridge:team"]

    # 2. A local skill self-registers via YAML frontmatter WITHOUT touching program.json
    auto_skill = proj / ".agents" / "skills" / "auto-composer"
    auto_skill.mkdir(parents=True)
    (auto_skill / "SKILL.md").write_text(
        "---\n"
        "name: auto-composer\n"
        "hooks: [team_compose, custom_interface_1]\n"
        "---\n"
        "# Auto Composer\n",
        encoding="utf-8",
    )

    # 3. Overlay also adds a brand-new unknown slot `custom_interface_2` and disables `byte-bridge:team`
    prog_file = proj / ".byte-os" / "program.json"
    prog_obj = json.loads(prog_file.read_text(encoding="utf-8"))
    prog_obj["skillHooks"] = {
        "custom_interface_2": ["auto-composer"],
        "disabled": ["byte-bridge:team"],
    }
    prog_file.write_text(json.dumps(prog_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    res = skill_hooks.resolve_hooks(proj)
    assert "auto-composer" in res["autoDiscovered"]
    assert "custom_interface_1" in res["customSlots"]
    assert "custom_interface_2" in res["customSlots"]
    assert res["hooks"]["team_compose"] == ["byte-reframe:light", "auto-composer"]
    assert res["hooks"]["custom_interface_1"] == ["auto-composer"]
    assert res["hooks"]["custom_interface_2"] == ["auto-composer"]

    # 4. Self-registered skill is NOT flagged as unmounted
    val = skill_hooks.validate_hooks(proj)
    assert val["ok"] is True
    assert val["unmountedProjectSkills"] == []

    # 5. program.mjs status also discovers frontmatter hooks & preserves custom slots
    prog_mjs = ROOT / "skills/byte-do/scripts/program.mjs"
    proc = subprocess.run(
        ["node", str(prog_mjs), "status"],
        cwd=str(proj),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode in (0, 2)
    status_data = json.loads(proc.stdout)
    assert status_data["resolvedSkillHooks"]["team_compose"] == ["byte-reframe:light", "auto-composer"]
    assert status_data["resolvedSkillHooks"]["custom_interface_1"] == ["auto-composer"]
    assert status_data["resolvedSkillHooks"]["custom_interface_2"] == ["auto-composer"]


def test_expectation_audit_zoom_out_and_five_skill_minimalism(tmp_path: Path) -> None:
    import expectation_audit

    proj = _make_linked_project(tmp_path)
    ag_dir = tmp_path / "ag_brain" / "sess9999" / ".system_generated" / "logs"
    ag_dir.mkdir(parents=True)
    (ag_dir / "transcript.jsonl").write_text(
        json.dumps({
            "type": "USER_INPUT",
            "created_at": "2099-01-01T02:00:00Z",
            "content": f"<USER_REQUEST>{proj.name} 合并太多 skills 借鉴 super agent，先整体长远通用内核再个性适配，持续加接口不要不生效，各个功能真联动自动抉择不要让我拍板</USER_REQUEST>",
        }) + "\n",
        encoding="utf-8",
    )

    res = expectation_audit.scan_project(
        proj,
        days=3.0,
        write=False,
        codex_home=tmp_path / "codex_missing",
        brain_dir=tmp_path / "ag_brain",
        claude_projects_dir=tmp_path / "claude_missing",
        skill_roots=[ROOT / "skills"],
    )
    by_id = {c["id"]: c for c in res["categories"]}
    assert by_id["skill_minimalism"]["status"] == "met"
    assert by_id["long_horizon_generalize_first"]["status"] == "met"
    assert by_id["cross_skill_linkage"]["status"] == "met"



