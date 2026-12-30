# Delegation within a task

Choose how to solve the problem. Work directly or delegate through the host’s
native tools, such as `spawn_agent` or `invoke_subagent`. Decide how much
reasoning to invest, whom to involve, what can run together and whether further
delegation or review would improve the result. Revisit those choices as evidence changes.

Give each contributor the context and authority its work needs. Within the
user’s scope and host permissions, that can include analysis, implementation
and testing. Coordinate shared edits and resources. The owning session checks
the result against the goal, resolves conflicting evidence and reports gaps.

## Heterogeneous Dual-Engine Collaboration

When a project spans divergent exploration and rigorous falsification across
different model families, route by comparative strength rather than forcing every
agent into one uniform mold:

- **Divergent & Synthesis Engine (e.g., Gemini):** Own broad framing, cross-field
  hypotheses, aligning evaluation setups with mainstream benchmarks while designing
  novel holdout/orthogonal stress protocols where conventional splits fail, and
  drafting cohesive manuscripts.
- **Rigorous Verification & Execution Engine (e.g., GPT / Codex):** Own step-by-step
  mathematical checks, boundary counterexamples, high-tier GPU/Colab execution,
  and append a concise 3-line divergent feedback hook at key event ends so new
  discoveries feed right back into framing.
- **Independent Paper Review:** Keep structural decisions and code-free first-read
  manuscript audits separated from hypothesis generation and execution.
- **Arena, Interrogate & Zero-Waste Closure:** For high-stakes designs, fan out
  parallel candidates across model families, cross-judge by sanitized label, and
  graft the strongest loser fragments into one base. For code/design audits, keep
  only adversarial findings proven by an actual run (`interrogate`). Track every
  editor score, counterexample, and peer suggestion in `.byte-os/decisions.tsv`
  (`byte-workflow/scripts/decision_log.py`) and close each item as `adopted`,
  `deferred_slow_track`, or `rejected_with_reason` with evidence pointers so no
  chat output is ever wasted. See `byte-bridge/references/arena-and-interrogate.md`.
