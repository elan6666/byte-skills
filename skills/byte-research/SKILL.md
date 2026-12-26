---
name: byte-research
description: "Investigate evidence for a Byte project decision or an assigned research question under its evaluation protocol."
---

Only for actionable work in an enabled Workbench, reuse or establish
[entry registration](../byte-do/SKILL.md#activate-the-project-at-entry).
Skip registration for read-only requests.

# Byte Research

Start with the decision or prediction at stake. Choose the methods, order
and depth of investigation. Reuse evidence and follow leads across fields.
When a proxy improves, check whether the intended outcome improves too.
Reconsider a hypothesis when a simpler explanation fits.

For exploration, look for an observation that separates the live explanations.
Change course, combine ideas or stop an unpromising line as evidence warrants.
Keep material findings and failures together in the existing project record.
For confirmation, fix the claim and evaluation before examining held-out results.
Respect existing exposure history.

Use a **two-tier execution and gate policy** so research velocity stays high:
- **Tier-1 (Fast Exploration, Ablations & Baseline Runs)**: Do NOT require independent reviewer pre-approval, 15-minute peer red-team passes, or repeated offline wrapper loops before running real GPU/Colab experiments. Only enforce the hard safety invariants: zero touch to sealed holdout/blind splits, active resource lease / reserved-device protection, honest metrics, and immediate GPU/VM release upon completion.
- **Tier-2 (Milestone Promotion, Freeze & Submission)**: Run full `audit-event`, `frozen_harness.py` checks, same-day prior-art card (`scripts/prior_art_card.py`), peer red-team where a peer exists, and independent reviewer sign-off on real empirical outcomes.

Use current primary sources for changing facts. Distinguish observations,
inferences and remaining uncertainty. Cite evidence where it supports a claim.
Use the [evidence reference](references/evidence-contract.md) when verification
or handoff needs it. For high-difficulty hypotheses, counterexample hunting, or
branch pivots, adaptively invoke 3–10 orthogonal native subagents (up to 10 per
session) per [multi-agent deep thinking](references/multi-agent-thinking.md)
rather than relying on a single linear thought pass. Do not rewrite custody or
scoring wrappers per experiment—plug thin model adapters into one audited
[frozen eval harness](references/frozen-eval-harness.md) (`scripts/frozen_harness.py`),
attach a validated same-day prior-art card (`scripts/prior_art_card.py`), and
run a 15-minute peer red-team check at Tier-2 milestone/submission gates when a peer exists.
Reuse existing outputs instead of
duplicating records. Sync `<lane>/current.md` on every milestone delivery, and
emit `SEMINAR_REQUEST: <topic>` (or run `byte-discuss/scripts/seminar_ctl.py`)
whenever a major pivot, repeated HOLD, or cross-track decision arises.

Respect the current scope, data boundaries and compute budget. A research
question alone grants no authority to launch an experiment. Within an
authorized project, use the findings to choose the next useful action.
For assigned roles or supervised work, preserve the
[handoff](../byte-plan/references/agent-collaboration.md) and
[return path](references/long-running-work.md).
