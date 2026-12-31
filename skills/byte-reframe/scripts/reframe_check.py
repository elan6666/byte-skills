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


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for reframe_check."""
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check-file", type=Path, help="Markdown file to validate")
    group.add_argument("--stdin", action="store_true", help="Read markdown content from stdin")
    group.add_argument("--template", action="store_true", help="Print full reframe markdown template")
    parser.add_argument("--mode", choices=("light", "full"), default="full")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    if args.template:
        print(TEMPLATE_FULL)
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
