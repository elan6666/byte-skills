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


def test_model_owns_method_selection_even_with_legacy_cache(tmp_path: Path) -> None:
    proj = _make_linked_project(tmp_path)
    (proj / ".byte-os/evolve-state.json").write_text(json.dumps({
        "reframeSignal": {"recommendedTier": "full"}, "seminarTriggersCount": 7,
        "lastPulseAt": "2099-01-01T00:00:00Z"}))
    topics = ["头脑风暴", "brainstorm", "fix typo in lint format", "新版本设计",
              "Translate the word architecture", "优化", "复算", "変更して", ""]
    outputs = [reframe_check.recommend_tier(x, project=proj) for x in topics]
    assert all(x == outputs[0] for x in outputs)
    assert outputs[0]["tier"] == "adaptive" and outputs[0]["decisionOwner"] == "model"
    assert outputs[0]["requiredSteps"] == outputs[0]["elevationOrder"] == []
    for context in ("pivot", "stall", "seminar", "mechanical"):
        r = reframe_check.recommend_tier("review", project=proj, context=context,
                                         methods=("control", "new-method", "control", "other"))
        assert r["tier"] == "adaptive" and r["methods"] == ["control", "new-method", "other"]
    assert reframe_check.recommend_tier(mode="full")["requiredSteps"]
    status = subprocess.check_output(["node", str(ROOT / "skills/byte-do/scripts/program.mjs"), "status"],
                                    cwd=proj, text=True)
    assert json.loads(status)["selfEvolve"]["reframeRecommended"] == "adaptive"
    cfg = proj / ".byte-os/program.json"
    config = json.loads(cfg.read_text())
    config["reframePolicy"]["enabled"] = False
    cfg.write_text(json.dumps(config))
    assert reframe_check.recommend_tier(project=proj)["tier"] == "skip"
    assert skill_hooks.resolve_hooks(proj)["hooks"]["seminar_open"] == []
    assert seminar_ctl._resolve_reframe_mode(proj, "auto") == "skip"
    status = subprocess.check_output(["node", str(ROOT / "skills/byte-do/scripts/program.mjs"), "status"],
                                    cwd=proj, text=True)
    assert json.loads(status)["selfEvolve"]["reframeRecommended"] == "skip"


def test_project_opt_out_and_explicit_formats(tmp_path):
    proj = _make_linked_project(tmp_path)
    cfg = proj / ".byte-os/program.json"
    config = json.loads(cfg.read_text())
    config["skillHooks"] = {"disabled": ["byte-reframe:light", "muted"],
                            "seminar_open": ["byte-reframe:full", "muted"]}
    cfg.write_text(json.dumps(config))
    hooks = skill_hooks.resolve_hooks(proj)["hooks"]
    assert hooks["team_compose"] == ["byte-bridge:team"]
    assert hooks["seminar_open"] == ["byte-reframe:full"]
    assert seminar_ctl._resolve_reframe_mode(proj, "auto") == "full"
    assert seminar_ctl._resolve_attached_skills(proj) == []
    assert "Reframe:full" in seminar_ctl._attach_reframe_prompt("discuss reframe", "full")
    assert "Reframe:light" in seminar_ctl._attach_reframe_prompt("audit", "light")
    assert seminar_ctl._attach_reframe_prompt("audit", "skip") == "audit"
    status = subprocess.check_output(["node", str(ROOT / "skills/byte-do/scripts/program.mjs"), "status"],
                                     cwd=proj, text=True)
    assert json.loads(status)["resolvedSkillHooks"] == hooks


def test_seminar_open_reframe_close_records_ledger_and_stall_trigger(tmp_path: Path) -> None:
    proj = _make_linked_project(tmp_path)
    ledger = proj / ".byte-os" / "decisions.tsv"
    decision_log.ensure_header(ledger)
    # Two governance-only events without empirical metrics trigger governance_stall
    ev_dir = proj / "lanes/t9/events"
    (ev_dir / "ev-1.md").write_text("# 协调治理同步\n更新规则文档与技能清单。\n", encoding="utf-8")
    (ev_dir / "ev-2.md").write_text("# 规则与交接文档\n调整 policy 与 handoff 说明。\n", encoding="utf-8")

    assert not seminar_ctl.evaluate_triggers(proj)["unverifiedHints"]
    trig = seminar_ctl.evaluate_triggers(proj, include_hints=True)
    assert {t["kind"] for t in trig["unverifiedHints"]} == {"governance_stall"}
    assert trig["triggers"] == []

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
    assert room_rec["reframeMode"] == "adaptive"
    assert "Reframe:adaptive" in room_rec["posts"][0]["text"]

    closed = seminar_ctl.close_seminar(
        proj,
        room_id=rid,
        summary="选定方案 B 并启动实跑。",
        extra_dbs=[],
    )
    assert closed["recordedDecision"] is True
    rows, errs = decision_log.load_rows(ledger)
    assert not errs and len(rows) == 1
    assert rows[0]["decision"].startswith("[seminar]")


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
    assert pulse["reframeSignal"]["recommendedTier"] == "adaptive"
    unused_ids = {u["id"] for u in pulse["featureUtilization"]["unused"]}
    assert "reframe_not_logged_in_decisions" not in unused_ids
    prop_kinds = {p["kind"] for p in pulse["proposals"]}
    assert "reframe_trigger" not in prop_kinds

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
    assert status_data["selfEvolve"]["reframeRecommended"] == "adaptive"
    assert status_data["resolvedSkillHooks"]["post_task"] == ["byte-evolve:learn"]
    assert status_data["learning"]["action"] == "reflect-if-useful"
    assert status_data["selfEvolve"]["unusedCapabilitiesCount"] == len(unused_ids)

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
    assert zt["reframeRecommended"] == "adaptive"
    assert zt["unusedCapabilitiesCount"] == 2
    assert zt["seminarTriggersCount"] == 1


def test_skill_hooks_spi_overlay_seminar_and_dead_link_audit(tmp_path: Path) -> None:
    proj = _make_linked_project(tmp_path)
    # 1. Generic zero-config defaults work out of the box
    default_res = skill_hooks.resolve_hooks(proj)
    assert default_res["hooks"]["seminar_open"] == ["byte-reframe:adaptive"]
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
    assert res["hooks"]["seminar_open"] == ["byte-reframe:adaptive", "domain-planner"]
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
    assert status_data["resolvedSkillHooks"]["seminar_open"] == ["byte-reframe:adaptive", "domain-planner"]


def test_open_hooks_frontmatter_autodiscovery_and_team_compose(tmp_path: Path) -> None:
    proj = _make_linked_project(tmp_path)
    # 1. Generic defaults include team_compose out of the box
    base = skill_hooks.resolve_hooks(proj)
    assert base["hooks"]["team_compose"] == ["byte-reframe:adaptive", "byte-bridge:team"]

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
    assert res["hooks"]["team_compose"] == ["byte-reframe:adaptive", "auto-composer"]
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
    assert status_data["resolvedSkillHooks"]["team_compose"] == ["byte-reframe:adaptive", "auto-composer"]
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





def test_available_skills_and_method_references_are_reachable():
    import re
    skills = ROOT / "skills"
    pages = [*skills.glob("*/SKILL.md"), *skills.glob("*/references/*.md"),
             *skills.glob("byte-do/references/modes/*.md")]
    for page in pages:
        for href in re.findall(r"\]\(([^)]+)\)", page.read_text()):
            if "://" not in href and not href.startswith("#"):
                assert (page.parent / href.split("#")[0]).is_file(), (page, href)
