# Team queue and role boundaries

Use [Byte Team](../../byte-team/SKILL.md) for a lead and multiple worker
chats. Reuse the project workboard and [role documents](agent-collaboration.md).
The lead selects priorities, prepares dispatch and checks returns. Each worker
gets their role document, scoped task, expected deliverables and acceptance.

## Set up and queue work

Run these from the installed `byte-plan` directory. Create role documents and
bind them to observed native sessions using `scripts/agents.mjs`. To adopt
an existing role file in place, run `node scripts/agents.mjs --project PATH
--action use-document --id content --document agent.md`. Future assignments
read that source directly. Use
`node scripts/agents.mjs --project PATH --action lead --id lead` to designate
the bound lead. Then save ordinary task plans with these fields:

```json
{
  "agentId": "content",
  "team": {
    "workflowIds": ["listing-a", "campaign-a"],
    "priority": 60,
    "resources": ["asset:shop-a/product-a"],
    "skills": ["byte-build", "skills/product-images/SKILL.md"]
  },
  "dependsOn": ["approve-source-images"]
}
```

Use stable run IDs. A task used by two runs keeps one ID, one assignment,
one deliverable, and one acceptance. Two tasks with different deliverables
keep separate IDs and can both be prerequisites of a downstream task. Set `writePaths` to
the real project paths the worker can change. All tasks using the same external
object use the same lower-case resource key, for example
`listing:shop-a/product-a`. Resource keys coordinate the participants using this
queue. They do not lock the external site or restrict direct app access.

Use an installed skill name or a project-relative `SKILL.md` path when an
assignment needs specific working instructions. Dispatch records installed
skill names and includes a hashed snapshot of each selected project skill
alongside the assigned role, the project's `.byte-os/USER.md`, and only the
worker role's `.byte-os/agents/<role-id>/MEMORY.md` when those notes exist.
The original brief is reused on recovery. New assignments read current
notes and current skill versions. When
a task exposes a verified reusable issue, apply the
[improvement loop](../../byte-evolve/SKILL.md) in the normal
review or handback.

An omitted priority is zero. Eligible work is sorted by descending priority,
then earliest deadline, then stable board order. The queue exposes the task
causing a session or resource conflict. Overlapping write paths, even a folder
and a file inside it, conflict. A single worker chat can hold one active claim
across all its roles and workflow runs. Independent work can proceed in parallel.

## Dispatch, recover and accept

Use `scripts/collaboration.mjs --project PATH --action ready` to inspect the queue.
Use `prepare --id TASK --context CONTEXT --sessions SESSIONS` in the lead chat,
using real Bridge context and session outputs and a future deadline.
The workboard transaction saves both the claim and the immutable Bridge request.
The lead submits the returned request through the original native Bridge route.
The worker verifies the brief against the SHA-256 in its filename before acting.
The scoped brief carries the role snapshot and assignment details so the
transport can stay short. The worker returns evidence through the same task.

If interrupted, use the original request and claim, following
[handoff recovery](agent-collaboration.md#resume-without-duplicate-dispatch).
Reservations stay in place through delays, uncertain delivery and pending
review. A deadline passing cannot prove work stopped or a site change failed.

The lead verifies the actual Bridge result and records evidence for each
accepted step. Use `scripts/collaboration.mjs --project PATH --action close
--id TASK --context CONTEXT --input CLOSE_JSON` with `claimId`, `status` and
`record` (the exact live Bridge task response). Include the original native
`for_request` response as `receipt` if the task was never linked. Set `status`
to `done` with a verified Bridge result and completed steps with evidence.
Optional `steps` carries the final step evidence if it has not yet been saved
on the board. To close as `blocked`, provide a confirmed failed, cancelled or
verified Bridge record and `evidence` that execution has stopped and the
resource is clear. Check external state for any action with side effects before
releasing the claim. A blocked close preserves the original history and leaves
dependents blocked until their dependency is resolved.

Close existing team claims before starting an engine-owned workflow in the
same project. With a pinned Byte Workflow v1, the queue shows project tasks and
new execution goes through the workflow's own status, transitions and Bridge
handoffs. Board workflow IDs group concurrent team runs in the workboard.
