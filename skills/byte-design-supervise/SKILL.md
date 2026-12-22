---
name: byte-design-supervise
description: Set up evidence-backed supervision for training or ablations. Use an attached native wait or an authorized independent supervisor with verified return.
---

Only for actionable work in an enabled Workbench, reuse or establish
[entry registration](../byte-do/SKILL.md#activate-the-project-at-entry).
Skip registration for read-only requests.

# Byte Design and Supervise

Follow the project's existing guidance and assigned role. Change project
defaults only on explicit request. A one-off invocation leaves them intact.

## Observe in the original chat

Keep the current execution mode and owner. For a verified training run,
use the attached command handle or scheduler event. Use the
[Byte watcher](../byte-workflow/references/zero-token-loop.md) for structured
run receipts or observation gaps. Preserve the exact job ID, attempt, limits
and acceptance. Confirm the final output independently. Do not duplicate a
job when a receipt or wakeup is missing.

## Only for an authorized independent supervisor

Follow the [handoff procedure](references/workflow.md). Use
[Bridge](../byte-bridge/SKILL.md) for cross-chat delivery and
[Relay](../byte-relay/SKILL.md) for legacy records. Preserve the original
route and permissions. Main owns launch, scientific decisions and acceptance.
The supervisor observes the specified run and performs only authorized repairs.

The main chat must verify that the real job started and has a durable run ID
before transferring ownership. It ends its turn instead of polling only after
the exact supervisor acknowledges the handoff **and** an authorized future
check is verified active. If either is missing, label supervision unarmed and
reconcile it without relaunching the job. A terminal event can be recorded
immediately, but an idle Codex desktop chat is not guaranteed to wake until an
event-to-chat adapter has passed a live test. Keep an already authorized periodic fallback and
report this limit honestly. Do not treat a notification or agent reply as
proof that the experiment succeeded.
Before the main chat ends, also establish a supported return-wake route. On
handback, verify that the main chat actually starts an owned continuation;
message delivery, an empty reply, or `idle` status is not that acknowledgement.
If no return-wake route is verified, state that autonomous end-to-end progress
is unverified and that manual resumption may be needed.

Treat the periodic monitor as belonging to one active run, not to the whole
project, unless the user explicitly requests continuous scheduled pursuit of
the overall outcome. In that continuous mode, use one monitor across phases:
supervise the current run, then watch main progress during analysis/research/
implementation, and resume an idle main with ready work. See the
[continuous research procedure](references/research-loop.md). An outdated run
tick must route to current work rather than ending an active research turn.

For ordinary single-run monitoring, verify it is active for the exact supervisor and run after handoff;
pause or delete it and verify inactivity after that run is handed back. For a
later run, update the run identity and acceptance before reactivating it. An
idle supervisor must not keep querying an old or nonexistent job.
Record the supervisor's exact runtime model when evidence is available; a
generic or self-declared model label is not proof that a cheaper model ran.

This skill does not authorize creating a new chat, scheduling a monitor,
starting paid work, or expanding repair scope without the relevant user
authorization.

## Outcome continuity

When `overall_outcome.workflow.engine` is `byte-workflow/v1`, use the pinned
workflow's `start-run` → supervisor `arm-run` → `return-run` → main
`ack-return` commands. Direct relay mutations would bypass revision/event
checks and are rejected. Native dispatch, scheduler readback and independent
verification remain required; loading a template alone arms nothing.

Keep the overall outcome separate from stage or run acceptance. During an
already authorized iterative task, status questions and candidate discussions
do not silently revoke execution authority. Reconcile the latest explicit user
scope, complete the requested substep, then start the next authorized action.
A report or platform update is a dependency, not a stopping point. Follow the
[shared continuation contract](references/long-running-work.md); ordinary turns
remain the default, and Goals require explicit user request.

## Source and updates

Canonical repository: [elan6666/byte-skills](https://github.com/elan6666/byte-skills).
