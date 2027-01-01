# Choosing methods from the task

The active model chooses a useful approach for this particular goal. Consider what success would look like, what is uncertain, what evidence is available and the consequences of being wrong. Prefer direct execution when the path is clear. Mix, invent or discard methods when that improves the outcome. There is no mandatory order, quota, checklist, or separate model call.

User examples can be clues. Preserve explicit instructions, hard constraints, permissions, safety, confidentiality and frozen protocols. Decide ordinary technical choices autonomously within those bounds. Do not initiate a meeting, start a job or modify state just because a method is available.

## Optional approaches

- **Premise audit and first principles.** Ask which premise, if false, would invalidate the proposed fix. Separate assumptions from constraints. Ground the decision in primary evidence.
- **Alternatives and decomposition.** Compare plausible causes or options on equal terms. When helpful, use MECE to find gaps and overlaps. Include doing less or changing the objective only if authorized.
- **Counterexample, counterfactual and inversion.** Hold competing explanations fixed where possible. Identify a case that distinguishes the answers and check what would falsify the preferred one.
- **System impact and time horizon.** Trace upstream inputs, downstream consumers, feedback, delayed costs and reversibility. For reusable fixes apply Upstream-First at the narrowest maintained owner. Check an unaffected consumer.
- **Perspective and analogy.** Consider the reader, operator or specialist. Borrow an approach from another field when the mechanism matches. Check where the analogy breaks.
- **Evidence and action.** Use the primary artifact, a comparable baseline, a cheap experiment or independent verification when it will settle a decision. State any material evidence gap. Stop when more work has little value or goes outside scope.

## Same words, different work

“Make this faster” may mean reducing a wait the user sees. Time the complete path and verify identical results. If the wait is mostly queueing, measure contention before changing a model. If the phrase occurs inside a sentence to translate, translate the sentence. A short report of missing transactions can warrant reconciling totals and checking retries even when the user never says “debug”.

For explanations and interfaces, introduce unfamiliar objects by function before relying on names, preserve exact identifiers when needed, and check independent entry points in isolation. See `byte-reframe/references/reader-context.md`.

## Learning from outcomes

Use the relevant project's prior observations as fallible evidence. Match by the type of decision, constraints and measurement. A shared noun is insufficient. Compare the current result against the alternative, including cost and unintended effects. If new evidence contradicts a pattern, change the approach and test the check that missed the problem. Keep the whole combination together until a comparison isolates a component. See `byte-evolve/references/learning.md`. Do not save prompts or private reasoning.

## Project integration

The `byte-reframe:adaptive` hook makes the approach available for team composition, analysis, seminar openings and handoff. The host chooses the method. Explicit `light` and `full` formats remain available. The `post_task` hook offers `byte-evolve:learn`. Existing project requirements and opt-outs still apply. `skill_hooks.py` and `program.mjs` combine defaults, local `hooks:` declarations and `program.json#skillHooks` overlays. Registry entries and historical signals supply context only.
