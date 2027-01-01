---
name: byte-do
description: Help the current model choose, combine and verify methods for open-ended work, adapt to results, and use Byte project tools when appropriate.
---

# Byte Do · Super Router

Use Byte as the unified project entry point while keeping ordinary reasoning, tool choice, and decomposition completely free in the current harness. Never add redundant quotas, capability caps, or artificial turn loops.

Use the goal and the evidence in this conversation to choose, combine, invent or skip approaches. No manual invocation, keyword, fixed sequence or preset effort level is needed. Handle straightforward tasks directly. A method is useful if it improves the outcome or reduces a material uncertainty. Change it when new evidence warrants it. Honor explicit user and project requirements.

Check both the result and the method. Use relevant local `learning.methodOutcomes` and `followUp` when available. Compare like situations by meaning. A regression invites a closer check on similar work. It has no authority over unrelated tasks. Where allowed, capture useful measured comparisons via `learning.py observe`, correct the deliverable and the source of recurring issues, and check transfer later. See [task learning](../byte-evolve/references/learning.md). Never ask the user to invoke a learning command.

## 1. Entry & Shared State

Only for actionable work in an opted-in Workbench project, register the current session once (skip read-only queries):

```bash
node "$HOME/.agents/skills/byte-do/scripts/activate.mjs"
node "$HOME/.agents/skills/byte-do/scripts/program.mjs" status
```

- Maintain cross-chat tasks in `.byte-os/todos.json` via `node "$HOME/.agents/skills/byte-do/scripts/todo.mjs"`, mirrored to native checklists (`update_steps` / `update_plan`).
- `program.mjs status` automatically surfaces `reframePolicy`, `autonomousDecisionPolicy`, and lightweight zero-cron `self_evolve.py auto-tick` signals (`reframeRecommended`, `unusedCapabilitiesCount`).

## 2. Mode Routing (Progressive Disclosure)

The active model owns selection and depth. Start from the decision at stake, constraints, cost of an error and the evidence available. [Optional approaches](references/unanchored-reframe.md) can help. Resolve authorized choices directly. A status hint or an old tier never initiates a meeting, selects a tool or grants permission.

Load only the specific reference/script needed for the current task:

| Mode | When to use | Reference & Tools |
| --- | --- | --- |
| **Reframe & Sharpen** | Clarify an assumption, explore alternatives or locate a decisive check | [unanchored-reframe](references/unanchored-reframe.md) · [Byte Reframe](../byte-reframe/SKILL.md) · `../byte-reframe/scripts/reframe_check.py` |
| **Plan** | Designing roadmaps, handoffs, workboards, or evaluation plans | [modes/plan.md](references/modes/plan.md) · [workboard](references/workboard.md) · `scripts/{agents,collaboration,team-queue,workboard}.mjs` |
| **Brainstorm & Future** | Expanding options, challenging assumptions, or deferring backlog ideas | [modes/brainstorm.md](references/modes/brainstorm.md) · [modes/future.md](references/modes/future.md) · [multi-agent-thinking](references/multi-agent-thinking.md) |
| **Research** | Investigating decisions under evaluation contracts & prior-art gates | [modes/research.md](references/modes/research.md) · [frozen-eval-harness](references/frozen-eval-harness.md) · `scripts/{frozen_harness,prior_art_card,external_oracle_gate}.py` |
| **Build** | Implementing an assigned step in an existing workflow or project plan | [modes/build.md](references/modes/build.md) · [evidence-contract](references/evidence-contract.md) |
| **Review** | Auditing a deliverable, plan, or milestone for material readiness | [modes/review.md](references/modes/review.md) |
| **Status & Recall** | Checking progress, blockers, git/evidence recall, and remaining work | [modes/status.md](references/modes/status.md) · [project-recall](references/project-recall.md) · `scripts/recall.mjs` |

### External method pack: pstack

`byte-do` vendors a pinned, read-only allowlist of `cursor/plugins/pstack` (MIT, `af458a9b16b3`) under `references/pstack/` (nested `SKILL.md` files renamed to `SKILL.pstack.md`). Consult [pstack-routing](references/pstack-routing.md) when relevant. `pstack.mjs route` lists the catalog, and repeated `--use NAME` resolves entries already chosen by the model. Combine useful parts freely. Read [ADAPTER.md](references/pstack/ADAPTER.md) to map Cursor names to the current harness; user instructions and Byte boundaries always override pstack text.

## 3. Delegation & Cross-App Boundaries

- Where permitted and useful, consider [delegation](references/multi-agent-thinking.md). Respect the host and project boundaries.
- Across independent desktop/CLI agent sessions, route through [Byte Bridge](../byte-bridge/SKILL.md).
- For detached long runs, compute pools, decision logging (`decision_log.py`), and zero-token event watching, hand off to [Byte Workflow](../byte-workflow/SKILL.md).
- For durable guidance/rule self-evolution, measured outcomes, and capability-linkage audits, use [Byte Evolve](../byte-evolve/SKILL.md).
- For standalone deep problem reframing, anti-sycophancy premise checks, MECE expansion, and cross-field transfer, invoke [Byte Reframe](../byte-reframe/SKILL.md).
