---
name: byte-evolve
description: "Audit or improve reusable Byte guidance, roles or skills from verified project evidence."
---

Only for actionable work in an enabled Workbench, reuse or establish
[entry registration](../byte-do/SKILL.md#activate-the-project-at-entry).

# Byte Evolve

Start with the task evidence and the current source instructions. When asked
to audit, prioritize improvements by impact, recurrence, and the strength of
the evidence. Explain which change is supported and how to check it. Apply
the authorized fixes and verify their effect. Keep remaining ideas attached
to the work that exposed them.

## Keep the model free to choose the method

Start with a demonstrated gap in the current host. Prefer removing an
obsolete rule to adding another instruction. Keep project constraints,
domain knowledge, permissions, durable ownership and verifiable acceptance.
Leave reasoning, tool choice, decomposition and iteration to the agent
unless the user or a real dependency fixes them.

When the host gains a capability, compare the original failure case with
and without Byte. Retire the workaround if both meet the same requirements.
Keep fallbacks conditional and isolated. Use a script for an invariant that
can be checked mechanically. Avoid new mandatory preflights, quotas or logs.

Preserve existing role assignments and pinned briefs. Apply changes to
future work unless the owner explicitly revises an active assignment.

## Remember what matters

Use `.byte-os/USER.md` for user-confirmed working preferences shared in this
project, such as delivery style or the evidence they expect before a claim.
Respect explicit future preferences and discard instructions specific to one
task. For an inferred preference, require corroboration and keep it tentative
until confirmed. Replace contradicted entries with the latest sourced
correction.

Use `.byte-os/agents/<role-id>/MEMORY.md` for that role's local facts, reliable
shortcuts, observed pitfalls, and source references. Keep both notes small and
editable. Keep credentials, raw transcripts, and unrelated personal details
out. Share a role lesson with other roles when its scope and evidence justify
promoting it into project guidance or a reusable skill.

## Audit prose, sink rules, and ablate

Run periodic hygiene when starting a major phase, after upstream updates, or
when instruction docs feel noisy (skip for routine single-step tasks):

```bash
python3 "$HOME/.agents/skills/byte-evolve/scripts/audit_docs.py" hygiene --project . --check-update --verify-controls
```

When shrinking or auditing any project's agent-facing prose:
1. **Inventory**: `audit_docs.py inventory --project . --out .byte-os/doc-audit-inventory.json`.
2. **Sink & enforce**: move mechanically checkable rules into `.byte-os/rules.json` (with `positive_control` / `negative_control` to prevent vacuously true checks), then run `check-rules --verify-controls` and delete the replaced prose.
3. **Prune stale docs**: inspect `stale-docs`, then run `archive-stale --apply` to reversibly move unreferenced history docs into `.byte-os/archive/docs/` (never delete active role docs).
4. **Ablate before keeping prose**: run `ablation-init` / `ablation-score` (A full / B domain-only / C minimal, blinded with preregistered threshold) before keeping bulky rules.
5. **Lock experiment gates**: put preregistered metrics, `parityGroups` (equal train counts), `requiredPaths` (counterexamples), and `positiveControls` in `.byte-os/gate-locks/<id>.lock.json`, then run `gate_lock.py verify --lock ... --receipt ...` before review to block metric drift and unfair comparisons.
6. **Periodic self-evolution & sync**: run `self_evolve.py pulse --project . --check-update` every 7 days or at phase boundaries (throttled via `.byte-os/evolve-state.json`, offline-safe); `update_check.py apply` fast-forwards clean checkouts and reinstalls.
7. **Fast Path event router**: run `fast_router.py scan --project . --json` (optional `.byte-os/routes.json`) to filter unhandled events with 0 LLM tokens — P0 gate/rule failures route directly back to the owning worker (`return_to_worker`), milestones/failure streaks escalate to `.byte-os/attention.json` (`escalate_human`, optionally suggesting a room), and clean items clear for slow-path review (`ready_for_slow_path`). Acknowledge with `fast_router.py ack --project . --id <id>`.
8. **Checkpoint & Watchdog**: long jobs persist state via `watchdog.py checkpoint-save --project . --task-id <id> --owner <owner> --stage <stage> --status <running|paused|done|failed>`; run `watchdog.py check --project . --write-attention --json` to flag overtime leases, low balance floors, reserved-resource violations, and stale/failed checkpoints.
9. **Per-harness Quota Guard**: configure custom pause floors with `quota_guard.py configure --project . --enable --set codex=20 --set antigravity=50`; report observed remaining percentages via `quota_guard.py report --project . --harness <name> --remaining <pct>` (auto-pauses `.byte-os/program.json` on breach and safely resumes only when guard-paused). Supports live local probe (`quota_guard.py probe --project . --harness codex --apply`) and targeted session handover (`--action pause_harness_and_failover` + `set-failover-route --from-lane ... --to-lane ... --to-session ...`) to automatically pause an exhausted harness's lanes and route its tasks/rules to designated backup sessions without halting the whole project.

See [prose ablation, rules schema, and precision vocabulary](references/prose-ablation-and-invariants.md) only when configuring rules, running A/B/C ablations, or tightening engineering prompts.

Consult the relevant preference or role note when it affects the decision.
Search the project's existing [recall records](../byte-status/references/project-recall.md)
or authorized native history when a prior decision is material. Use current
observations to check stale or disputed memories.

## Improve the source when evidence justifies it

Improve instructions only within the authorized scope. A user correction, repeated failure, misleading rule,
or check that caught an important problem can justify a change. Link the
original task and evidence. Use the existing `.byte-os/LESSONS.md` entry or
handback when a different owner controls the fix. Ordinary exploration and
one-off friction need no new record. Keep working toward the deliverable.

Put the improvement at the smallest source that owns the behavior:

- Role responsibilities, deliverables, and handoffs belong in the maintained
  `agent.md` or bound role document.
- Project-wide agreements belong in `AGENTS.md`. A reusable project technique
  or verification procedure belongs in the project-owned skill.
- A broadly transferable Byte technique belongs in the owning skill or shared
  reference in the [canonical Byte repository](https://github.com/elan6666/byte-skills).
  In a scoped Byte maintenance task, make the smallest sound source change,
  validate the entry point, and synchronize using the normal update route.

Apply reversible changes within the assigned write scope and existing
maintenance authority. For a source controlled elsewhere, include the exact
location, evidence, proposed rule, and check in the existing handback or lesson.
Keep proposals pending until applied and verified. Rerun the case that
motivated the change when possible and link the result. Consolidate the lesson
after the durable rule is verified, retaining the original evidence.

Use the existing release authority for published updates. Changes to
permissions, commitments, active assignments, or final acceptance follow
their existing owner and revision procedure. Discussion-only and read-only
work can surface a recommendation within its requested scope.
