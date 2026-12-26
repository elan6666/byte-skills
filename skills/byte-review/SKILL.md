---
name: byte-review
description: "Review a Byte project, plan, or deliverable for material issues and readiness."
---

Only for actionable work in an enabled Workbench, reuse or establish
[entry registration](../byte-do/SKILL.md#activate-the-project-at-entry).
Skip registration for read-only requests.

# Byte Review

Review the actual artifact and evidence. Choose review dimensions based on what
could realistically make the result wrong, harmful, confusing, or incomplete.

For research, apply **tiered review** (do not gate routine Tier-1 exploration, ablations, or baseline runs on pre-run reviewer approval): focus independent review at Tier-2 checkpoints when empirical evidence could change a claim, promotion, freeze, or paper direction. Check the strongest competing explanation and what the observations can distinguish. For major Tier-2 reviews, top-venue gates, or complex full-system audits, adaptively fan out 3–10 independent read-only native subagents (up to 10 per session: math/counterexamples, code/leakage, prior-art novelty, stats/denominators, baselines/budget, etc.) per [multi-agent deep thinking](references/multi-agent-thinking.md), then adjudicate as a single reviewer. Prefer Tier-2 submissions built on the project's [frozen eval harness](references/frozen-eval-harness.md) with a prior-art card and peer red-team pass attached. Routine experiments stay directly with their researcher under hard data-isolation and resource-release guards.

## Method

- First check requirement coverage. Compare the user's request and acceptance
  criteria against the actual result. Identify omissions, changes outside the
  agreed scope, and claims that lack evidence.
- Then check implementation quality. Use the diff and relevant evidence to
  inspect correctness, compatibility, edge cases, and maintainability in
  proportion to the change. Seek an independent pass when scope and
  authorization support it and the impact warrants the extra review, such as a
  release, a compatibility-sensitive change, or cross-module behavior.
- Check relevant active lessons for repeated mistakes.
- Inspect relevant code, files, runtime behavior, tests, or sources.
- Prioritize concrete findings by impact and confidence.
- Distinguish confirmed defects from risks, preferences, and missing evidence.
- Recommend changes that materially improve the outcome.

Use the shared [evidence contract](references/evidence-contract.md). Re-check
reviewer or agent claims against the actual artifact before accepting them.
Classify important feedback as a confirmed defect, risk, preference, or missing
evidence; record a short ruling only when a later owner needs the decision.

Possible lenses include product fit, UX, correctness, architecture,
maintainability, security, privacy, performance, testing, market evidence, and
delivery readiness. Do not simulate a meeting or force every role to comment.

For code review, lead with actionable findings tied to precise locations. For a
product review, lead with the decision or highest-impact gap. If there are no
material findings, say so and note meaningful verification limits.

Write a review artifact only when it will be tracked or used for later iteration.
Do not require a verdict schema, a fixed number of findings, or a Byte OS state
transition.

For authorized project learning, record a confirmed reusable mistake in
`.byte-os/LESSONS.md` with the evidence and a prevention rule. Keep
read-only reviews free of writes.


For assigned roles and handoffs, follow the [shared collaboration contract](../byte-plan/references/agent-collaboration.md).

## Source And Updates

Canonical repository: [elan6666/byte-skills](https://github.com/elan6666/byte-skills). Use its current `main` branch when checking for or installing updates.
