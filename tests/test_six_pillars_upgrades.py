import importlib.util
import json
import plistlib
import subprocess
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(rel: str, name: str):
    path = ROOT / rel
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def test_frozen_harness_anchor_schema_blind_score_and_watch(tmp_path: Path):
    fh = _load("skills/byte-research/scripts/frozen_harness.py", "frozen_harness")

    # 1. Atomic 0400 frozen JSON + tamper detection
    p = tmp_path / "anchor.json"
    sha = fh.write_frozen_json(p, {"ok": True, "n": 3})
    assert (p.stat().st_mode & 0o777) == 0o400
    assert fh.read_frozen_json(p, sha) == {"ok": True, "n": 3}
    with pytest.raises(ValueError):
        fh.read_frozen_json(p, "0" * 64)

    # 2. Strict schema rejects None, stringified null/bool, bool-as-int, NaN
    fh.validate_strict_schema(
        {"name": "run1", "steps": 10, "score": 0.5, "arms": {"a": 1, "b": 2}},
        {"name": str, "steps": int, "score": float, "arms": dict},
        finite_numbers=("score",),
        non_empty_strings=("name",),
        required_keys_in_nested={"arms": ("a", "b")},
    )
    with pytest.raises(ValueError):
        fh.validate_strict_schema({"steps": True}, {"steps": int})
    with pytest.raises(ValueError):
        fh.validate_strict_schema({"name": "null"}, {"name": str}, non_empty_strings=("name",))
    with pytest.raises(ValueError):
        fh.validate_strict_schema({"arms": {"a": 1}}, {"arms": dict}, required_keys_in_nested={"arms": ("a", "b")})

    # 3. Two-phase blind verification guarantees 0 label reads on missing/duplicate/bad slot
    reads = []

    def read_label(slot_id: str):
        reads.append(slot_id)
        return {"y": slot_id}

    def blind_ok(slot_id: str, art: dict):
        if art.get("corrupt"):
            raise ValueError("corrupt")
        return art["internal_id"]

    # Missing last fold -> 0 reads
    res_miss = fh.two_phase_blind_verify_then_score(
        {"s0": {"internal_id": "s0"}},
        ["s0", "s1"],
        blind_ok,
        read_label,
        lambda a, l: 1,
    )
    assert not res_miss["accepted"] and res_miss["label_reads"] == 0 and reads == []

    # Duplicate substitute (s0 stuffed into s1 slot) -> 0 reads
    res_dup = fh.two_phase_blind_verify_then_score(
        {"s0": {"internal_id": "s0"}, "s1": {"internal_id": "s0"}},
        ["s0", "s1"],
        blind_ok,
        read_label,
        lambda a, l: 1,
    )
    assert not res_dup["accepted"] and res_dup["label_reads"] == 0 and reads == []

    # Clean all slots -> reads both only after phase 1 passes
    res_ok = fh.two_phase_blind_verify_then_score(
        {"s0": {"internal_id": "s0"}, "s1": {"internal_id": "s1"}},
        ["s0", "s1"],
        blind_ok,
        read_label,
        lambda a, l: sorted(l.keys()),
    )
    assert res_ok["accepted"] and res_ok["label_reads"] == 2 and res_ok["result"] == ["s0", "s1"]

    # 4. SSH-resilient process group watch (normal + timeout cleanup)
    ok_dir = tmp_path / "run_ok"
    s_ok = fh.watch_process_group(
        [sys.executable, "-c", "print('hello-local-log')"],
        cwd=tmp_path,
        run_dir=ok_dir,
        wall_stop_sec=5.0,
        hard_cleanup_sec=8.0,
    )
    assert s_ok["commit_ok"] is True and s_ok["status"] == "SEALED_OK"
    assert (ok_dir / "supervisor.stdout").read_text().strip() == "hello-local-log"
    assert ((ok_dir / "supervisor.stdout").stat().st_mode & 0o777) == 0o400

    to_dir = tmp_path / "run_timeout"
    s_to = fh.watch_process_group(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        cwd=tmp_path,
        run_dir=to_dir,
        wall_stop_sec=0.4,
        hard_cleanup_sec=3.5,
        term_grace_sec=0.5,
    )
    assert s_to["commit_ok"] is False and s_to["timed_out"] is True and s_to["group_gone"] is True
    assert (to_dir / "first_error.json").is_file()

    # 5. Normal vs -OB parity check
    sample = tmp_path / "sample.py"
    sample.write_text("print('deterministic-42')\n", encoding="utf-8")
    par = fh.assert_normal_and_optimize_parity(sample)
    assert par["parity"] is True


def test_dual_route_doctor_classification():
    dr = _load("skills/byte-do/scripts/dual_route_doctor.py", "dual_route_doctor")
    parsed = dr.parse_macos_route_get("   route to: 10.24.1.91\n    gateway: 2.0.1.13\n  interface: utun7\n")
    assert parsed["gateway"] == "2.0.1.13" and parsed["interface"] == "utun7"
    diag = dr.classify_dual_route(False, parsed, True, cidr="10.24.0.0/16", portal_host="vpn.smbu.edu.cn")
    assert diag["state"] == "INTRANET_HIJACKED_BY_PROXY_TUN"
    assert diag["likely_proxy_tun_hijack"] is True
    assert "IP-CIDR,10.24.0.0/16,DIRECT,no-resolve" in diag["suggested_proxy_bypass_only_read_only"]["clash_mihomo_rules"]
    diag_ok = dr.classify_dual_route(True, parsed, True, cidr="10.24.0.0/16")
    assert diag_ok["state"] == "BOTH_OK"


def test_cloud_shard_runner_idempotent_ledger_and_typed_manifest():
    cs = _load("skills/byte-design-supervise/scripts/cloud_shard_runner.py", "cloud_shard_runner")
    res = cs.run_self_test()
    assert res["ok"] is True
    assert res["float_seed_rejected"] is True
    assert res["duplicate_key_recharged"] is False
    assert res["total_paid_cu"] == 0.75
    with pytest.raises(ValueError):
        cs.build_sanitized_shard_manifest(
            shard_id="bad",
            code_hashes={"m.py": "a" * 64},
            input_hashes={"heldout_labels.npz": "b" * 64},
            entry_args=[],
            budget_cu=1.0,
            seed=1,
        )


def test_external_keepalive_plist_and_probe(tmp_path: Path):
    ek = _load("skills/byte-auto/scripts/external_keepalive.py", "external_keepalive")
    raw_plist = ek.build_launchd_plist(
        label="com.byte.test",
        program_args=[sys.executable, "-c", "pass"],
        working_directory=str(tmp_path),
        interval_sec=180,
        stdout_log=str(tmp_path / "out.log"),
        stderr_log=str(tmp_path / "err.log"),
    )
    parsed = plistlib.loads(raw_plist)
    assert parsed["Label"] == "com.byte.test" and parsed["StartInterval"] == 180

    hb = tmp_path / "hb.json"
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            str(ROOT / "skills/byte-auto/scripts/external_keepalive.py"),
            "--project",
            str(tmp_path),
            "--watch-pattern",
            "definitely_not_running_pattern_xyz_999",
            "--heartbeat-file",
            str(hb),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    assert data["llm_tokens_used"] == 0
    assert data["watcher"]["alive"] is False
    assert hb.is_file()


def test_prior_art_card_and_milestone_git_guard(tmp_path: Path):
    pa = _load("skills/byte-research/scripts/prior_art_card.py", "prior_art_card")
    card = {
        "date": "2026-12-26",
        "topic": "Topic 1 v20.0",
        "narrow_claim": "Fixed-network M vs O risk saving on unseen targets",
        "queries": ["perturbation unseen target Jensen expectation"],
        "closest_rival": "MechPert (2026) eq. 1",
        "proposed_n_floor": 3,
        "neighbors": [
            {
                "citation": "Deng et al. (2018)",
                "url": "https://arxiv.org/pdf/1807.03756",
                "location": "p.4 Prop. 1",
                "overlap_4axis": "0100",
                "pdf_sha256": "a" * 64,
                "distinction": "General Jensen bound, not unseen-target fixed-net cold decision.",
            }
        ],
    }
    assert pa.validate_prior_art_card(card) == []
    md = pa.render_prior_art_markdown(card)
    assert "Deng et al. (2018)" in md and "`0100`" in md

    mg = _load("skills/byte-evolve/scripts/milestone_git_guard.py", "milestone_git_guard")
    clean = tmp_path / "clean.py"
    clean.write_text("print('ok')\n", encoding="utf-8")
    assert mg.scan_paths(tmp_path, ["clean.py"])["ok"] is True

    secret = tmp_path / "leak.txt"
    secret.write_text("token = " + "hf_" + ("a" * 30) + "\n", encoding="utf-8")
    bad_sec = mg.scan_paths(tmp_path, ["leak.txt"])
    assert bad_sec["ok"] is False and any("secret_pattern" in f["rule"] for f in bad_sec["findings"])

    weight = tmp_path / "model.pt"
    weight.write_bytes(b"fake-weight")
    bad_ext = mg.scan_paths(tmp_path, ["model.pt"])
    assert bad_ext["ok"] is False and any(f["rule"] == "forbidden_binary_ext" for f in bad_ext["findings"])


def test_frozen_harness_reference_is_synced():
    canonical = (ROOT / "shared/frozen-eval-harness.md").read_bytes()
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts/sync_shared_references.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    for skill in ("byte-build", "byte-do", "byte-plan", "byte-research", "byte-review"):
        assert (ROOT / "skills" / skill / "references" / "frozen-eval-harness.md").read_bytes() == canonical


def test_self_evolve_runtime_guards():
    fh = _load("skills/byte-research/scripts/frozen_harness.py", "frozen_harness")

    fh.assert_ordered_key_binding(["k1", "k2", "k3"], ["k1", "k2", "k3"], context="ok")
    with pytest.raises(ValueError, match="mismatch"):
        fh.assert_ordered_key_binding(["k1", "k2"], ["k2", "k1"], context="swap")

    guard = fh.StepResidualGuard(1e-6)
    guard.reset_step()
    guard.record(3.6e-5, step=1, label="fwd")
    guard.record(0.0, step=1, label="final")
    assert guard.step_failed is True and guard.any_failed is True
    assert guard.step_max == pytest.approx(3.6e-5)
    guard.reset_step()
    guard.record(1e-8, step=2, label="next")
    assert guard.step_failed is False and guard.any_failed is True
    with pytest.raises(ValueError, match="non-finite"):
        guard.record(float("nan"), step=3, label="nan")

    wguard = fh.WallClockMarginGuard(2700.0, margin_s=55.0)
    assert wguard.remaining_s(2600.0) == pytest.approx(45.0)
    assert wguard.should_stop(2644.0, projected_total_s=2400.0) is False
    assert wguard.should_stop(2645.0, projected_total_s=2400.0) is True
    assert wguard.should_stop(100.0, projected_total_s=2650.0) is True
