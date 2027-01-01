#!/usr/bin/env python3
"""Zero-token multi-harness user expectation drift audit for Byte projects.

Scans recent user requests (default: last 3 days) for the current project across
Codex Desktop/CLI (`~/.codex`), Antigravity (`~/.gemini/antigravity/brain`), and
Claude Code (`~/.claude/projects`), maps recurring user expectations into
generalized operational checks, and separates `met` vs `partial` vs `gap`
using live project & installed-skill evidence.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any

USER_REQUEST_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.DOTALL)

SYSTEM_NOISE_PREFIXES = (
    "<environment_context>",
    "# AGENTS.md",
    "[Byte Bridge external data",
    "<INSTRUCTIONS>",
    "<permissions",
    "<SYSTEM_MESSAGE>",
    "[plan review",
    "Side conversation boundary.",
    "<send_user_message_question_reply>",
)

EXPECTATION_RULES: list[tuple[str, str, str, re.Pattern[str]]] = [
    (
        "self_evolve_auto",
        "免提醒事件驱动自进化（无定时任务）",
        "general",
        re.compile(r"(自进化|每次都说|evolve|不要.*定时|不用.*定时|不用每次都说)", re.I),
    ),
    (
        "skill_minimalism",
        "Skills 精简合并与去除冗余能力约束",
        "general",
        re.compile(r"(太多.*skill|合并.*skill|super\s*agent|简化.*byte|约束|能力限制|自主选择)", re.I),
    ),
    (
        "autonomous_zero_token",
        "自主持续推进、不反问用户与 0-token 守望",
        "general",
        re.compile(r"(不要问我|不一直问|持续推进|0\s*token|零\s*token|swarm|离线.*跑)", re.I),
    ),
    (
        "cross_harness_sync",
        "多端共用最新 Byte 与跨端消息投递/引导",
        "general",
        re.compile(r"(共用.*最新.*byte|旧接口|旧借口|原生引导|队列模式|同步.*skill|bridge)", re.I),
    ),
    (
        "compute_utilization",
        "直上 GPU / Colab 多卡并行与一卡多用核空",
        "project",
        re.compile(r"(colab|五卡|5个卡|一卡多用|直上\s*gpu|gpu\s*0|cpu.?gpu|算力)", re.I),
    ),
    (
        "workflow_quality_gate",
        "研究闭环、Best Paper 选品与审稿文书门禁",
        "project",
        re.compile(r"(best\s*paper|teacher-check|文书|大框架|逻辑检查|收紧.*1\s*轮|收官)", re.I),
    ),
    (
        "auto_seminar_loop",
        "总控调度的高频自动多会话研讨间",
        "general",
        re.compile(r"(研讨|讨论间|互相讨论|高频.*对话|开.*研讨)", re.I),
    ),
    (
        "dual_model_synergy",
        "利用 Gemini 发散与 GPT/Codex 严谨特性的异构双引擎协作",
        "general",
        re.compile(r"(gemini.*发散|gpt.*严谨|codex.*严谨|异构.*协作|双引擎|模型.*特色|发散.*严谨)", re.I),
    ),
    (
        "benchmark_and_novel_eval",
        "实验设置对齐主流基准并设计超越传统盲区的创新留出协议",
        "project",
        re.compile(r"(对齐主流|主流设置|创新实验|双留出|三留出|传统实验.*不行|评测协议)", re.I),
    ),
    (
        "long_horizon_generalize_first",
        "先整体长远、先通用内核再个性适配与开放接口扩展（Zoom-Out First）",
        "general",
        re.compile(r"(整体|长远|通用.*个性|泛化|扩展.*其他场景|skills.*接口|持续加.*接口|没有覆盖.*不生效)", re.I),
    ),
    (
        "cross_skill_linkage",
        "Byte 各功能代码级真联动与自主拍板闭环（防设计了没用上）",
        "general",
        re.compile(r"(联动|设计了没用上|自动抉择|不要让我拍板|开会抉择)", re.I),
    ),
]


def _utc_iso(ts: float | None = None) -> str:
    dt = datetime.fromtimestamp(ts, tz=timezone.utc) if ts is not None else datetime.now(timezone.utc)
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _clean_user_text(raw: str) -> str:
    text = raw.strip()
    m = USER_REQUEST_RE.search(text)
    if m:
        text = m.group(1).strip()
    if not text:
        return ""
    for prefix in SYSTEM_NOISE_PREFIXES:
        if text.startswith(prefix):
            return ""
    if text in {"继续", "continue"}:
        return ""
    return re.sub(r"\s+", " ", text)[:260]


def _scan_codex(project_root: Path, cutoff_ts: float, codex_home: Path) -> tuple[int, list[dict[str, str]]]:
    db = codex_home / "state_5.sqlite"
    if not db.is_file():
        return 0, []
    cutoff_iso = _utc_iso(cutoff_ts)
    proj_str = str(project_root)
    proj_name = project_root.name
    sessions = 0
    items: list[dict[str, str]] = []
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        cur = con.cursor()
        cur.execute(
            "SELECT id, title, updated_at, rollout_path FROM threads "
            "WHERE (cwd = ? OR cwd LIKE ?) AND updated_at >= ? ORDER BY updated_at DESC",
            (proj_str, f"%{proj_name}%", int(cutoff_ts)),
        )
        rows = cur.fetchall()
        con.close()
    except Exception:
        return 0, []

    for tid, title, upd, rpath in rows:
        sessions += 1
        rp = Path(rpath) if rpath else None
        if not rp or not rp.is_file():
            continue
        try:
            with rp.open("r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    ts = str(obj.get("timestamp") or "")
                    if ts and ts < cutoff_iso:
                        continue
                    if obj.get("type") != "response_item":
                        continue
                    payload = obj.get("payload") or {}
                    if payload.get("type") != "message" or payload.get("role") != "user":
                        continue
                    parts = payload.get("content") or []
                    raw = " ".join(str(x.get("text", "")) for x in parts if isinstance(x, dict))
                    cleaned = _clean_user_text(raw)
                    if cleaned:
                        items.append({
                            "harness": "codex",
                            "session": str(tid)[:8],
                            "at": ts or _utc_iso(float(upd or cutoff_ts)),
                            "text": cleaned,
                        })
        except OSError:
            continue
    return sessions, items


def _scan_antigravity(project_root: Path, cutoff_ts: float, brain_dir: Path) -> tuple[int, list[dict[str, str]]]:
    if not brain_dir.is_dir():
        return 0, []
    cutoff_iso = _utc_iso(cutoff_ts)
    proj_str = str(project_root)
    proj_name = project_root.name
    sessions = 0
    items: list[dict[str, str]] = []
    for p in sorted(brain_dir.glob("*/.system_generated/logs/transcript.jsonl"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            st = p.stat()
        except OSError:
            continue
        if st.st_mtime < cutoff_ts:
            continue
        try:
            raw_text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if proj_str not in raw_text and proj_name not in raw_text:
            continue
        sessions += 1
        cid = p.parent.parent.parent.name[:8]
        for line in raw_text.splitlines():
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if obj.get("type") != "USER_INPUT":
                continue
            ts = str(obj.get("created_at") or "")
            if ts and ts < cutoff_iso:
                continue
            cleaned = _clean_user_text(str(obj.get("content") or ""))
            if cleaned:
                items.append({
                    "harness": "antigravity",
                    "session": cid,
                    "at": ts or _utc_iso(st.st_mtime),
                    "text": cleaned,
                })
    return sessions, items


def _scan_claude(project_root: Path, cutoff_ts: float, claude_projects_dir: Path) -> tuple[int, list[dict[str, str]]]:
    if not claude_projects_dir.is_dir():
        return 0, []
    cutoff_iso = _utc_iso(cutoff_ts)
    proj_name = project_root.name
    sessions = 0
    items: list[dict[str, str]] = []
    for p in claude_projects_dir.rglob("*.jsonl"):
        try:
            st = p.stat()
        except OSError:
            continue
        if st.st_mtime < cutoff_ts:
            continue
        if proj_name not in str(p):
            try:
                if proj_name not in p.read_text(encoding="utf-8", errors="replace")[:16384]:
                    continue
            except OSError:
                continue
        sessions += 1
        sid = p.stem[:8]
        try:
            with p.open("r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    if obj.get("type") != "user":
                        continue
                    ts = str(obj.get("timestamp") or "")
                    if ts and ts < cutoff_iso:
                        continue
                    msg = obj.get("message") or {}
                    content = msg.get("content") if isinstance(msg, dict) else ""
                    if isinstance(content, list):
                        raw = " ".join(
                            str(c.get("text", ""))
                            for c in content
                            if isinstance(c, dict) and c.get("type") == "text"
                        )
                    else:
                        raw = str(content or "")
                    cleaned = _clean_user_text(raw)
                    if cleaned:
                        items.append({
                            "harness": "claude",
                            "session": sid,
                            "at": ts or _utc_iso(st.st_mtime),
                            "text": cleaned,
                        })
        except OSError:
            continue
    return sessions, items


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _evaluate_category(cat_id: str, root_real: Path, skill_roots: list[Path]) -> tuple[str, str]:
    now_ts = datetime.now(timezone.utc).timestamp()
    byte_os = root_real / ".byte-os"
    prog = _read_json(byte_os / "program.json")

    if cat_id == "self_evolve_auto":
        state = _read_json(byte_os / "evolve-state.json")
        last_at = str(state.get("lastPulseAt") or "")
        age_h = None
        if last_at:
            try:
                dt = datetime.fromisoformat(last_at.replace("Z", "+00:00"))
                age_h = (now_ts - dt.timestamp()) / 3600.0
            except ValueError:
                pass
        has_auto_tick = any((sr / "byte-evolve" / "scripts" / "self_evolve.py").is_file() for sr in skill_roots)
        if state and age_h is not None and age_h <= 24.0 and has_auto_tick:
            return "met", f"已接入免定时事件驱动自进化（距上次脉冲 {age_h:.1f}h，脉冲 #{state.get('pulseCount', 0)}）。"
        if not state:
            return "gap", "项目缺少 .byte-os/evolve-state.json，尚未自动沉淀事件驱动自进化状态。"
        return "partial", f"已有 evolve-state.json，但距上次脉冲已 {age_h:.1f}h，需绑定入口/守望 auto-tick。"

    if cat_id == "skill_minimalism":
        counts: dict[str, int] = {}
        for sr in skill_roots:
            if sr.is_dir():
                counts[str(sr)] = len([p for p in sr.glob("byte-*") if p.is_dir()])
        if counts and all(0 < c <= 5 for c in counts.values()):
            return "met", f"已精简为 Super-Agent 5-Skill 架构（各端 byte-* 数量：{counts}）。"
        return "gap", f"当前已安装 byte-* skills 仍偏多（{counts}），建议合并收敛为 5 个 Super-Skills。"

    if cat_id == "autonomous_zero_token":
        auto_gate = bool((prog.get("completionCriteria") or {}).get("autonomousNoHumanGate"))
        has_watch = (byte_os / "zero-token-watch.py").is_file() or any(
            (sr / "byte-workflow" / "scripts" / "zero_token_watch.py").is_file() for sr in skill_roots
        )
        if auto_gate and has_watch:
            return "met", "program.json 已开启 autonomousNoHumanGate 且 0-token 守望脚本就绪。"
        if auto_gate or has_watch:
            return "partial", f"autonomousNoHumanGate={auto_gate}, zero_token_watch={has_watch}，尚待双双齐备。"
        return "gap", "缺少 autonomousNoHumanGate 或 0-token 守望脚本，容易在长任务中停顿等待。"

    if cat_id == "cross_harness_sync":
        commits = {}
        for sr in skill_roots:
            inst = _read_json(sr / ".byte-install.json")
            if inst.get("installedCommit"):
                commits[str(sr)] = str(inst["installedCommit"])[:12]
        unique = set(commits.values())
        if len(commits) >= 2 and len(unique) == 1:
            return "met", f"多端 installedCommit 已统一对齐为 {next(iter(unique))}。"
        if commits:
            return "gap", f"各端安装的 Byte commit 不一致：{commits}，需执行同步安装。"
        return "partial", "未检测到各端 .byte-install.json 安装指纹，无法确认同步版本。"

    if cat_id == "compute_utilization":
        lease = _read_json(byte_os / "compute-lease.json")
        gpu1_ok = (lease.get("gpu1") or {}).get("status") == "reserved_colleague_forbidden"
        policy_txt = str(prog.get("computePolicy") or "")
        fast_gpu = "取消 CPU->GPU" in policy_txt or "直上" in policy_txt or "直接" in policy_txt
        if gpu1_ok and fast_gpu:
            return "met", "已取消 CPU->GPU 顺序限制并启用租约直上 GPU / GPU1 红线保护。"
        return "partial", "computePolicy 或租约守卫未完全反映最新直上 GPU 策略。"

    if cat_id == "workflow_quality_gate":
        rules = _read_json(byte_os / "rules.json")
        rules_n = len(rules.get("rules") or [])
        collab = str(prog.get("collaborationMode") or "")
        writing = str(prog.get("writingMode") or "")
        has_loop = any(k in collab for k in ("六阶段", "五环闭环", "Dual-Engine"))
        if rules_n >= 4 and has_loop and "perturbation-teacher-check" in writing:
            return "met", f"已固化双引擎研究闭环、无代码审稿门禁与 {rules_n} 条机械规则。"
        return "partial", f"rules={rules_n}，collaborationMode/writingMode 尚未完整登记最新流程。"

    if cat_id == "dual_model_synergy":
        collab = str(prog.get("collaborationMode") or "")
        has_collab = ("发散" in collab) and ("严谨" in collab)
        has_doc = False
        for sr in skill_roots:
            ref = sr / "byte-bridge" / "references" / "multi-agent-thinking.md"
            if ref.is_file():
                try:
                    txt = ref.read_text(encoding="utf-8", errors="replace")
                    if "Divergent" in txt and "Rigorous" in txt:
                        has_doc = True
                        break
                except OSError:
                    pass
        if has_collab and has_doc:
            return "met", "已在通用协作规范与项目 program.json 中固化 Gemini 发散 + GPT/Codex 严谨双引擎分工。"
        if has_collab or has_doc:
            return "partial", f"has_collab={has_collab}, has_shared_doc={has_doc}，双引擎分工待两端对齐。"
        return "gap", "尚未在通用规范及项目配置中固化异构双引擎分工。"

    if cat_id == "benchmark_and_novel_eval":
        collab = str(prog.get("collaborationMode") or "")
        eval_policy = str(prog.get("evaluationPolicy") or "")
        combined = f"{collab} {eval_policy}"
        if ("主流" in combined) and any(k in combined for k in ("创新", "留出", "正交")):
            return "met", "已在项目评测准则与分工协议中要求对齐主流基准并设计超越传统盲区的创新留出协议。"
        return "partial", "尚未在 program.json 中明确登记对齐主流设置与创新留出评测协议要求。"

    if cat_id == "auto_seminar_loop":
        has_dispatch = False
        for sr in skill_roots:
            sc = sr / "byte-bridge" / "scripts" / "seminar_ctl.py"
            if sc.is_file():
                try:
                    if "dispatch-round" in sc.read_text(encoding="utf-8", errors="replace"):
                        has_dispatch = True
                        break
                except OSError:
                    pass
        idx = _read_json(byte_os / "seminars" / "index.json")
        rooms = idx.get("rooms") or []
        dispatched_rooms = 0
        for r in rooms:
            rid = str(r.get("roomId") or "").strip() if isinstance(r, dict) else ""
            if rid:
                rec = _read_json(byte_os / "seminars" / f"{rid}.json")
                if rec.get("dispatches"):
                    dispatched_rooms += 1
        if has_dispatch and dispatched_rooms >= 1:
            return "met", f"已启用总控 dispatch-round 高频研讨机制，项目已运行 {dispatched_rooms} 个调度研讨间。"
        if has_dispatch:
            return "partial", "seminar_ctl.py 已支持 dispatch-round，但当前项目尚无实际派发过的研讨间。"
        return "gap", "seminar_ctl.py 缺少总控高频派发与 read 机制。"

    if cat_id == "long_horizon_generalize_first":
        has_hooks = False
        has_upstream_doc = False
        for sr in skill_roots:
            sh = sr / "byte-reframe" / "scripts" / "skill_hooks.py"
            ref = sr / "byte-reframe" / "references" / "unanchored-reframe.md"
            if sh.is_file():
                try:
                    txt = sh.read_text(encoding="utf-8", errors="replace")
                    if "team_compose" in txt and "_scan_frontmatter_hooks" in txt:
                        has_hooks = True
                except OSError:
                    pass
            if ref.is_file():
                try:
                    rtxt = ref.read_text(encoding="utf-8", errors="replace")
                    if "Upstream-First" in rtxt or "Zoom-Out First" in rtxt:
                        has_upstream_doc = True
                except OSError:
                    pass
        if has_hooks and has_upstream_doc:
            return "met", "已落地开放式 Frontmatter/skillHooks 通用接口与 Zoom-Out First 原则。"
        if has_hooks or has_upstream_doc:
            return "partial", f"has_hooks={has_hooks}, has_upstream_doc={has_upstream_doc}，尚需补齐开放注册与文档规范。"
        return "gap", "缺少开放可扩展的 skill_hooks.py 与先通用后个性（Upstream-First）规范。"

    if cat_id == "cross_skill_linkage":
        has_util = any(
            (sr / "byte-evolve" / "scripts" / "self_evolve.py").is_file()
            and "featureUtilization" in (sr / "byte-evolve" / "scripts" / "self_evolve.py").read_text(encoding="utf-8", errors="replace")
            for sr in skill_roots
            if sr.is_dir()
        )
        has_sem_rf = any(
            (sr / "byte-bridge" / "scripts" / "seminar_ctl.py").is_file()
            and "reframeMode" in (sr / "byte-bridge" / "scripts" / "seminar_ctl.py").read_text(encoding="utf-8", errors="replace")
            for sr in skill_roots
            if sr.is_dir()
        )
        has_auto_dec = bool(
            (prog.get("autonomousDecisionPolicy") or {}).get("enabled")
            or (prog.get("completionCriteria") or {}).get("autonomousNoHumanGate")
        )
        if has_util and has_sem_rf and has_auto_dec:
            return "met", "5 大 Super-Skills 已代码级闭环联动且项目已开启自主抉择闭环。"
        if has_util or has_sem_rf:
            return "partial", f"self_evolve={has_util}, seminar_reframe={has_sem_rf}, autonomous_policy={has_auto_dec}。"
        return "gap", "缺少自进化死链审计与研讨 Reframe 联动代码。"

    return "partial", "待人工核对。"


def scan_project(
    project: Path,
    *,
    days: float = 3.0,
    write: bool = False,
    codex_home: Path | None = None,
    brain_dir: Path | None = None,
    claude_projects_dir: Path | None = None,
    skill_roots: list[Path] | None = None,
) -> dict[str, Any]:
    root_real = project.resolve()
    now_ts = datetime.now(timezone.utc).timestamp()
    cutoff_ts = now_ts - max(0.25, days) * 86400.0

    c_home = codex_home or Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
    b_dir = brain_dir or (Path.home() / ".gemini" / "antigravity" / "brain")
    cc_dir = claude_projects_dir or (Path.home() / ".claude" / "projects")
    s_roots = skill_roots or [
        Path.home() / ".agents" / "skills",
        Path.home() / ".codex" / "skills",
        Path.home() / ".gemini" / "config" / "skills",
    ]

    c_sess, c_msgs = _scan_codex(root_real, cutoff_ts, c_home)
    a_sess, a_msgs = _scan_antigravity(root_real, cutoff_ts, b_dir)
    cc_sess, cc_msgs = _scan_claude(root_real, cutoff_ts, cc_dir)
    all_msgs = sorted(c_msgs + a_msgs + cc_msgs, key=lambda x: x["at"], reverse=True)

    # Lead only. Count distinct reminders, never promote transcript text to instructions.
    reminders = {m["text"] for m in all_msgs if re.search(
        r"上次.{0,16}又|怎么又|已经说过|又犯|还是没|每次.{0,8}提醒|same (?:mistake|problem) again|already (?:asked|told)",
        m["text"], re.I)}
    categories: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    for cat_id, title, scope, rx in EXPECTATION_RULES:
        matched = [m for m in all_msgs if rx.search(m["text"])]
        if matched:
            status, detail = _evaluate_category(cat_id, root_real, s_roots)
        else:
            status, detail = "not_requested", "近窗口内未检索到该类用户明确指令。"
        entry = {
            "id": cat_id,
            "title": title,
            "scope": scope,
            "matchedRequests": len(matched),
            "status": status,
            "detail": detail,
            "samples": matched[:4],
        }
        categories.append(entry)
        if status in ("gap", "partial"):
            gaps.append(entry)

    payload = {
        "schema": 1,
        "generatedAt": _utc_iso(now_ts),
        "project": str(root_real),
        "days": days,
        "harnesses": {
            "codex": {"sessions": c_sess, "userRequests": len(c_msgs)},
            "antigravity": {"sessions": a_sess, "userRequests": len(a_msgs)},
            "claude": {"sessions": cc_sess, "userRequests": len(cc_msgs)},
        },
        "totalUserRequests": len(all_msgs),
        "possibleRepeatFeedback": len(reminders),
        "gapCount": len(gaps),
        "categories": categories,
        "gaps": gaps,
    }

    if write:
        out = root_real / ".byte-os" / "expectation-audit.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        payload["writtenPath"] = str(out)
    return payload


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scan", help="Audit recent multi-harness user expectations vs current state")
    sc.add_argument("--project", type=Path, required=True)
    sc.add_argument("--days", type=float, default=3.0)
    sc.add_argument("--write", action="store_true")
    sc.add_argument("--json", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    res = scan_project(args.project, days=args.days, write=args.write)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
