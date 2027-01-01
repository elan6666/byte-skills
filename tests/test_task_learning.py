import json
from pathlib import Path
import subprocess
import sys
import pytest

REPO = Path(__file__).resolve().parents[1]
E = REPO / "skills/byte-evolve/scripts"
sys.path.insert(0, str(E))
sys.path.insert(0, str(REPO / "scripts"))
import learning
import self_evolve
import impact
import learning_defaults


def call(root, action, *args, success=True):
    r = subprocess.run([sys.executable, "-B", E / "learning.py", action, *args], cwd=root,
                       capture_output=True, text=True)
    if not success:
        assert r.returncode != 0
        return
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def apply(p, name="method", task="one"):
    (p / "method.py").write_text("change " + task)
    (p / "checks").write_text("checks " + task)
    return call(p, "apply", "--key", name, "--task", task, "--change", "method.py",
                "--proof", "checks", "--scope", "skill", "--assumption", "local premise", "--expect", "private observation")


def assess(p, task, result, rev="1", success=True, proof="result"):
    return call(p, "assess", "--key", "method", "--task", task, "--revision", rev, "--result", result,
                "--proof", proof, success=success)


def node(p, *args):
    result = subprocess.check_output(["node", *args], text=True, cwd=p)
    return json.loads(result)


def js_view(p):
    return node(p, "--input-type=module", "-e", "import {learningStatus} from '" +
                (REPO / "skills/byte-do/scripts/learning.mjs").as_uri() + "';console.log(JSON.stringify(learningStatus('.')))")


def test_real_cycle_preserves_failure_and_no_self_certification(tmp_path):
    p = tmp_path
    assert js_view(p) == call(p, "status")
    assert list(p.iterdir()) == []
    assert apply(p)["state"] == "pending"
    (p / "result").write_text("second check")
    assess(p,"one","helped",success=False)
    assess(p,"two","helped",proof="checks",success=False)
    assert assess(p,"two","unclear")["state"] == "pending"
    (p / "result").write_text("new case")
    assert assess(p,"three","helped")["state"] == "observed"
    (p / "result").write_text("counterexample")
    assert assess(p,"four","regressed")["state"] == "review"
    (p / "result").write_text("cannot erase a regression")
    assess(p,"five","helped",success=False)
    pulse = self_evolve.cmd_pulse(p,force=True,verify_controls=False)
    assert pulse["proposals"][0]["id"] == "learning-regression"
    assert js_view(p) == pulse["learning"] == call(p, "status")
    assert "private observation" not in str(js_view(p))
    assert apply(p,task="six")["revision"] == 2
    assert self_evolve.cmd_auto_tick(p)["learning"]["counts"]["pending"] == 1
    assess(p,"seven","helped",success=False)
    (p / "method.py").write_text("different implementation")
    assess(p,"seven","helped","2",success=False)
    assert assess(p,"eight","retired","2")["state"] == "retired"
    assert js_view(p)["followUp"] == []


def test_todo_signals_and_opt_out(tmp_path):
    todo = REPO/"skills/byte-do/scripts/todo.mjs"
    t = node(tmp_path,todo,"add","--title","check")
    assert "learning" not in t
    apply(tmp_path)
    done = node(tmp_path,todo,"done",t["item"]["id"])
    assert done["learning"]["action"] == "test-on-next-relevant-task"
    assert "learning" not in node(tmp_path,todo,"done",t["item"]["id"])
    assert node(tmp_path,todo,"update",t["item"]["id"],"--status","doing")["learning"]["boundary"] == "reopened"
    (tmp_path / ".byte-os/program.json").write_text('{"skillHooks":{"disabled":["byte-evolve:learn"]}}')
    assert js_view(tmp_path) == call(tmp_path,"status") == {"enabled":False}


def test_bad_state_and_symlinks(tmp_path):
    (tmp_path / ".byte-os").mkdir()
    dest = tmp_path / ".byte-os/learning.json"
    dest.write_text("bad input")
    assert js_view(tmp_path) == call(tmp_path,"status") == {"enabled":False,"error":"inspect-learning-state"}
    dest.unlink()
    dest.symlink_to(tmp_path/"missing")
    assert js_view(tmp_path) == call(tmp_path,"status")
    assert not (tmp_path/"missing").exists()


def test_transitive_impact_excludes_unrelated(tmp_path):
    p = tmp_path
    subprocess.run(["git","init","-q",p],check=True)
    for name, value in {"src/app.py":"import logic","src/logic.py":"1","src/other.py":"logic prose",
                         "tests/basic.py":"from app import example"}.items():
        (p / name).parent.mkdir(exist_ok=True)
        (p / name).write_text(value)
    assert impact.inventory(p, ["src/logic.py"])["consumerLayers"] == [["src/app.py"],["tests/basic.py"]]


def test_global_instructions_roundtrip(tmp_path):
    path = tmp_path.resolve() / "rules.md"
    path.write_bytes(b"original\r\n")
    for mode in ("install","install","check","remove"):
        assert learning_defaults.update(path,mode)
    assert path.read_bytes() == b"original\r\n"
    path.write_text(learning_defaults.BEGIN)
    with pytest.raises(ValueError):
        learning_defaults.update(path,"install")


def test_managed_defaults_upgrade_preserves_other_bytes(tmp_path):
    path = tmp_path.resolve() / "rules.md"
    prefix, suffix = b"custom\r\n", b"\nother rules"
    path.write_bytes(prefix + learning_defaults.PREVIOUS_BLOCK.encode() + suffix)
    assert not learning_defaults.update(path, "check")
    assert learning_defaults.update(path, "install")
    assert path.read_bytes() == prefix + learning_defaults.BLOCK.encode() + suffix
    assert learning_defaults.update(path, "remove")
    assert path.read_bytes() == prefix + suffix
    path.write_text(learning_defaults.PREVIOUS_BLOCK.replace("silently", "often"))
    with pytest.raises(ValueError):
        learning_defaults.update(path, "install")
    assert "allow_implicit_invocation: true" in (REPO / "skills/byte-do/agents/openai.yaml").read_text()


def measurement(root, task, **changes):
    record = {"task": task, "case": "join-v1", "metric": "wrong-rows", "direction": "lower",
              "methods": ["counterexample", "invariant"], "baseline": 5, "observed": 1,
              "checksPassed": True, **changes}
    path = root / (task + ".json")
    path.write_text(json.dumps({"methodOutcome": record, "ignored": "private explanation"}))
    return path.name


def test_compare_combinations_without_credit_leak(tmp_path):
    def observe(task, **changes):
        return call(tmp_path, "observe", "--proof", measurement(tmp_path, task, **changes))
    assert observe("first")["result"] == "helped"
    assert observe("next", methods=["invariant", "counterexample"], observed=6)["result"] == "regressed"
    assert observe("tie", observed=5)["result"] == "unclear"
    assert observe("guard", observed=0, checksPassed=False)["result"] == "regressed"
    summary = js_view(tmp_path)
    assert summary == call(tmp_path, "status")
    assert summary["methodOutcomes"] == [{"case":"join-v1", "methods":["counterexample","invariant"],
        "metric":"wrong-rows","direction":"lower","helped":1,"regressed":2,"unclear":1,"tolerance":0}]
    assert "private" not in str(summary) and "first" not in str(summary)
    assert "private" not in (tmp_path/".byte-os/learning.json").read_text()
    assert observe("different", case="join-v2", methods=[])["result"] == "helped"
    assert observe("component", methods=["invariant"])["combination"]["helped"] == 1
    assert observe("inverse", direction="higher")["result"] == "regressed"
    assert observe("noise", tolerance=4)["result"] == "unclear"
    assert observe("direct", methods=[])["result"] == "helped"
    assert apply(tmp_path)["state"] == "pending"
    summary = call(tmp_path, "status")
    assert summary == js_view(tmp_path) and len(summary["methodOutcomes"]) == 5
    assert summary["methodCount"] == len(call(tmp_path,"methods")["methodOutcomes"]) == 6
    assert summary["methodReviews"] == 2
    context = json.loads(subprocess.check_output([
        sys.executable, "-B", REPO / "skills/byte-reframe/scripts/reframe_check.py",
        "--recommend", "--project", tmp_path, "--task", "private brainstorm", "--json"
    ], text=True))
    assert context["learning"] == summary and "private" not in str(context)
    assert context["decisionOwner"] == "model" and context["methods"] == []
    assert summary == self_evolve.cmd_pulse(tmp_path, force=True, verify_controls=False)["learning"]
    assert summary == self_evolve.cmd_auto_tick(tmp_path)["learning"]
    assert not (tmp_path / ".byte-os/learning.json").stat().st_mode & 0o077


def test_bad_measurements_no_success_or_learning(tmp_path):
    def trial(name, success, **changes):
        return call(tmp_path, "observe", "--proof", measurement(tmp_path,name,**changes), success=success)
    for bad in ({"observed": float("nan")}, {"baseline": True}, {"checksPassed": 1},
                {"direction": "max"}, {"methods": ["private instructions"]}, {"tolerance": -1}):
        trial("bad", False, **bad)
    assert not (tmp_path/".byte-os/learning.json").exists()
    trial("unique", True)
    trial("unique", False, observed=0)
    call(tmp_path,"observe","--proof","../outside",success=False)
    ref = {"path":str(tmp_path/"unique.json"), "sha256":"0"*64}
    with pytest.raises(ValueError, match="receipt changed"):
        learning.observe_accepted(tmp_path, ref)
    assert call(tmp_path, "status")["methodOutcomes"][0]["helped"] == 1
    (tmp_path/".byte-os/program.json").write_text('{"skillHooks":{"disabled":["byte-evolve:learn"]}}')
    trial("disabled", False)
    assert js_view(tmp_path) == call(tmp_path,"methods") == {"enabled":False}
