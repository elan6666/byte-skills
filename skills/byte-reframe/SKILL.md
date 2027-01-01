---
name: byte-reframe
description: Help the current model test assumptions, generate alternatives and find decisive evidence when that would improve the user's outcome.
---

# Byte Reframe

Use the actual situation to judge which approaches could change the outcome. Select, combine, invent or drop methods as evidence changes. A direct answer is often enough. No slash command, keyword, tier or checklist is required. Preserve hard user and project constraints.

[Methods and examples](references/unanchored-reframe.md) cover premise checks, first principles, alternatives, independent evidence, system impact and cross-domain transfer. [Prompt patterns](references/prompt-patterns.md) offer optional starting points. For work others will read, consider [reader context](references/reader-context.md). Report relevant conclusions, evidence and limits, without internal deliberations.

On matching work, consider prior outcomes of the whole combination. Compare the result against a credible alternative and check regressions. Fix the method or retire it within scope. See [task learning](../byte-evolve/references/learning.md).

## Optional tools

- `python3 -B "$HOME/.agents/skills/byte-reframe/scripts/reframe_check.py" --recommend --project . --json` returns the selection policy and available local comparison summaries. It ignores legacy task text. The host can pass repeatable `--method NAME` labels. Any custom label is allowed.
- `--mode light` or `--mode full` selects a report format only when requested. `--check-file REPORT --mode full` scans an existing report for section cues. This cannot judge quality or trigger a method.
- `scripts/skill_hooks.py` exposes project skills and opt-outs. An available method is never permission for external actions.
