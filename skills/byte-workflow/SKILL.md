---
name: byte-workflow
description: Use when defining or running a saved workflow with roles and acceptance.
---

Only for actionable work in an enabled Workbench, reuse or establish
[entry registration](../byte-do/SKILL.md#activate-the-project-at-entry).
Skip registration for read-only requests.

# Byte Workflow

Apply relevant project and role guidance. Preserve user-selected defaults.

## When to use

Use for a requested reusable process or an existing pinned workflow. Task length and Persistent mode alone require no workflow initialization.

## How work proceeds

Use the project's pinned workflow, or define the objective, roles, acceptance, and transitions needed for a new one. Check live status when resuming or changing state. Choose how to execute the owned action. In a team, the step owner frames and accepts the work; assigned specialists produce their deliverables. Keep original assignment identities through return and recovery.

Keep one current objective per project. Record local directions as guidance; use an objective revision for a formal change to the objective or final acceptance. Treat milestones as intermediate evidence and attach each native Goal to its original delegated task. Record completed actions with evidence and the current revision. Use the [format and commands](references/format.md) for the corresponding operations.

Use [Byte Team](../byte-team/SKILL.md) to configure a lead and worker roles
across runs. For team-managed work outside a pinned workflow, the shared
[queue](../byte-plan/references/team-queue.md) coordinates assignments.
Close active team claims before pinning an engine workflow in that project.
Use [Byte Status](../byte-status/SKILL.md) for a read-only progress request.

Use the [continuation guide](references/long-running-work.md) for supervised runs, waiting, and resumption. A valid return can resume the owner, who checks the evidence and executes the next action.

For cross-session work, leave a concise resume point in the existing message
or receipt. Include the outcome and current step, verified evidence, any
blocker or unmet criterion, and the next authorized action. The recipient
checks live workflow status and the relevant Git or run identity before
continuing on the original route. See the
[handoff contract](../byte-plan/references/agent-collaboration.md#resume-from-a-handoff).

When a run requires observation beyond an attached wait, see the
[zero-token watcher](references/zero-token-loop.md). Use the authorized
route and avoid duplicate monitors. Installing a daemon or creating a
schedule needs explicit authorization.

For open-ended research, make one batch the unit of ownership and handoff.
Let the researcher choose and revisit activities inside it. Record evidence
at a decision or a real dependency. Keep formal evaluation and permissions
in the project protocol. Existing pinned projects retain their own definition.

## High-trust loop, compute pool & reporting discipline

For multi-session or iterative research workflows, apply the
[high-trust research loop](references/high-trust-research-loop.md):

- **Minimal roster + on-demand red-team**: keep persistent sessions lean
  (researcher(s), independent reviewer/editor, thin coordinator/writer) and
  keep independent red-team/replay specialists paused until pre-freeze audits
  or major mechanism disputes. Never override an explicit user pause order.
- **Deterministic zero-token gates before compute or review**: push recurring
  correctness, leakage, budget-parity, SHA-256, and immutability checks into
  fast deterministic `preflight` and `audit-event` scripts rather than prose
  rules. Turn every real bug caught by review into a permanent regression check.
- **Unified compute pool (Remote GPU + Authorized Colab)**: keep the local
  machine for coordination, writing, and light checks. Run heavy jobs on remote
  GPUs (inspect load first, split GPUs cleanly across topics, avoid model
  polling) or on user-authorized Google Colab (**DEV-ONLY slices/scripts only,
  never formal holdouts or credentials, with full SHA-256 verification on
  retrieved artifacts**).
- **Cross-harness handoffs & shared state**: track cross-chat work in
  `.byte-os/todos.json` (`todo.mjs`, synced with native `update_steps` /
  `update_plan` and Workbench). Keep acknowledged event files immutable, verify
  stable hashes before `ack`, and use verified steer/click delivery when routing
  into Codex threads without resending queued messages. Cross-harness dynamic
  quota balancing (`quotaBalancing.enabled` in `.byte-os/program.json`) is
  **disabled by default** and activates only when explicitly opted in by the user
  to balance heavy work toward the higher-quota harness and enforce a reserve floor.
- **Linear versioning, full coverage & honest stopping**: assign monotonic
  version IDs in the project's version registry, enforce full-dataset coverage
  (no cherry-picking conditions) with matched strong controls, retract falsified
  claims promptly, and keep formal holdouts sealed until explicit user approval.
- **Milestone-only reporting**: avoid step-by-step chatter; report to the user
  at verified milestones, major risk interceptions, or decision points, separated
  by topic in 3 concise parts: plain-language context, a compact version/metric
  table, and concrete changes or options.

## Acceptance

Before recording acceptance, run any deterministic gate and checks affected by
the latest change against the final output and attach the resulting evidence.
Treat mechanical gate pass and scientific acceptance as distinct stages. Advance
when the current step's required evidence is verified. Mark the outcome complete
when its overall criteria are met and the workflow reaches completion. Verify
delivery, real execution, and continuation when the outcome includes a handoff.
