---
name: byte-workflow
description: Use when defining or running a saved workflow with roles and acceptance.
---

For actionable work, run [Byte entry activation](../byte-do/SKILL.md#activate-the-project-at-entry)
once per turn. Use the current project and exact native session. If this skill
was selected by Byte Do after activation, reuse its registration.

# Byte Workflow

At each invocation, read the project and assigned role guidance first. Follow [Byte Do](../byte-do/SKILL.md#maintain-project-guidance) to keep the guidance and related documents aligned with the user's decisions.

## When to use

Use when work needs a reusable process or a durable outcome that can continue across turns or chats.

## How work proceeds

Use the project's pinned workflow, or define the objective, roles, acceptance, and transitions needed for a new one. At each turn, read current status and guidance, then carry out the next action using a method suited to the task. In a team, the step owner frames and accepts the work; assigned specialists produce their deliverables. Keep original assignment identities through return and recovery.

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

Prefer the [zero-token loop engine](references/zero-token-loop.md) (`scripts/zero_token_loop.py`) over periodic LLM polling heartbeats:
- `init --install-launchd`: bind local `WatchPaths` + `StartInterval` daemon with 20m anti-fragmentation batch-coalescing (`min_batch_interval_minutes`).
- `tick`: 0-token local check with Swarm shared board (`board.jsonl`) stall attribution, 3-alert cap, and automatic `dormant` mode until new activity.
- `wait-run` / `wait-signal`: 0-token background blockers for local/SSH training (`Reactive Wakeup`) and self-looping clients without an external Bridge wake adapter.
- `post` / `board`: `#seq`-indexed shared coordination board with reader/poster cursors; pair with `scripts/ag_say.py` (`ls` / `tail` / `say`) for Antigravity ACP sessions and `.byte-os/server-job-requests/` for sandboxed workers.
- Periodic self-reflection: automatically prompts workflow audit and updates `.byte-os/coordination/workflow-retrospective.md`.

For open-ended research, make one batch the unit of ownership and handoff.
Let the researcher choose and revisit activities inside it. Record evidence
at a decision or a real dependency. Keep formal evaluation and permissions
in the project protocol. Existing pinned projects retain their own definition.

## Acceptance

Before recording acceptance, run any checks affected by the latest change
against the final output and attach the resulting evidence. Advance when the
current step's required evidence is verified. Mark the outcome complete when
its overall criteria are met and the workflow reaches completion. Verify
delivery, real execution, and continuation when the outcome includes a handoff.
