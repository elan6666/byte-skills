Only for actionable work in an enabled Workbench, reuse or establish
[entry registration](../byte-do/SKILL.md#activate-the-project-at-entry).
Skip registration for read-only requests.

# Byte Review

Review the actual artifact and evidence. Choose review dimensions based on what
could realistically make the result wrong, harmful, confusing, or incomplete.

For research, test the strongest competing explanation against the evidence.
Choose [how to check it](references/multi-agent-thinking.md). Respect the
project’s independent sign-off for promotion or publication. Exploratory work
can proceed under the existing data and resource boundaries. Where applicable,
check comparability against the [shared evaluation](references/frozen-eval-harness.md).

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

## Blast Radius & Execution-Proven Review

For a small diff you do not fully trust, identify the **one fact the change is
safe because of** and check where grep stops (wire formats, JSON schemas, DB
columns, downstream scripts, teardown order). Rate how sure you are on the
5-step proof ladder:

1. Asserted in prose (insufficient).
2. Pointed at a real `file:line`.
3. Traced the failure path step by step.
4. Executed real code (script or test that fails loudly if the assumption breaks).
5. Reproduced in the running app.

For adversarial reviews (`interrogate`), keep only findings proven by an actual
command and observed failing output; drop unexecuted speculation and style
preferences.

## Vendored pstack references

See [interrogate](../pstack/skills/interrogate/SKILL.pstack.md) for execution-proven adversarial passes and [arena](../pstack/skills/arena/SKILL.pstack.md) when comparing competing designs side by side.

## Source And Updates

Canonical repository: [elan6666/byte-skills](https://github.com/elan6666/byte-skills). Use its current `main` branch when checking for or installing updates.
