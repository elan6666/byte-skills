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


def recommend_tier(
    task: str = "",
    project: Path | None = None,
    context: str = "auto",
    mode: str | None = None,
    methods: tuple[str, ...] = (),
) -> dict:
    """Expose choices to the host. Legacy task text is never parsed, logged or echoed."""
    del task
    policy = {}
    if project is not None:
        try:
            policy = json.loads((project / ".byte-os/program.json").read_text()).get("reframePolicy") or {}
        except (OSError, ValueError, AttributeError):
            pass
    disabled = isinstance(policy, dict) and policy.get("enabled") is False
    tier = "skip" if disabled else (mode or "adaptive")
    feedback = {}
    if project is not None and tier != "skip" and (project / ".byte-os/learning.json").is_file():
        scripts = Path(__file__).resolve().parents[2] / "byte-evolve/scripts"
        if (scripts / "learning.py").is_file():
            try:
                if str(scripts) not in sys.path:
                    sys.path.insert(0, str(scripts))
                import learning
                feedback = learning.summary(project)
            except (ImportError, OSError, AttributeError):
                feedback = {"enabled": False}
    steps = [key for key, spec in SECTION_CHECKS.items() if tier in spec["required_modes"]]
    return {
        "ok": True,
        "tier": tier,
        "decisionOwner": "project" if disabled else "explicit" if mode else "model",
        "context": context,
        "methods": [] if tier == "skip" else list(dict.fromkeys(methods)),
        "requiredSteps": steps,
        "reasons": ["project_disabled" if disabled else "explicit_format" if mode else "use_task_context"],
        "elevationOrder": [],
        "antiBandAidCheck": None,
        "autonomousDecisionRecommended": None,
        "guide": "references/unanchored-reframe.md",
        **({"learning": feedback} if feedback else {}),
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for reframe_check."""
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check-file", type=Path, help="Markdown file to validate")
    group.add_argument("--stdin", action="store_true", help="Read markdown content from stdin")
    group.add_argument("--template", action="store_true", help="Print full reframe markdown template")
    group.add_argument("--recommend", action="store_true", help="Show method selection context. The host model decides.")
    parser.add_argument("--mode", choices=("light", "full", "skip"), help="Explicit format only")
    parser.add_argument("--method", action="append", default=[], help="Optional method label, repeatable")
    parser.add_argument("--task", default="", help="Legacy compatibility argument. Ignored.")
    parser.add_argument("--project", type=Path, default=None, help="Optional project root for --recommend")
    parser.add_argument(
        "--context",
        choices=("auto", "general", "seminar", "stall", "pivot", "mechanical"),
        default="auto",
        help="Execution context for --recommend",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    if not args.recommend and (args.method or args.mode == "skip"):
        parser.error("--method and --mode skip require --recommend")
    if args.template:
        print(TEMPLATE_FULL)
        return 0

    if args.recommend:
        rec = recommend_tier(task=args.task, project=args.project, context=args.context,
                             mode=args.mode, methods=tuple(args.method))
        if args.json:
            print(json.dumps(rec, ensure_ascii=False, indent=2))
        else:
            print(f"tier={rec['tier']} owner={rec['decisionOwner']} methods={rec['methods']}")
        return 0

    content = sys.stdin.read() if args.stdin else args.check_file.read_text(encoding="utf-8")
    report = evaluate_text(content, args.mode or 'full')
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(f"[{status}] mode={report['mode']} items={report['structuredItems']} missing={report['missing']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
