#!/usr/bin/env python3
"""Structural completeness checker for Byte Reframe analysis documents."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SECTION_CHECKS = {
    "premise_audit": {
        "label": "Anti-sycophancy / premise & A/B disposition (merge/drop/revise/challenge)",
        "pattern": re.compile(
            r"(premise|assumption|merge|drop|discard|overlap|sycophancy|前提|假设|合并|删除|剔除|推翻|去锚定|反迎合)",
            re.I,
        ),
        "required_modes": ("light", "full"),
    },
    "mece_dimensions": {
        "label": "MECE orthogonal dimension breakdown",
        "pattern": re.compile(
            r"(mece|orthogonal|dimension|taxonomy|维度|正交|互斥|穷尽|重分类)",
            re.I,
        ),
        "required_modes": ("light", "full"),
    },
    "external_judge": {
        "label": "Independent external verification / falsification criterion",
        "pattern": re.compile(
            r"(external|independent|control|counterexample|falsif|pre-?regist|外部|独立|对照|反例|证伪|门禁)",
            re.I,
        ),
        "required_modes": ("light", "full"),
    },
    "sharpen_raw_material": {
        "label": "Sharpen rawest material & concrete specialist methods",
        "pattern": re.compile(
            r"(rawest|primary|specialist|equation|matrix|log|一手|原始|专家|方程|日志|工具)",
            re.I,
        ),
        "required_modes": ("full",),
    },
    "reframe_analogy_boundary": {
        "label": "Cross-field vocabulary & analogy failure boundary",
        "pattern": re.compile(
            r"(analog|break|terminolog|vocabulary|borrow|类比|失效|边界|术语|邻近领域|借词)",
            re.I,
        ),
        "required_modes": ("full",),
    },
}

TEMPLATE_FULL = """# Reframed Analysis

## 1. Anti-Sycophancy & Premise Audit
- Hard constraints preserved: ...
- Merged / Dropped / Challenged from user prompt (A/B): ...

## 2. MECE Dimension Taxonomy
1. Dimension 1 ...
2. Dimension 2 ...

## 3. Sharpen (Deeper, Not Bigger)
- Missed specialist angle: ...
- Rawest primary artifact: ...
- Concrete methods/tools: ...
- Independent external judge: ...

## 4. Reframe (Verified Terms & Cross-Field Analogy Boundaries)
- Key verified terms: ...
- Neighboring field analogy + where the analogy breaks: ...
- Restated problem statement: ...
"""


def evaluate_text(text: str, mode: str) -> dict:
    """Evaluate markdown text against light or full reframe sections."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    results = {}
    missing = []
    for key, spec in SECTION_CHECKS.items():
        needed = mode in spec["required_modes"]
        hit = bool(spec["pattern"].search(text))
        results[key] = {"required": needed, "present": hit, "label": spec["label"]}
        if needed and not hit:
            missing.append(key)
    numbered_items = sum(1 for ln in lines if re.match(r"^(?:[-*]|\d+\.)\s+", ln))
    return {
        "ok": len(missing) == 0 and numbered_items >= 3,
        "mode": mode,
        "lineCount": len(lines),
        "structuredItems": numbered_items,
        "missing": missing,
        "checks": results,
    }


_FULL_PAT = re.compile(
    r"(/byte-reframe|reframe|立项|新版本|新课题|研讨|开会|seminar|pivot|换向|停滞|stall|brainstorm|architecture|从零|路线选择|拍板)",
    re.I,
)
_LIGHT_PAT = re.compile(
    r"(排查|瓶颈|失格|诊断|分析|重构|design|review|plan|debug|refactor|bottleneck|incident|perf|strategy|product|brief|委托|审计|选型|抉择)",
    re.I,
)
_SKIP_PAT = re.compile(
    r"(typo|错别字|单事实|lookup|check-only|lint|format|replay|复算|已锁定|batch run|跑批)",
    re.I,
)
_AUTONOMOUS_PAT = re.compile(
    r"(选择|抉择|拍板|开会|研讨|对比|选型|排程|priorit|choose|decide|trade-?off|seminar)",
    re.I,
)
_DESIGN_PAT = re.compile(
    r"(优化|架构|协作|接口|设计|调度|重构|refactor|architecture|interface|workflow|dispatch|skill)",
    re.I,
)


def recommend_tier(
    task: str = "",
    project: Path | None = None,
    context: str = "auto",
) -> dict:
    """Zero-token rule engine recommending skip|light|full reframe and autonomous decision handling."""
    reasons: list[str] = []
    tier = "light"

    policy_enabled = True
    stall_detected = False
    open_seminars = 0
    if project is not None:
        prog_path = project / ".byte-os" / "program.json"
        if prog_path.is_file():
            try:
                prog = json.loads(prog_path.read_text(encoding="utf-8"))
                rp = prog.get("reframePolicy")
                if isinstance(rp, dict) and rp.get("enabled") is False:
                    policy_enabled = False
                if isinstance(rp, dict) and rp.get("enabled"):
                    reasons.append("project_reframe_policy_enabled")
            except Exception:
                pass
        st_path = project / ".byte-os" / "evolve-state.json"
        if st_path.is_file():
            try:
                st = json.loads(st_path.read_text(encoding="utf-8"))
                sig = st.get("reframeSignal") or {}
                if sig.get("recommendedTier") == "full" or int(st.get("seminarTriggersCount") or 0) > 0:
                    stall_detected = True
                    reasons.append("evolve_signal_recommends_full")
            except Exception:
                pass
        sem_idx = project / ".byte-os" / "seminars" / "index.json"
        if sem_idx.is_file():
            try:
                idx = json.loads(sem_idx.read_text(encoding="utf-8"))
                open_seminars = sum(1 for r in (idx.get("rooms") or []) if not r.get("closed"))
            except Exception:
                pass

    ctx = (context or "auto").strip().lower()
    if not policy_enabled and ctx == "auto":
        tier = "skip"
        reasons.append("project_reframe_policy_disabled")
    elif ctx in ("seminar", "stall", "pivot"):
        tier = "full"
        reasons.append(f"context:{ctx}")
    elif ctx == "mechanical":
        tier = "skip"
        reasons.append("context:mechanical")
    else:
        text = (task or "").strip()
        if stall_detected and not _SKIP_PAT.search(text):
            tier = "full"
        elif _FULL_PAT.search(text):
            tier = "full"
            reasons.append("task_matches_full_trigger")
        elif _SKIP_PAT.search(text) and not _LIGHT_PAT.search(text):
            tier = "skip"
            reasons.append("task_matches_skip_trigger")
        elif _LIGHT_PAT.search(text):
            tier = "light"
            reasons.append("task_matches_light_trigger")
        elif text:
            tier = "light"
            reasons.append("default_light_for_unclassified_task")
        else:
            tier = "skip"
            reasons.append("empty_task_skip")

    steps_map = {
        "skip": [],
        "light": ["premise_audit", "mece_dimensions", "external_judge"],
        "full": [
            "premise_audit",
            "mece_dimensions",
            "sharpen_4_questions",
            "verified_vocabulary_and_analogy_boundaries",
        ],
    }
    autonomous = bool(_AUTONOMOUS_PAT.search(task or "") or ctx == "seminar" or open_seminars > 0 or tier == "full")
    anti_band_aid = bool(tier != "skip" and _DESIGN_PAT.search(task or ""))
    elevation = (
        ["whole_system", "long_horizon", "generalize_before_specialize", "tactical_execution"]
        if tier != "skip"
        else []
    )
    return {
        "ok": True,
        "tier": tier,
        "reasons": reasons or [f"resolved:{tier}"],
        "requiredSteps": steps_map[tier],
        "elevationOrder": elevation,
        "antiBandAidCheck": anti_band_aid,
        "autonomousDecisionRecommended": autonomous,
        "openSeminars": open_seminars,
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for reframe_check."""
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check-file", type=Path, help="Markdown file to validate")
    group.add_argument("--stdin", action="store_true", help="Read markdown content from stdin")
    group.add_argument("--template", action="store_true", help="Print full reframe markdown template")
    group.add_argument("--recommend", action="store_true", help="Recommend skip|light|full tier from task/project signals")
    parser.add_argument("--mode", choices=("light", "full"), default="full")
    parser.add_argument("--task", default="", help="Task text for --recommend")
    parser.add_argument("--project", type=Path, default=None, help="Optional project root for --recommend")
    parser.add_argument(
        "--context",
        choices=("auto", "general", "seminar", "stall", "pivot", "mechanical"),
        default="auto",
        help="Execution context for --recommend",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    if args.template:
        print(TEMPLATE_FULL)
        return 0

    if args.recommend:
        rec = recommend_tier(task=args.task, project=args.project, context=args.context)
        if args.json:
            print(json.dumps(rec, ensure_ascii=False, indent=2))
        else:
            print(f"tier={rec['tier']} autonomous={rec['autonomousDecisionRecommended']} reasons={rec['reasons']}")
        return 0

    content = sys.stdin.read() if args.stdin else args.check_file.read_text(encoding="utf-8")
    report = evaluate_text(content, args.mode)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(f"[{status}] mode={args.mode} items={report['structuredItems']} missing={report['missing']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
