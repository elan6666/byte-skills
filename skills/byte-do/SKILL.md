---
name: byte-do
description: Use when the project or user selects Byte as its entry point. Keep ordinary work in the current harness.
---

# Byte Do

## Maintain project guidance

Follow the user's current goal, project constraints and ownership. Choose
the approach and checks. Revisit the approach when evidence changes. Examples,
past solutions and optional process steps leave room for other methods.
Use native tools. Load only what the task needs. Byte grants no new authority
to change defaults, delegate, launch, schedule, publish or resume paused work.

## Activate the project at entry

Only for actionable work in an opted-in Workbench project, register the
current session from the actual checkout on first use or participant change.
Reuse verified registration. Skip read-only requests.

```bash
node "$HOME/.agents/skills/byte-do/scripts/activate.mjs"
```

Use the installed path. Outside Codex pass the observed `--session harness:native-id`.
Use `--task-id` only for verified participants and `--project` only for the
same repository. Update the [existing board](../byte-plan/references/workboard.md)
at milestones or when ownership or scope changes. Display state grants no execution authority.

## Same-chat delegation

Follow host rules for delegation. Keep acceptance with the main chat and
verify returned work. Use [Bridge](../byte-bridge/SKILL.md) for an existing Bridge task or
authorized cross-chat delivery requiring it. Preserve the route, owner and
task ID. Confirm actual intake and continuation separately from delivery.

## Across sessions or harnesses

For an authorized discussion in an enabled Byte room, use the original App's
`byte_rooms` MCP tools. Read only the selected topic. A mention or summary
grants no task authority and cannot establish that a peer woke up.

Prefer a short direct request for trivial work. For resumable or evidence-heavy
work on a shared checkout, use a [document handoff](references/document-handoff.md).
Send one pinned reference through the authorized route. Pass `--surface app` or
`--surface cli` to activation when known for pending references. On conflict or
interruption, inspect the original handoff before retrying. Keep independent
work in separate outputs and verify results against the objective.

When a project opts into [continuous collaboration](references/program.md),
resume from the project objective, original claims and unresolved events.
If configured, keep the chat model fixed and select effort by difficulty.
Use the native host for authorized turns and check its readback when available.
A handoff review closes one delivery. Check the project stop conditions
before ending an ongoing assignment. Avoid redispatching live work.

## When state matters

- Maintain the shared [project TodoList](references/todo.md) (`.byte-os/todos.json` + `.byte-os/TODO.md`) via `node "$HOME/.agents/skills/byte-do/scripts/todo.mjs"` when tracking cross-chat or cross-harness work; export to native `update_steps` (Antigravity) or `update_plan` (Codex) to keep host UI checklists aligned, and read native checklists with `todo.mjs native` / Byte Workbench.
- Preserve [pinned workflows](../byte-workflow/SKILL.md) and their revision checks.
- For a detached run or handback needing recovery, use [Byte Auto](../byte-auto/SKILL.md).
  Prefer an attached wait for ordinary commands. Avoid model polling.
- Respect the user's selected execution mode. Let the active host drive
  iteration, including Persistent. Never add a second loop. Consult [host details](references/native-capabilities.md)
  only for an actual capability gap.
- For assigned roles follow the [assignment](../byte-plan/references/agent-collaboration.md).
  Use [Byte Evolve](../byte-evolve/SKILL.md) for authorized durable improvements.
  At phase boundaries (not routine single steps), run `python3 "$HOME/.agents/skills/byte-evolve/scripts/audit_docs.py" hygiene --project . --check-update` to detect upstream Byte updates and stale/bloated docs.
