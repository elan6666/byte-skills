#!/usr/bin/env python3
"""Zero-token compute lease & checkpoint watchdog (storage/compute separation).

Monitors two optional project surfaces without spending LLM tokens:
  1. `.byte-os/compute-lease.json`: flags overtime active leases, low balance
     floors, and violations of reserved resources.
  2. `.byte-os/checkpoints/*.json`: validates checkpoint manifests and flags
     stale running jobs or failed checkpoints with exact resume hints.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import audit_docs  # noqa: E402
import fast_router  # noqa: E402
import quota_guard  # noqa: E402

TASK_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
ALLOWED_CP_STATUS = {"running", "paused", "done", "failed"}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _utc_now_iso() -> str:
    return _utc_now().isoformat().replace("+00:00", "Z")


def _parse_iso(ts: Any) -> datetime | None:
    if not isinstance(ts, str) or not ts.strip():
        return None
    try:
        dt = datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _safe_atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def _make_alert(
    *,
    item_id: str,
    severity: str,
    kind: str,
    title: str,
    detail: str,
    owner: str | None = None,
) -> dict[str, Any]:
    sig = _sha256_text(f"{item_id}|{severity}|{kind}|{title}|{detail}|{owner or ''}")[:16]
    return {
        "id": item_id,
        "source": "watchdog",
        "severity": severity,
        "kind": kind,
        "title": title,
        "detail": detail,
        "laneId": None,
        "owner": owner,
        "sha256": sig,
        "acked": False,
        "ackedAt": None,
        "suggestRoom": None,
    }


def save_checkpoint(
    project: Path,
    *,
    task_id: str,
    owner: str,
    stage: str,
    status: str,
    progress: float | None = None,
    resume_cmd: str | None = None,
    artifact: str | None = None,
) -> dict[str, Any]:
    if not TASK_ID_RE.match(task_id):
        raise ValueError(f"Invalid task_id: {task_id!r}")
    if status not in ALLOWED_CP_STATUS:
        raise ValueError(f"Invalid status: {status!r} (allowed: {sorted(ALLOWED_CP_STATUS)})")
    root_real = project.resolve()
    cp_dir = root_real / ".byte-os" / "checkpoints"
    cp_file = cp_dir / f"{task_id}.json"
    if cp_file.is_symlink():
        raise ValueError("Refusing to overwrite symlink checkpoint file")
    payload: dict[str, Any] = {
        "schema": 1,
        "taskId": task_id,
        "owner": owner,
        "stage": stage,
        "status": status,
        "updatedAt": _utc_now_iso(),
    }
    if progress is not None:
        payload["progress"] = max(0.0, min(1.0, float(progress)))
    if resume_cmd:
        payload["resumeCmd"] = resume_cmd
    if artifact:
        payload["artifact"] = artifact
    _safe_atomic_write_json(cp_file, payload)
    return {"ok": True, "path": str(cp_file), "checkpoint": payload}


def check_project(
    project: Path,
    *,
    max_lease_hours: float = 4.0,
    min_cu_floor: float = 50.0,
    stale_checkpoint_minutes: float = 45.0,
    write_attention: bool = False,
) -> dict[str, Any]:
    root_real = project.resolve()
    now = _utc_now()
    alerts: list[dict[str, Any]] = []

    # Read optional thresholds from .byte-os/routes.json
    routes_path = root_real / ".byte-os" / "routes.json"
    routes = audit_docs.safe_read_json(routes_path) if routes_path.is_file() and not routes_path.is_symlink() else None
    wd_cfg = routes.get("watchdog") if isinstance(routes, dict) and isinstance(routes.get("watchdog"), dict) else {}
    if isinstance(wd_cfg.get("maxLeaseHours"), (int, float)) and wd_cfg["maxLeaseHours"] > 0:
        max_lease_hours = float(wd_cfg["maxLeaseHours"])
    if isinstance(wd_cfg.get("minCuFloor"), (int, float)) and wd_cfg["minCuFloor"] >= 0:
        min_cu_floor = float(wd_cfg["minCuFloor"])
    if isinstance(wd_cfg.get("staleCheckpointMinutes"), (int, float)) and wd_cfg["staleCheckpointMinutes"] > 0:
        stale_checkpoint_minutes = float(wd_cfg["staleCheckpointMinutes"])

    # 1. Compute lease monitoring
    lease_file = root_real / ".byte-os" / "compute-lease.json"
    lease_status = "skipped"
    if lease_file.is_file() and not lease_file.is_symlink():
        lease_status = "checked"
        lease = audit_docs.safe_read_json(lease_file) or {}

        gpu1 = lease.get("gpu1")
        if isinstance(gpu1, dict):
            g1_st = str(gpu1.get("status", "")).lower()
            if g1_st and "reserved" not in g1_st and "forbidden" not in g1_st:
                alerts.append(
                    _make_alert(
                        item_id="watchdog:gpu1:reserved_violation",
                        severity="P0",
                        kind="RESERVED_RESOURCE_VIOLATION",
                        title="保留资源 GPU 1 状态异常",
                        detail=f"当前状态={gpu1.get('status')}，预期为 reserved/forbidden",
                        owner=gpu1.get("owner"),
                    )
                )

        gpu0 = lease.get("gpu0")
        if isinstance(gpu0, dict) and gpu0.get("status") == "leased":
            started = _parse_iso(gpu0.get("startedAt"))
            if started is not None:
                age_hr = (now - started).total_seconds() / 3600.0
                if age_hr > max_lease_hours:
                    alerts.append(
                        _make_alert(
                            item_id="watchdog:gpu0:overtime",
                            severity="P1",
                            kind="GPU_LEASE_OVERTIME",
                            title=f"GPU 0 租约超时 ({age_hr:.1f}h)",
                            detail=f"归属 {gpu0.get('owner') or '未知'}，阈值 {max_lease_hours}h，请核查是否可释放",
                            owner=gpu0.get("owner"),
                        )
                    )

        colab = lease.get("colab")
        if isinstance(colab, dict):
            bal = colab.get("balanceCU")
            if isinstance(bal, (int, float)) and not isinstance(bal, bool) and float(bal) < min_cu_floor:
                alerts.append(
                    _make_alert(
                        item_id="watchdog:colab:low_budget",
                        severity="P0",
                        kind="BUDGET_LOW",
                        title=f"Colab 余额低于阈值 ({float(bal):.1f} CU)",
                        detail=f"当前低于安全线 {min_cu_floor:.1f} CU，请确认后续算力分配",
                    )
                )
            leases_list = colab.get("leases")
            if isinstance(leases_list, list):
                for entry in leases_list:
                    if not isinstance(entry, dict) or entry.get("status") != "active":
                        continue
                    lid = str(entry.get("id") or "unknown")
                    started = _parse_iso(entry.get("startedAt"))
                    if started is not None:
                        age_hr = (now - started).total_seconds() / 3600.0
                        if age_hr > max_lease_hours:
                            alerts.append(
                                _make_alert(
                                    item_id=f"watchdog:colab:overtime:{lid}",
                                    severity="P1",
                                    kind="LEASE_OVERTIME",
                                    title=f"Colab 租约 {lid} 超时 ({age_hr:.1f}h)",
                                    detail=f"归属 {entry.get('owner') or '未知'}，阈值 {max_lease_hours}h，请核验是否仍需在线",
                                    owner=entry.get("owner"),
                                )
                            )

    # 2. Storage/compute separation checkpoint inspection
    cp_dir = root_real / ".byte-os" / "checkpoints"
    cp_status = "skipped"
    cp_count = 0
    if cp_dir.is_dir() and not cp_dir.is_symlink():
        cp_status = "checked"
        for cf in sorted(cp_dir.glob("*.json")):
            if cf.is_symlink() or not cf.is_file():
                continue
            cp_count += 1
            data = audit_docs.safe_read_json(cf)
            if not isinstance(data, dict) or data.get("schema") != 1:
                alerts.append(
                    _make_alert(
                        item_id=f"watchdog:cp:invalid:{cf.stem}",
                        severity="P1",
                        kind="CHECKPOINT_INVALID",
                        title=f"检查点 {cf.name} 格式无效",
                        detail="请使用 watchdog.py checkpoint-save 写入 schema=1 检查点",
                    )
                )
                continue
            tid = str(data.get("taskId") or cf.stem)
            st = str(data.get("status") or "")
            owner = data.get("owner")
            resume = f" | 恢复: {data['resumeCmd']}" if data.get("resumeCmd") else ""
            if st == "failed":
                alerts.append(
                    _make_alert(
                        item_id=f"watchdog:cp:failed:{tid}",
                        severity="P1",
                        kind="CHECKPOINT_FAILED",
                        title=f"任务检查点失败 · {tid}",
                        detail=f"阶段 {data.get('stage') or 'unknown'}{resume}",
                        owner=owner,
                    )
                )
            elif st == "running":
                upd = _parse_iso(data.get("updatedAt"))
                if upd is not None:
                    age_min = (now - upd).total_seconds() / 60.0
                    if age_min > stale_checkpoint_minutes:
                        alerts.append(
                            _make_alert(
                                item_id=f"watchdog:cp:stale:{tid}",
                                severity="P1",
                                kind="CHECKPOINT_STALE",
                                title=f"任务检查点超时未更新 · {tid} ({age_min:.0f}m)",
                                detail=f"阶段 {data.get('stage') or 'unknown'}{resume}",
                                owner=owner,
                            )
                        )

    # 3. Per-harness quota guard check
    q_res = quota_guard.status_project(root_real)
    quota_status = "checked" if q_res.get("configured") else "skipped"
    if q_res.get("enabled") and q_res.get("paused"):
        alerts.append(
            _make_alert(
                item_id="watchdog:quota:breach_paused",
                severity="P0",
                kind="QUOTA_BREACH_PAUSED",
                title="额度触发熔断 · 项目已自动暂停",
                detail=str(q_res.get("reason") or "已低于设定 harness 停机阈值"),
            )
        )
    if q_res.get("enabled") and q_res.get("activeFallbacks"):
        for fb in q_res.get("activeFallbacks") or []:
            alerts.append(
                _make_alert(
                    item_id=f"watchdog:quota:fallback:{fb['harness']}",
                    severity="info",
                    kind="QUOTA_FALLBACK_ACTIVE",
                    title=f"{fb['harness']} 额度缺口降级已启用 · 移交 {fb.get('targetLabel') or fb.get('targetSession')}",
                    detail=f"{fb.get('reason') or '已切换'} | 规范: {fb.get('handoffDoc') or '见配置'}",
                )
            )
    if q_res.get("enabled") and q_res.get("activeFailovers"):
        for fo in q_res.get("activeFailovers") or []:
            route_desc = ", ".join(
                f"{r.get('fromLane')}->{r.get('toLane') or 'paused'}"
                for r in (fo.get("routes") or [])
                if isinstance(r, dict)
            )
            alerts.append(
                _make_alert(
                    item_id=f"watchdog:quota:failover:{fo['harness']}",
                    severity="info",
                    kind="QUOTA_FAILOVER_ACTIVE",
                    title=f"{fo['harness']} 动态额度防守接管已启用 · 已停 {len(fo.get('pausedLanes') or [])} 条线",
                    detail=f"{fo.get('reason') or '已切换'} | 路由: {route_desc or '仅暂停'}",
                )
            )

    if write_attention:
        # Preserve existing fast_path items while replacing watchdog items
        att_file = root_real / ".byte-os" / "attention.json"
        existing = audit_docs.safe_read_json(att_file) if att_file.is_file() and not att_file.is_symlink() else None
        kept = []
        if isinstance(existing, dict) and isinstance(existing.get("items"), list):
            kept = [it for it in existing["items"] if isinstance(it, dict) and it.get("source") != "watchdog"]
        fast_router.merge_attention_items(root_real, kept + alerts)

    return {
        "ok": True,
        "schema": 1,
        "project": str(root_real),
        "leaseStatus": lease_status,
        "checkpointStatus": cp_status,
        "quotaStatus": quota_status,
        "checkpointsCount": cp_count,
        "alertCount": len(alerts),
        "alerts": alerts,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-token compute lease & checkpoint watchdog")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_check = sub.add_parser("check", help="Check compute leases and task checkpoints")
    p_check.add_argument("--project", required=True, help="Project root path")
    p_check.add_argument("--write-attention", action="store_true", help="Merge alerts into .byte-os/attention.json")
    p_check.add_argument("--json", action="store_true", help="Print JSON output")

    p_save = sub.add_parser("checkpoint-save", help="Atomically save a task checkpoint manifest")
    p_save.add_argument("--project", required=True, help="Project root path")
    p_save.add_argument("--task-id", required=True, help="Task identifier")
    p_save.add_argument("--owner", required=True, help="Owning worker id")
    p_save.add_argument("--stage", required=True, help="Current stage label")
    p_save.add_argument("--status", required=True, choices=sorted(ALLOWED_CP_STATUS))
    p_save.add_argument("--progress", type=float, default=None, help="Progress ratio 0..1")
    p_save.add_argument("--resume-cmd", default=None, help="Exact command to resume from checkpoint")
    p_save.add_argument("--artifact", default=None, help="Artifact path")
    p_save.add_argument("--json", action="store_true", help="Print JSON output")

    args = parser.parse_args(argv)
    if args.cmd == "check":
        res = check_project(Path(args.project), write_attention=args.write_attention)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"watchdog: alerts={res['alertCount']} lease={res['leaseStatus']} checkpoints={res['checkpointsCount']}")
        return 0

    if args.cmd == "checkpoint-save":
        res = save_checkpoint(
            Path(args.project),
            task_id=args.task_id,
            owner=args.owner,
            stage=args.stage,
            status=args.status,
            progress=args.progress,
            resume_cmd=args.resume_cmd,
            artifact=args.artifact,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"saved checkpoint: {res['path']}")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
