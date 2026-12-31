Only for actionable work in an enabled Workbench, reuse or establish
[entry registration](../byte-do/SKILL.md#activate-the-project-at-entry).
Skip registration for read-only requests.

# Byte Research

Before running automatic investigation or fixing an evaluation setup, apply [unanchored-reframe.md](../unanchored-reframe.md): audit the premise against the rawest primary materials (`Sharpen`), break anchoring on the initial categories (`A`, `B`), expand missing MECE confounders/dimensions, and map verified cross-field terminology (`Reframe`).

Start with the decision or prediction at stake. Choose the methods, order and depth of investigation. Reuse evidence and follow leads across fields. When a proxy improves, check whether the intended outcome improves too. Reconsider a hypothesis when a simpler explanation fits.

For exploration, look for an observation that separates the live explanations.
Change course, combine ideas or stop an unpromising line as evidence warrants.
Keep material findings and failures together in the existing project record.
For confirmation, fix the claim and evaluation before examining held-out results.
Respect existing exposure history.

Choose the research method, sequence, effort and [collaboration](references/multi-agent-thinking.md)
that best answer the question. Adapt when evidence changes. An exploratory run
does not need a milestone review. For promotion or publication, apply the
project’s evaluation and independent sign-off requirements.

Use primary sources for changing facts. Separate observations from inferences
and cite evidence where it supports a claim. Reuse the project’s
[evaluation harness](references/frozen-eval-harness.md) when applicable.
Keep [evidence](references/evidence-contract.md) with the result, including
contrary findings. For a shared project, update its existing handoff at milestones.

Respect the current scope, data boundaries and compute budget. A research
question alone grants no authority to launch an experiment. Within an
authorized project, use the findings to choose the next useful action.
## Benchmark Checklist & Attack the Premise

Before reporting or acting on a measured number (speedup, regression, throughput,
or model metric), verify:

1. **Limiter**: name what bounds the number (profile outside the timed run).
2. **Tuning parity**: ensure every arm runs realistic production flags/settings.
3. **Physical/arithmetic limits**: check numbers against bandwidth, cores, or bounds.
4. **Error counts**: confirm outputs are correct and non-erroring, not fast rejects.
5. **Repeatability**: run >= 5 alternating trials (A, B, A, B) and report median + range.
6. **End-to-end relevance**: pair micro numbers with their share of the real path.
7. **Work actually happened**: rule out lazy evaluation, caches, no-ops, or timeouts.

**Attack the premise**: when two or more fixes sharing the same assumption fail
the same gate, stop patching. Write the premise down explicitly and run a direct
test on that premise before writing a third fix.

For assigned roles or supervised work, preserve the
[handoff](../byte-plan/references/agent-collaboration.md) and
[return path](references/long-running-work.md).

## Vendored pstack references

Consult [explain-the-number](../pstack/skills/principle-explain-the-number/SKILL.pstack.md), [benchmark-checklist](../pstack/skills/benchmark-checklist/SKILL.pstack.md), [attack-the-premise](../pstack/skills/principle-attack-the-premise/SKILL.pstack.md), and [hillclimb](../pstack/skills/poteto-mode/playbooks/hillclimb.md) for metric audits, repeated failures on one assumption, or single-metric iteration loops.
