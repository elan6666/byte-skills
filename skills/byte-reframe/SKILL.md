---
name: byte-reframe
description: Unanchored problem reframing, anti-sycophancy premise checks, MECE dimension expansion, task sharpening, and verified cross-field terminology mapping.
---

# Byte Reframe · Unanchored Reframing & Sharpen

Standalone entry for `/byte-reframe` and the cross-domain pre-flight engine linked across `byte-do`, `byte-bridge` seminars, `byte-workflow` watchers/logs, and `byte-evolve` stall & dead-link audits. Break anchoring bias on user-supplied categories (`A`, `B`), challenge flawed premises, expand into a MECE taxonomy, sharpen deeper rather than bigger, and settle authorized choices autonomously.

When a result exposes a hidden assumption or a better approach, trace which upstream rule, downstream users and checks should change. Test a boundary case before promoting it. Revisit the check itself if the issue returns. See [task learning](../byte-evolve/references/learning.md).

## 1. Cross-Scenario Depth Tiers & Autonomous Decision Rule

Follow [unanchored-reframe](references/unanchored-reframe.md) across any domain (research, software architecture, product, operations/strategy, debugging):

| Tier | Auto-Trigger | Required Steps |
| --- | --- | --- |
| **Full** | New launch, seminar opening, pivot, `>= 2` governance-only rounds without new empirical/build evidence, `/byte-reframe` | 1. Premise Audit · 2. MECE Delta · 3. Sharpen 4 Questions · 4. Verified Terms & Analogy Failure Boundaries |
| **Light** | Complex diagnosis, bottleneck audit, pre-handoff major spec/brief, peer review | 1. Premise Audit · 2. MECE Dimensions · 3. Independent External Judge |
| **Skip** | Single-fact lookup, mechanical typo/lint fix, locked batch run | Execute directly without ceremony |

- **Autonomous Decisions**: Within existing authorization boundaries, converge via cheap prototypes or a 1-round `seminar_ctl.py` session and record via `decision_log.py --reframe <tier> --decided-by autonomous|seminar` instead of blocking on user confirmation.

For explanations, reports, interfaces and handoffs, check [reader context](references/reader-context.md). Read forward without relying on facts introduced later.

## 2. Verification & Linkage CLI

| Need | Reference / Script |
| --- | --- |
| Auto-recommend tier (`skip`/`light`/`full`) | `python3 -B "$HOME/.agents/skills/byte-reframe/scripts/reframe_check.py" --recommend --project . --task "<task>" --json` |
| Deep reframing patterns | [prompt-patterns](references/prompt-patterns.md) |
| Completeness self-check | `python3 -B "$HOME/.agents/skills/byte-reframe/scripts/reframe_check.py" --check-file <report.md> --mode full` |

- Repo checkout path when not globally installed: `skills/byte-reframe/scripts/reframe_check.py`.
- Keep all external citations strictly verified from opened files or pages (`unslop`: no filler, no ungrounded claims).
