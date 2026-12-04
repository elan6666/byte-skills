---
name: byte-plan
description: "Create a project execution plan or roadmap when planning is the requested deliverable."
---

For actionable work, run [Byte entry activation](../byte-do/SKILL.md#activate-the-project-at-entry)
once per turn. Use the current project and exact native session. If this skill
was selected by Byte Do after activation, reuse its registration.

# Byte Plan

Plan only to the depth that improves execution. Inspect relevant context before
planning, and prefer a short actionable plan over project-management theater.

For exploratory research, plan as far as the next decision. Revise the plan in place when evidence changes it. Use a frozen plan for confirmatory work under the project protocol.

## Choose The Planning Depth

- Small, clear task: a few ordered actions in chat.
- Multi-file or multi-stage task: a concise plan with dependencies and checks.
- Long-running or collaborative task: persistent plan files and state may help.

Do not require OKRs, waves, owner roles, subagent fields, or a fixed number of
plans unless the project actually needs them.

## Useful Plan Content

For projects with `.byte-os/workboard.json`, save actionable plans and subsequent
evidence-backed step progress through the bundled
[workboard helper](references/workboard.md). Reuse existing task IDs so repeated
planning refines a task instead of duplicating it. The board is a display/plan
record and does not supersede an existing workflow engine or execution authority.

Every plan should make three things understandable:

- the result being pursued;
- the next meaningful actions and important dependencies;
- how completion will be checked.

For each material acceptance criterion, specify the observable outcome, how to
verify it, and what result passes. Name a normal entry point, a representative
input, and an important failure or compatibility case when they affect the
claim. A short check in the task plan is enough for routine work. Use the shared
[evidence contract](references/evidence-contract.md); label future checks as
planned until their results are observed.

Add scope boundaries, touched areas, risks, alternatives, or rollout steps when
they affect execution. Resolve low-risk details during implementation rather than
enumerating them prematurely.

For an existing codebase, use repository instructions and live inspection. A
missing Byte OS artifact or harness is not by itself a planning blocker.

Apply relevant active lessons before planning. If evidence or user correction
confirms a reusable wrong assumption, update `.byte-os/LESSONS.md` with the
corrected premise and prevention rule. Do not log ordinary plan revision.

Save plans only when they need to survive the current turn, coordinate multiple
tracks, or support resumption. Reuse the project's existing planning convention;
otherwise prefer `.byte-os/PLAN.md` over many mandatory plan files.

A planning-only deliverable is complete when another capable agent could begin
safely without the plan pretending to eliminate all judgment. When planning is
inside an authorized execution loop, begin that next action yourself; a complete
plan does not complete the overall outcome.

## Minimal design and adaptive execution

Prefer one short plan/state document: overall outcome and acceptance, remaining
work with dependencies, current mode, and next action. Link detailed evidence;
avoid duplicate design documents, exhaustive future phases, and repetitive logs.
For the requested combined workflow, use
[adaptive execution](references/long-running-work.md). Design monitoring before
closing core work, including allowed repairs and when to return to a Goal.
Planning alone does not authorize launching jobs or enabling monitoring.


For assigned roles and handoffs, follow the [shared collaboration contract](../byte-plan/references/agent-collaboration.md).

## Source And Updates

Canonical repository: [elan6666/byte-skills](https://github.com/elan6666/byte-skills). Use its current `main` branch when checking for or installing updates.
