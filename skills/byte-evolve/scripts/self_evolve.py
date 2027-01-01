#!/usr/bin/env python3
"""Zero-token periodic + event-driven self-evolution pulse for any Byte-enabled project.

Runs when EITHER:
  - time since last pulse >= `--cadence-days` (default: 1.0 day), OR
  - `--event-driven` sees >= `--event-threshold` (default: 3) new lane events
    written since the last pulse, OR
  - `--force` is passed.

Checks & outputs:
  1. Upstream Byte Skills / Byte.app updates (cached, offline-safe).
  2. Declarative `.byte-os/rules.json` checks with anti-vacuous controls.
  3. Stale/bloated/conflicting agent-facing prose + stale lane `current.md` docs.
  4. All preregistered gate locks under `.byte-os/gate-locks/*.lock.json`.
  5. Cross-lane recurring failure / HOLD / P0 pattern mining -> writes
     `.byte-os/evolve-proposals.json` with actionable rule-encoding candidates.
  6. Event-driven autonomous seminar trigger evaluation (via `seminar_ctl.py` if present).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import shutil
from pathlib import Path
import re
import sys
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import audit_docs  # noqa: E402
import expectation_audit  # noqa: E402
import learning  # noqa: E402
import fast_router  # noqa: E402
import gate_lock  # noqa: E402
import watchdog  # noqa: E402

LESSON_SIGNAL_RE = re.compile(r"\b(P0|FAIL|STOP|STOP_LOSS|HOLD)\b|撤回|私换分母|泄露|不公|反例|未决", re.IGNORECASE)

RECURRING_PATTERNS: list[tuple[str, str, re.Pattern[str], str]] = [
    (
        "binding_or_order_drift",
        "切前先验身份/行序/键绑定缺口",
        re.compile(r"(先验身份|换组名|错序|未绑定|未含实物摘要|按位置取数|无键)"),
        "在冻结底座入口对外部有序键、产物 SHA 与目标布局执行事前硬断言，禁止先分支再校验。",
    ),
    (
        "numeric_or_scale_instability",
        "数值稳定/绝对阈值/中心化舍入反例",
        re.compile(r"(舍入误差|假方差|绝对谱门|截谱|单样本尺度|伴随残差|溢出|非有限)"),
        "把临界值直接法复核、退化判未决与非有限值先于评分拦截沉淀进 frozen_harness.py 公共断言。",
    ),
    (
        "clock_or_exit_contract",
        "时钟余量/早退/强杀与送审资格耦合",
        re.compile(r"(单调钟|提前退出|TERM|核空|发车|早退|超窗|2,?700|BrokenPipe)"),
        "统一复用冻结底座时钟余量与独立进程组核空守卫，超时/未核空一律硬阻断送审。",
    ),
    (
        "statistical_overclaim",
        "统计尾频/误报保证过度宣称",
        re.compile(r"(家族误报|经验.*尾频|有效\s*p\s*值|过度宣称|不能替代.*交互)"),
        "在送审前红队清单强制区分经验重抽尾频与有效 p 值，单折阶段默认收窄为开发止损口径。",
    ),
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def utc_now_iso() -> str:
    return utc_now().isoformat().replace("+00:00", "Z")


def parse_iso(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _load_program(root_real: Path) -> dict[str, Any]:
    return audit_docs.safe_read_json(root_real / ".byte-os" / "program.json") or {}


def _scan_recent_events(root_real: Path, since_epoch: float, max_days: float = 7.0) -> tuple[int, list[dict[str, Any]]]:
    prog = _load_program(root_real)
    cutoff = max(0.0, utc_now().timestamp() - max_days * 86400.0)
    new_since_last = 0
    recent: list[dict[str, Any]] = []
    for lane in prog.get("lanes") or []:
        lid = str(lane.get("id") or "")
        ldir = str(lane.get("dir") or "")
        if not ldir:
            continue
        ev_dir = root_real / ldir / "events"
        if not ev_dir.is_dir() or ev_dir.is_symlink():
            continue
        for p in sorted(ev_dir.glob("[!.]*.md"), key=lambda x: x.stat().st_mtime, reverse=True)[:16]:
            if p.is_symlink() or not p.is_file():
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_mtime > since_epoch:
                new_since_last += 1
            if st.st_mtime >= cutoff:
                try:
                    text = p.read_text(encoding="utf-8", errors="replace")[:8000]
                except OSError:
                    text = ""
                recent.append({
                    "lane": lid,
                    "id": p.stem,
                    "path": str(p.relative_to(root_real)),
                    "mtime": st.st_mtime,
                    "text": text,
                })
    recent.sort(key=lambda x: x["mtime"], reverse=True)
    return new_since_last, recent


def _find_stale_lane_docs(root_real: Path, stale_hours: float = 12.0) -> list[dict[str, Any]]:
    """Detect lanes where subdirs/events moved recently while current.md fell behind."""
    prog = _load_program(root_real)
    stale: list[dict[str, Any]] = []
    for lane in prog.get("lanes") or []:
        lid = str(lane.get("id") or "")
        ldir = str(lane.get("dir") or "")
        if not ldir:
            continue
        base = root_real / ldir
        if not base.is_dir() or base.is_symlink():
            continue
        cur = base / "current.md"
        cur_mtime = cur.stat().st_mtime if cur.is_file() and not cur.is_symlink() else 0.0
        latest_work = cur_mtime
        latest_path = ""
        try:
            for child in base.iterdir():
                if child.name.startswith(".") or child.name in ("current.md", "receipts"):
                    continue
                try:
                    mt = child.stat().st_mtime
                    if mt > latest_work:
                        latest_work = mt
                        latest_path = str(child.relative_to(root_real))
                except OSError:
                    pass
        except OSError:
            pass
        lag_hours = (latest_work - cur_mtime) / 3600.0 if latest_work > cur_mtime else 0.0
        if lag_hours >= stale_hours:
            stale.append({
                "lane": lid,
                "currentPath": f"{ldir}/current.md",
                "latestActivityPath": latest_path,
                "lagHours": round(lag_hours, 1),
            })
    return stale


def _count_lesson_signals(root_real: Path, recent_events: list[dict[str, Any]]) -> int:
    count = 0
    for rel in (".byte-os/LESSONS.md", ".byte-os/system-evolution-log.md"):
        lf = root_real / rel
        if lf.is_file() and not lf.is_symlink():
            for line in lf.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.lstrip().startswith(("-", "*", "|", "#")) and LESSON_SIGNAL_RE.search(line):
                    count += 1
    for ev in recent_events:
        if ev["lane"] == "editor" and LESSON_SIGNAL_RE.search(ev["text"][:1500]):
            count += 1
    return count


def _mine_evolution_proposals(
    root_real: Path,
    recent_events: list[dict[str, Any]],
    stale_lanes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    proposals: list[dict[str, Any]] = []
    for pid, title, rx, suggestion in RECURRING_PATTERNS:
        hits: list[str] = []
        for ev in recent_events:
            if rx.search(ev["text"]):
                hits.append(ev["path"])
        if len(hits) >= 2:
            proposals.append({
                "id": f"encode-{pid}",
                "kind": "encode_recurring_failure",
                "severity": "P1" if len(hits) >= 3 else "info",
                "title": f"高频踩坑待固化为代码门禁：{title}（近 7 天命中 {len(hits)} 次）",
                "evidenceCount": len(hits),
                "evidence": hits[:6],
                "suggestedAction": suggestion,
            })
    for st in stale_lanes:
        proposals.append({
            "id": f"sync-current-{st['lane']}",
            "kind": "stale_lane_current",
            "severity": "info",
            "title": f"车道 {st['lane']} 的 current.md 落后真实进度 {st['lagHours']} 小时",
            "evidenceCount": 1,
            "evidence": [st["currentPath"], st["latestActivityPath"]],
            "suggestedAction": f"同步更新 {st['currentPath']}，避免 Byte 面板滞后。",
        })
    return proposals


def _evaluate_seminar_triggers(root_real: Path) -> list[dict[str, Any]]:
    for cand in (
        _SCRIPT_DIR.parent.parent / "byte-bridge" / "scripts",
        _SCRIPT_DIR.parent.parent / "byte-discuss" / "scripts",
    ):
        if (cand / "seminar_ctl.py").is_file():
            if str(cand) not in sys.path:
                sys.path.insert(0, str(cand))
            try:
                import seminar_ctl  # noqa: E402
                res = seminar_ctl.evaluate_triggers(root_real, max_age_hours=12.0)
                return list(res.get("triggers") or [])
            except Exception:
                return []
    return []


def _evaluate_reframe_and_linkage(
    root_real: Path,
    recent_events: list[dict[str, Any]],
    seminar_triggers: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """Compute cross-skill Reframe trigger signal and detect unused Byte capabilities ('死链审计')."""
    prog = _load_program(root_real)
    gov_re = re.compile(r"(协调|规则|治理|policy|skill|reframe|governance|handoff|文档|同步)", re.I)
    emp_re = re.compile(r"(实跑|实测|sha256|loss|mse|accuracy|pytest|benchmark|fold|gpu|metric|实验结果)", re.I)

    non_editor = [ev for ev in recent_events if ev.get("lane") != "editor"]
    stall_events = [
        ev["path"] for ev in non_editor[:4]
        if gov_re.search(ev.get("text") or "") and not emp_re.search(ev.get("text") or "")
    ]
    reasons: list[str] = []
    if len(stall_events) >= 2:
        reasons.append("governance_stall_without_new_empirical")
    for trig in seminar_triggers:
        if trig.get("recommendedReframe") == "full" or trig.get("kind") in (
            "decision_pivot", "repeated_hold", "governance_stall", "cross_topic_exchange"
        ):
            reasons.append(f"seminar_trigger:{trig.get('kind')}")

    sem_dir = root_real / ".byte-os" / "seminars"
    idx_data = audit_docs.safe_read_json(sem_dir / "index.json") or {}
    open_rooms = [r for r in (idx_data.get("rooms") or []) if isinstance(r, dict) and not r.get("closed")]
    rooms_missing_reframe: list[str] = []
    stale_open_seminars: list[str] = []
    now_ts = utc_now().timestamp()
    for r in open_rooms:
        rid = str(r.get("roomId") or "")
        if not rid:
            continue
        rec = audit_docs.safe_read_json(sem_dir / f"{rid}.json") or {}
        if not rec.get("reframeMode"):
            rooms_missing_reframe.append(rid[:8])
        created = parse_iso(rec.get("createdAt") or r.get("createdAt"))
        if created is not None and (now_ts - created.timestamp()) >= 12 * 3600.0:
            stale_open_seminars.append(rid[:8])

    configured: list[str] = []
    unused: list[dict[str, Any]] = []
    if isinstance(prog.get("reframePolicy"), dict) and prog["reframePolicy"].get("enabled"):
        configured.append("reframePolicy")
    if isinstance(prog.get("autonomousDecisionPolicy"), dict) and prog["autonomousDecisionPolicy"].get("enabled"):
        configured.append("autonomousDecisionPolicy")
    if sem_dir.is_dir():
        configured.append("seminars")

    ledger = root_real / ".byte-os" / "decisions.tsv"
    open_feedback_count = 0
    if ledger.is_file():
        configured.append("decisions_ledger")
        txt = ledger.read_text(encoding="utf-8", errors="replace")
        lines = [ln for ln in txt.splitlines()[1:] if ln.strip()]
        if "reframePolicy" in configured and lines and "[reframe:" not in "\n".join(lines[-8:]):
            unused.append({
                "id": "reframe_not_logged_in_decisions",
                "detail": "项目已启用 reframePolicy，但最近决策账本无 [reframe:*] 留痕。",
            })
        try:
            wf_scripts = _SCRIPT_DIR.parent.parent / "byte-workflow" / "scripts"
            if wf_scripts.is_dir() and str(wf_scripts) not in sys.path:
                sys.path.insert(0, str(wf_scripts))
            import decision_log  # noqa: E402
            rep = decision_log.verify_ledger(ledger, root_real)
            open_feedback_count = int(rep.get("open_count") or 0)
        except Exception:
            pass
    elif "autonomousDecisionPolicy" in configured:
        unused.append({
            "id": "autonomous_policy_missing_ledger",
            "detail": "已配置 autonomousDecisionPolicy，但缺少 .byte-os/decisions.tsv 自主决策账本。",
        })

    if rooms_missing_reframe and "reframePolicy" in configured:
        unused.append({
            "id": "open_seminar_missing_reframe_mode",
            "detail": f"活跃研讨间 {', '.join(rooms_missing_reframe)} 未标注 reframeMode，可能未按 Reframe 开场。",
        })
    if stale_open_seminars:
        unused.append({
            "id": "stale_open_seminar_unclosed",
            "detail": f"研讨间 {', '.join(stale_open_seminars)} 超过 12h 尚未收敛闭环并入账。",
        })
    if open_feedback_count > 0:
        unused.append({
            "id": "unclosed_feedback_items",
            "detail": f"decisions.tsv 尚有 {open_feedback_count} 条 open 反馈/意见未闭环。",
        })

    hook_missing: list[dict[str, str]] = []
    unmounted_local_skills: list[str] = []
    if isinstance(prog.get("skillHooks"), dict):
        configured.append("skillHooks")
    try:
        rf_scripts = _SCRIPT_DIR.parent.parent / "byte-reframe" / "scripts"
        if rf_scripts.is_dir() and str(rf_scripts) not in sys.path:
            sys.path.insert(0, str(rf_scripts))
        import skill_hooks  # noqa: E402
        hv = skill_hooks.validate_hooks(root_real)
        hook_missing = list(hv.get("missingSkills") or [])
        unmounted_local_skills = list(hv.get("unmountedProjectSkills") or [])
        if hook_missing:
            unused.append({
                "id": "broken_skill_hook",
                "detail": f"skillHooks 存在找不到的技能路径：{', '.join(m['skill'] for m in hook_missing)}。",
            })
        if unmounted_local_skills:
            unused.append({
                "id": "unmounted_project_skills",
                "detail": f"项目 .agents/skills/ 中存在未挂载到 skillHooks 槽位的本地技能：{', '.join(unmounted_local_skills)}。",
            })
    except Exception:
        pass

    if reasons:
        recommended_tier = "full"
    elif open_rooms or unused:
        recommended_tier = "light"
    else:
        recommended_tier = "skip"

    linkage_proposals: list[dict[str, Any]] = []
    if len(stall_events) >= 2:
        linkage_proposals.append({
            "id": "reframe-trigger-governance-stall",
            "kind": "reframe_trigger",
            "severity": "P1",
            "title": f"检测到连续 {len(stall_events)} 条治理/文档产出而无新实证，建议 Full Reframe 破局",
            "evidenceCount": len(stall_events),
            "evidence": stall_events[:4],
            "suggestedAction": "运行 reframe_check.py --recommend 或开一轮 Full Reframe 研讨自主收敛到最小可证伪执行波次。",
        })
    for u in unused:
        linkage_proposals.append({
            "id": f"unused-{u['id']}",
            "kind": "unused_capability",
            "severity": "info",
            "title": f"已配置 Byte 能力疑似未联动：{u['detail']}",
            "evidenceCount": 1,
            "evidence": configured,
            "suggestedAction": u["detail"],
        })

    reframe_signal = {
        "recommendedTier": recommended_tier,
        "reasons": reasons or ([f"tier:{recommended_tier}"] if recommended_tier != "skip" else []),
        "stallCount": len(stall_events),
    }
    feature_util = {
        "configuredCapabilities": configured,
        "unusedCount": len(unused),
        "unused": unused,
        "openFeedbackCount": open_feedback_count,
        "staleOpenSeminars": stale_open_seminars,
        "missingSkillHooks": hook_missing,
        "unmountedProjectSkills": unmounted_local_skills,
    }
    return reframe_signal, feature_util, linkage_proposals


def _check_external_oracle(root_real: Path, max_age_hours: float = 48.0) -> dict[str, Any]:
    for cand in (
        _SCRIPT_DIR.parent.parent / "byte-do" / "scripts",
        _SCRIPT_DIR.parent.parent / "byte-research" / "scripts",
    ):
        if (cand / "external_oracle_gate.py").is_file():
            if str(cand) not in sys.path:
                sys.path.insert(0, str(cand))
            try:
                import external_oracle_gate  # noqa: E402
                return external_oracle_gate.check_freshness(root_real, max_age_hours=max_age_hours)
            except Exception:
                return {"ok": True, "skipped": True, "stale_topics": []}
    return {"ok": True, "skipped": True, "stale_topics": []}


def _append_action_log(root_real: Path, entry: dict[str, Any]) -> None:
    log_path = root_real / ".byte-os" / "evolve-actions.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def cmd_pulse(
    project: Path,
    cadence_days: float = 1.0,
    force: bool = False,
    event_driven: bool = False,
    event_threshold: int = 3,
    check_update: bool = False,
    auto_apply_update: bool = False,
    auto_apply_safe: bool = False,
    verify_controls: bool = True,
) -> dict[str, Any]:
    root_real = project.resolve()
    state_file = root_real / ".byte-os" / "evolve-state.json"
    proposals_file = root_real / ".byte-os" / "evolve-proposals.json"
    lesson = learning.summary(root_real)
    prev = audit_docs.safe_read_json(state_file) or {}
    last_pulse = parse_iso(prev.get("lastPulseAt"))
    now = utc_now()
    since_epoch = last_pulse.timestamp() if last_pulse is not None else 0.0
    new_events_count, recent_events = _scan_recent_events(root_real, since_epoch=since_epoch)

    trigger_reason = "forced" if force else "initial"
    if not force and last_pulse is not None:
        age_days = (now - last_pulse).total_seconds() / 86400.0
        time_due = age_days >= cadence_days
        event_due = event_driven and new_events_count >= max(1, event_threshold)
        if not time_due and not event_due:
            return {
                "ok": True,
                "schema": 1,
                "due": False,
                "status": "not_due",
                "learning": lesson,
                "project": str(root_real),
                "lastPulseAt": prev.get("lastPulseAt"),
                "ageDays": round(age_days, 3),
                "cadenceDays": cadence_days,
                "newEventsSinceLastPulse": new_events_count,
                "eventThreshold": event_threshold,
                "pulseCount": int(prev.get("pulseCount", 0)),
            }
        trigger_reason = "event_driven" if (event_due and not time_due) else "cadence_due"

    hygiene = audit_docs.cmd_hygiene(
        root_real,
        check_update_flag=check_update,
        auto_apply_update=auto_apply_update,
        verify_controls=verify_controls,
    )

    locks_dir = root_real / ".byte-os" / "gate-locks"
    lock_results: list[dict[str, Any]] = []
    invalid_locks = 0
    archived_locks: list[str] = []
    if locks_dir.is_dir() and not locks_dir.is_symlink():
        for lf in sorted(locks_dir.glob("*.lock.json")):
            if lf.is_symlink() or not lf.is_file():
                continue
            lr = gate_lock.validate_lock_file(lf)
            if not lr["ok"]:
                if auto_apply_safe:
                    arch_dir = root_real / ".byte-os" / "archive" / "gate-locks"
                    arch_dir.mkdir(parents=True, exist_ok=True)
                    dest = arch_dir / lf.name
                    if dest.exists():
                        dest = arch_dir / f"{lf.stem}.{int(now.timestamp())}.json"
                    shutil.move(str(lf), str(dest))
                    archived_locks.append(str(dest.relative_to(root_real)))
                    _append_action_log(
                        root_real,
                        {
                            "at": utc_now_iso(),
                            "action": "archive_invalid_lock",
                            "from": str(lf.relative_to(root_real)),
                            "to": str(dest.relative_to(root_real)),
                        },
                    )
                    continue
                invalid_locks += 1
            lock_results.append(lr)

    rules_count = len(hygiene.get("rules", {}).get("rules", []) or [])
    lesson_signals = _count_lesson_signals(root_real, recent_events)
    encoded_count = rules_count + len(lock_results)
    stale_lanes = _find_stale_lane_docs(root_real)
    proposals = _mine_evolution_proposals(root_real, recent_events, stale_lanes)
    expectation = expectation_audit.scan_project(root_real, days=3.0, write=True)
    repeat = expectation.get("possibleRepeatFeedback", 0)
    if repeat and lesson.get("enabled"):
        proposals.append({
            "id": "check-repeated-feedback", "kind": "review_method", "severity": "info",
            "title": "可能有重复提醒，核对本轮交付、上游方法和先前改进是否生效。",
            "evidenceCount": repeat, "evidence": [".byte-os/expectation-audit.json"],
            "suggestedAction": "查实后修复并用反例验证。文本匹配本身不授权改动，也不证明发生回退。",
        })
    for gap in expectation.get("gaps") or []:
        proposals.append({
            "id": f"expectation-gap-{gap['id']}",
            "kind": "user_expectation_gap",
            "severity": "P1" if gap.get("status") == "gap" else "info",
            "title": f"近 3 天全端期望偏差（{gap.get('scope')}）：{gap.get('title')}",
            "evidenceCount": int(gap.get("matchedRequests", 0)),
            "evidence": [f"{s.get('harness')}:{s.get('session')}: {s.get('text','')[:80]}" for s in (gap.get("samples") or [])[:3]],
            "suggestedAction": str(gap.get("detail") or ""),
        })
    oracle_freshness = _check_external_oracle(root_real)
    if not oracle_freshness.get("ok") and oracle_freshness.get("stale_topics"):
        proposals.append({
            "id": "external-oracle-stale",
            "kind": "external_oracle_stale",
            "severity": "info",
            "title": f"以下课题超过 48h 未留痕网页先知/Deep Research 咨询：课题 {', '.join(oracle_freshness['stale_topics'])}",
            "evidenceCount": len(oracle_freshness["stale_topics"]),
            "evidence": oracle_freshness["stale_topics"],
            "suggestedAction": "用 external_oracle_gate.py 记录脱敏外部强模型或 Deep Research 建议并分发主力。",
        })
    seminar_triggers = _evaluate_seminar_triggers(root_real)
    reframe_signal, feature_util, linkage_proposals = _evaluate_reframe_and_linkage(
        root_real, recent_events, seminar_triggers
    )
    proposals.extend(linkage_proposals)
    regressions = lesson.get("counts", {}).get("review", 0)
    if regressions:
        proposals.insert(0, {
            "id": "learning-regression", "kind": "review_learning_method", "severity": "info",
            "title": f"{regressions} 项改进出现回退，复查原假设、漏检原因和适用范围。",
            "evidenceCount": regressions, "evidence": [".byte-os/learning.json"],
            "suggestedAction": "重放原失败与新反例，检查入口和受影响的使用方。收窄、替换或撤销无效方法。",
        })

    actions = list(hygiene.get("recommendedActions", []))
    if invalid_locks > 0:
        actions.append(f"Fix {invalid_locks} invalid/vacuous gate lock(s) under .byte-os/gate-locks/.")
    if lesson_signals > 0 and encoded_count == 0:
        actions.append(
            f"Found {lesson_signals} lesson signal(s) with 0 encoded rules/gate locks; convert recurring bugs to checks."
        )
    for prop in proposals[:4]:
        actions.append(f"[自进化提案] {prop['title']}")
    for trig in seminar_triggers[:3]:
        kind = trig.get("kind") or trig.get("trigger") or "autonomous"
        actions.append(f"[自主研讨触发] {trig['title']} ({kind})")

    fast_res = fast_router.scan_project(root_real, write_attention=False)
    wd_res = watchdog.check_project(root_real, write_attention=False)
    seminar_attention = [
        {
            "id": f"seminar:{t['dedupeKey']}",
            "source": "self_evolve",
            "severity": "P1" if (t.get("kind") or t.get("trigger")) in ("repeated_hold", "decision_pivot") else "info",
            "kind": "autonomous_seminar_trigger",
            "title": t["title"],
            "detail": t.get("reason") or t.get("suggestedOpening") or "",
            "suggestRoom": {
                "title": t["title"],
                "members": t.get("recommendedMembers") or t.get("members") or [],
                "template": t.get("reason") or t.get("suggestedOpening") or "",
            },
        }
        for t in seminar_triggers[:5]
    ]
    combined_attention = (
        list(fast_res.get("attentionItems") or [])
        + list(wd_res.get("alerts") or [])
        + seminar_attention
    )
    att_payload = fast_router.merge_attention_items(root_real, combined_attention)

    all_ok = bool(hygiene.get("ok", True)) and invalid_locks == 0
    status = "healthy" if all_ok and not actions and int(att_payload.get("pendingCount", 0)) == 0 else "action_needed"
    pulse_count = int(prev.get("pulseCount", 0)) + 1
    checked_at = utc_now_iso()

    proposals_payload = {
        "learning": lesson,
        "schema": 1,
        "updatedAt": checked_at,
        "triggerReason": trigger_reason,
        "newEventsSinceLastPulse": new_events_count,
        "proposalsCount": len(proposals),
        "seminarTriggersCount": len(seminar_triggers),
        "reframeSignal": reframe_signal,
        "featureUtilization": feature_util,
        "proposals": proposals,
        "seminarTriggers": seminar_triggers,
    }
    audit_docs.atomic_write_json(proposals_file, proposals_payload, mode=0o644)

    state = {
        "schema": 1,
        "learning": lesson,
        "lastPulseAt": checked_at,
        "triggerReason": trigger_reason,
        "cadenceDays": cadence_days,
        "lastStatus": status,
        "pulseCount": pulse_count,
        "encodedRulesCount": rules_count,
        "gateLocksCount": len(lock_results),
        "archivedInvalidLocksCount": len(archived_locks),
        "lessonSignalsCount": lesson_signals,
        "proposalsCount": len(proposals),
        "staleLaneDocsCount": len(stale_lanes),
        "seminarTriggersCount": len(seminar_triggers),
        "reframeSignal": reframe_signal,
        "featureUtilization": feature_util,
        "oracleFreshness": oracle_freshness,
        "attentionCount": int(att_payload.get("pendingCount", 0)),
        "fastPathBlockedCount": int(fast_res.get("blockedCount", 0)),
        "watchdogAlertCount": int(wd_res.get("alertCount", 0)),
    }
    audit_docs.atomic_write_json(state_file, state, mode=0o644)

    return {
        "ok": all_ok,
        "schema": 1,
        "due": True,
        "learning": lesson,
        "triggerReason": trigger_reason,
        "status": status,
        "project": str(root_real),
        "checkedAt": checked_at,
        "pulseCount": pulse_count,
        "cadenceDays": cadence_days,
        "newEventsSinceLastPulse": new_events_count,
        "hygiene": hygiene,
        "expectationAudit": {
            "days": expectation.get("days", 3.0),
            "gapCount": expectation.get("gapCount", 0),
            "harnesses": expectation.get("harnesses", {}),
        },
        "gateLocks": {
            "count": len(lock_results),
            "invalidCount": invalid_locks,
            "archivedInvalid": archived_locks,
            "locks": lock_results,
        },
        "oracleFreshness": oracle_freshness,
        "fastPath": {
            "blockedCount": int(fast_res.get("blockedCount", 0)),
            "escalatedCount": int(fast_res.get("escalatedCount", 0)),
            "readyCount": int(fast_res.get("readyCount", 0)),
            "ruleP0Count": int(fast_res.get("ruleP0Count", 0)),
        },
        "watchdog": {
            "leaseStatus": wd_res.get("leaseStatus"),
            "checkpointStatus": wd_res.get("checkpointStatus"),
            "checkpointsCount": int(wd_res.get("checkpointsCount", 0)),
            "alertCount": int(wd_res.get("alertCount", 0)),
        },
        "attention": {
            "pendingCount": int(att_payload.get("pendingCount", 0)),
            "totalItems": len(att_payload.get("items") or []),
        },
        "encodingHealth": {
            "encodedRulesCount": rules_count,
            "gateLocksCount": len(lock_results),
            "lessonSignalsInProse": lesson_signals,
            "proposalsCount": len(proposals),
            "staleLaneDocs": stale_lanes,
        },
        "proposalsPath": str(proposals_file.relative_to(root_real)),
        "reframeSignal": reframe_signal,
        "featureUtilization": feature_util,
        "proposals": proposals,
        "seminarTriggers": seminar_triggers,
        "nextActions": actions,
    }


def cmd_auto_tick(
    project: Path,
    *,
    event_threshold: int = 2,
    cadence_hours: float = 6.0,
) -> dict[str, Any]:
    """Zero-token silent trigger: runs cmd_pulse only when new events or cadence warrant it (no cron needed)."""
    return cmd_pulse(
        project=project,
        cadence_days=max(0.05, cadence_hours / 24.0),
        force=False,
        event_driven=True,
        event_threshold=max(1, event_threshold),
        check_update=False,
        auto_apply_update=False,
        auto_apply_safe=True,
        verify_controls=True,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    pp = sub.add_parser("pulse", help="Run periodic + event-driven zero-token self-evolution pulse.")
    pp.add_argument("--project", type=Path, required=True)
    pp.add_argument("--cadence-days", type=float, default=1.0)
    pp.add_argument("--event-driven", action="store_true", help="Also run when >= --event-threshold new events arrived")
    pp.add_argument("--event-threshold", type=int, default=3)
    pp.add_argument("--force", action="store_true")
    pp.add_argument("--check-update", action="store_true")
    pp.add_argument("--auto-apply-update", action="store_true")
    pp.add_argument("--auto-apply-safe", action="store_true", help="Reversibly archive invalid gate locks & log safe cleanups")
    pp.add_argument("--no-verify-controls", action="store_true")
    pp.add_argument("--json", action="store_true")

    at = sub.add_parser("auto-tick", help="Lightweight entry/watcher hook for zero-cron event-driven self-evolution.")
    at.add_argument("--project", type=Path, required=True)
    at.add_argument("--event-threshold", type=int, default=2)
    at.add_argument("--cadence-hours", type=float, default=6.0)
    at.add_argument("--quiet", action="store_true")
    at.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "auto-tick":
        res = cmd_auto_tick(
            project=args.project,
            event_threshold=args.event_threshold,
            cadence_hours=args.cadence_hours,
        )
        if not args.quiet:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    res = cmd_pulse(
        project=args.project,
        cadence_days=args.cadence_days,
        force=args.force,
        event_driven=args.event_driven,
        event_threshold=args.event_threshold,
        check_update=args.check_update,
        auto_apply_update=args.auto_apply_update,
        auto_apply_safe=args.auto_apply_safe,
        verify_controls=not args.no_verify_controls,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
