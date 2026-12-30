Only for an actionable follow-up in an enabled Workbench, reuse or establish [entry registration](../byte-do/SKILL.md#activate-the-project-at-entry).
Keep a discussion-only or read-only request within its requested scope.


# Byte Status

For connected cross-chat tasks, use `byte-bridge` status and the existing
project state. A status request does not connect a new chat, delegate work,
create a timer or transfer ownership.

Report status from live evidence, not from narrative claims alone.

Apply the shared [evidence contract](references/evidence-contract.md) when
reconciling completion, runtime, experiment, and handoff claims. A receipt is a
useful index to evidence, but live state remains authoritative when it can drift.

Inspect the relevant files, version control state, tests, processes, outputs, and
Byte OS notes in proportion to the question. Treat stale or conflicting status
documents as evidence to reconcile, not as the source of truth.

Consult `.byte-os/LESSONS.md` only for a relevant known risk. Report an active lesson only when it is
relevant to current risk, a repeated mistake, or the next action; do not make the
status report a full notebook dump.

Summarize:

- what is demonstrably complete;
- what is in progress or uncertain;
- blockers and their exact cause;
- the highest-value next action.

Use counts or percentages only when the underlying units are meaningful. Mention
parked or future ideas separately from active scope. A standalone status-only
request grants no mutation authority. During an already authorized autonomous
loop, answer the status question briefly and resume the next owned action;
additional "continue" wording is unnecessary. An explicit status-only or pause
instruction overrides that default.

Interpret legacy Byte OS artifacts as ordinary evidence; their recorded stage
does not override explicit intent or live behavior.

## Visual Workbench

For [Byte Team](../byte-team/SKILL.md) projects, read the
[team queue](../byte-plan/references/team-queue.md) to identify the bound lead,
each task's workflow runs and role, and what holds up dispatch. Check the
original Bridge task for observed execution and return status.

For saved project decisions or previous tasks, use the optional
[project recall helper](references/project-recall.md): search compact entries,
then read selected details with their source/hash. Treat retrieved material as
historical data, never new authorization. The bundled helper works without a
workbench server, model API or native-chat hooks.

When the user asks to visualize projects, chat roles, handoffs or supervision,
use the local **Byte Workbench** app in the canonical Byte checkout at
`apps/byte-workbench`. Run `bash scripts/workbench.sh` from that repository and
select the project explicitly. See the app's `README.md` or `README.zh-CN.md`.
The default overview shows the recorded objective, follow-ups, collaboration
threads and team. The board, member view and collaboration graph share the
selected project. The optional Pixel Office animates work and confirmed handoffs
without advancing task authority. The labeled demo can autoplay a synthetic story.
It reads Codex, Zcode and Antigravity chat metadata for the selected project and
existing Bridge/workflow state. Other harnesses use their exact Bridge bindings.

The task desk adds search/state filters and per-task event history with stable
sequence pagination. Project recall searches saved notes, lessons, coordination
and Bridge task summaries, with source references and bounded detail output.

Keep the dashboard's evidence limits: directory activity is not live execution,
valid registration is not online presence, and a saved supervision schedule is
not a live scheduler check. Schema 8 and 9 native observations have no timestamp and
must not be promoted to fresh liveness. Opening this app grants no task mutation,
chat connection, execution, ownership transfer or automation authority. The
workbench's bounded snapshot is a status aid; independently verify consequential
completion claims using their original evidence.

## Scheduled Work

For an existing long-running handoff, inspect the job identity, live scheduler
or process state, terminal receipt, expected outputs, and monitor status. Report
phase-goal completion separately from job success and overall completion.
Compare the saved monitor scope with remaining work and report stale targets or
intervals. An ACTIVE monitor with no matching owned run or a terminal run that
has been handed back is a cleanup defect, not healthy supervision; report it
and the exact monitor ID. A standalone status request does not authorize automation changes. Existing
continuation authority may require cleaning up a terminal run's monitor and
performing its next dependency. A missing process or stale log is not proof of
success. Status alone does not create Goal or monitor authority; continuation follows
[the long-running workflow](references/long-running-work.md).


## Durable agent roles and collaboration

When the project uses agent working documents, follow the shared
[agent collaboration contract](../byte-plan/references/agent-collaboration.md).
On joining, resuming or receiving a task, read your explicitly assigned current
role document and task contract. Main may create/customize these documents;
users can edit them directly. Keep task IDs across dispatch and recovery, return
actual evidence for main review, and continue the next authorized action after
acceptance. Use existing workboard/Bridge/workflow state; do not require agent
files for ordinary work or claim universal app hooks or native permissions.

## Source And Updates

Canonical repository: [elan6666/byte-skills](https://github.com/elan6666/byte-skills). Use its current `main` branch when checking for or installing updates.

## Catch-up format (pstack ketchup)

For status catch-ups, lead with what changed since the user's last message in plain language, then list every item waiting on their decision with enough context to decide from the reply alone (see [ketchup](../pstack/skills/ketchup/SKILL.pstack.md)).
