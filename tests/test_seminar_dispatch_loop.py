from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "byte-bridge" / "scripts"))
sys.path.insert(0, str(ROOT / "skills" / "byte-workflow" / "scripts"))

import seminar_ctl  # noqa: E402
import zero_token_watch  # noqa: E402


def _setup_project(tmp_path: Path) -> Path:
    proj = tmp_path / "proj"
    byte_os = proj / ".byte-os"
    byte_os.mkdir(parents=True, exist_ok=True)
    program = {
        "schema": 1,
        "lead": "antigravity:app:dcaaeb8d-0000-0000-0000-000000000000",
        "leadTitle": "项目总控",
        "lanes": [
            {"id": "t7", "title": "思考7", "dir": "t7", "owner": "codex:app:01a269a6-0000-0000-0000-000000000000"},
            {"id": "t8", "title": "思考8", "dir": "t8", "owner": "codex:app:01a29e1a-0000-0000-0000-000000000000"},
            {"id": "editor", "title": "编辑", "dir": "editor", "owner": "codex:app:01a1d638-0000-0000-0000-000000000000"},
        ],
    }
    (byte_os / "program.json").write_text(json.dumps(program, ensure_ascii=False, indent=2), encoding="utf-8")
    for lid in ("t7", "t8", "editor"):
        ev_dir = proj / lid / "events"
        ev_dir.mkdir(parents=True, exist_ok=True)
        (ev_dir / f"{lid}-ev1.md").write_text(f"# {lid} event\n", encoding="utf-8")
    return proj


def test_seminar_dispatch_read_reply_max_rounds_and_snapshot(tmp_path: Path) -> None:
    proj = _setup_project(tmp_path)

    ev = seminar_ctl.evaluate_triggers(proj)
    assert ev["ok"] is True
    cross = [t for t in ev["triggers"] if t.get("trigger") == "cross_topic_exchange"]
    assert cross and cross[0]["kind"] == "cross_topic_exchange" and cross[0].get("reason") and cross[0].get("recommendedMembers")

    opened = seminar_ctl.open_seminar(
        proj,
        actor="lead",
        title="交叉研讨测试",
        members=["t7", "t8", "editor"],
        opening="请就校准与尺度边界发表看法。",
        extra_dbs=[],
    )
    rid = opened["roomId"]
    assert opened["ok"] is True
    assert zero_token_watch.snapshot_seminars(proj)[rid]["postCount"] == 1

    d1 = seminar_ctl.dispatch_round(
        proj,
        room_id=rid,
        targets=["t7", "t8"],
        prompt="第一轮交叉互评",
        max_rounds=2,
        dry_run=True,
    )
    assert d1["ok"] is True
    assert d1["round"] == 1
    assert d1["maxRounds"] == 2
    assert set(d1["pendingSpeakers"]) == {"t7", "t8"}

    r1 = seminar_ctl.reply_seminar(proj, room_id=rid, actor="t7", text="T7 回评：支持单轮收敛口径。", extra_dbs=[])
    assert r1["ok"] is True

    rd = seminar_ctl.read_seminar(proj, room_id=rid, after_seq=1)
    assert rd["ok"] is True
    assert rd["round"] == 1
    assert rd["pendingSpeakers"] == ["t8"]
    assert len(rd["posts"]) == 2
    assert rd["posts"][-1]["actor"].startswith("codex:app:01a269a6")
    assert zero_token_watch.snapshot_seminars(proj)[rid]["postCount"] == 3

    d2 = seminar_ctl.dispatch_round(
        proj,
        room_id=rid,
        targets=["all"],
        prompt="第二轮收口",
        dry_run=True,
    )
    assert d2["ok"] is True
    assert d2["round"] == 2

    d3 = seminar_ctl.dispatch_round(
        proj,
        room_id=rid,
        targets=["t7"],
        prompt="超出上限",
        dry_run=True,
    )
    assert d3["ok"] is False
    assert d3["error"] == "max_rounds_reached"

    # Also verify non-dry-run Codex Bridge invocation uses sys & subprocess cleanly
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps({"ok": True, "delivery": "deliv-1"}), stderr="")

    orig_run = subprocess.run
    subprocess.run = fake_run  # type: ignore[assignment]
    try:
        d4 = seminar_ctl.dispatch_round(
            proj,
            room_id=rid,
            targets=["t7"],
            prompt="验证真实派发分支",
            max_rounds=3,
            dry_run=False,
        )
    finally:
        subprocess.run = orig_run  # type: ignore[assignment]
    assert d4["ok"] is True
    assert d4["round"] == 3
    assert d4["dispatches"][0]["status"] == "dispatched"
    assert d4["dispatches"][0]["deliveryId"] == "deliv-1"
    assert calls and "exec" in calls[0] and "01a269a6" in calls[0]

    closed = seminar_ctl.close_seminar(proj, room_id=rid, summary="形成共识并收口。", extra_dbs=[])
    assert closed["ok"] is True
    assert zero_token_watch.snapshot_seminars(proj)[rid]["closed"] is True


def test_seminar_cli_read_and_dispatch_dry_run(tmp_path: Path) -> None:
    proj = _setup_project(tmp_path)
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    env = {**os.environ, "HOME": str(fake_home)}
    script = ROOT / "skills" / "byte-bridge" / "scripts" / "seminar_ctl.py"
    p_open = subprocess.run(
        [
            sys.executable,
            "-B",
            str(script),
            "open",
            "--project",
            str(proj),
            "--actor",
            "lead",
            "--title",
            "CLI Test",
            "--members",
            "t7",
            "editor",
            "--opening",
            "Opening prompt",
        ],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    rid = json.loads(p_open.stdout)["roomId"]

    p_dp = subprocess.run(
        [
            sys.executable,
            "-B",
            str(script),
            "dispatch-round",
            "--project",
            str(proj),
            "--room",
            rid,
            "--targets",
            "t7",
            "editor",
            "--prompt",
            "Cross check",
            "--max-rounds",
            "2",
            "--dry-run",
        ],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    dp_out = json.loads(p_dp.stdout)
    assert dp_out["ok"] is True
    assert dp_out["round"] == 1

    p_rd = subprocess.run(
        [
            sys.executable,
            "-B",
            str(script),
            "read",
            "--project",
            str(proj),
            "--room",
            rid,
            "--after-seq",
            "1",
        ],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    rd_out = json.loads(p_rd.stdout)
    assert rd_out["ok"] is True
    assert len(rd_out["posts"]) == 1
