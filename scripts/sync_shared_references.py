#!/usr/bin/env python3
"""Bundle canonical shared references into independently installed Byte skills."""

import argparse
import shutil
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CANONICAL = ROOT / "shared" / "evidence-contract.md"
THINKING_CANONICAL = ROOT / "shared" / "multi-agent-thinking.md"
HARNESS_CANONICAL = ROOT / "shared" / "frozen-eval-harness.md"
CONSUMERS = (
    "byte-auto",
    "byte-build",
    "byte-do",
    "byte-plan",
    "byte-relay",
    "byte-research",
    "byte-review",
    "byte-status",
)
THINKING_CONSUMERS = (
    "byte-brainstorm",
    "byte-discuss",
    "byte-do",
    "byte-plan",
    "byte-research",
    "byte-review",
    "byte-team",
)
HARNESS_CONSUMERS = (
    "byte-build",
    "byte-do",
    "byte-plan",
    "byte-research",
    "byte-review",
)


LONG_CONSUMERS = (
    "byte-auto", "byte-build", "byte-do", "byte-plan", "byte-research",
    "byte-status", "byte-relay", "byte-design-supervise", "byte-workflow",
)


def copies():
    yield (ROOT / "packages/byte-bridge/skills/sessionbridge-do/references/bridge-only.md",
           ROOT / "skills/byte-bridge/references/bridge-only.md")
    for skill in CONSUMERS:
        yield CANONICAL, ROOT / "skills" / skill / "references" / CANONICAL.name
    for skill in THINKING_CONSUMERS:
        yield THINKING_CANONICAL, ROOT / "skills" / skill / "references" / THINKING_CANONICAL.name
    for skill in HARNESS_CONSUMERS:
        yield HARNESS_CANONICAL, ROOT / "skills" / skill / "references" / HARNESS_CANONICAL.name
    source = ROOT / "skills" / "byte-auto"
    for skill in LONG_CONSUMERS:
        if skill != "byte-auto":
            for relative in ("references/long-running-work.md", "scripts/continuation_check.py",
                             "scripts/continuation_route.py"):
                yield source / relative, ROOT / "skills" / skill / relative


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="report drift without modifying bundled copies",
    )
    args = parser.parse_args()
    drift = []
    for source, destination in copies():
        expected = source.read_bytes()
        if destination.exists() and destination.read_bytes() == expected:
            continue
        drift.append(destination)
        if not args.check:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
            print(f"synced {destination.relative_to(ROOT)}")
    if args.check and drift:
        for destination in drift:
            print(f"out of sync: {destination.relative_to(ROOT)}", file=sys.stderr)
        return 1
    if args.check:
        print("shared references and continuation helpers synchronized")
    return 0


if __name__ == "__main__":
    sys.exit(main())
