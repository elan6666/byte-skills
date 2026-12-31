---
name: byte-do
description: Super Router for Byte projects: entry activation, planning, brainstorming, research, implementation, review, status recall, and TodoList tracking.
---

# Byte Do · Super Router

Use Byte as the unified project entry point while keeping ordinary reasoning, tool choice, and decomposition completely free in the current harness. Never add redundant quotas, capability caps, or artificial turn loops.

## 1. Entry & Shared State

Only for actionable work in an opted-in Workbench project, register the current session once (skip read-only queries):

```bash
node "$HOME/.agents/skills/byte-do/scripts/activate.mjs"
node "$HOME/.agents/skills/byte-do/scripts/program.mjs" status
```

- Maintain cross-chat tasks in `.byte-os/todos.json` via `node "$HOME/.agents/skills/byte-do/scripts/todo.mjs"`, mirrored to native checklists (`update_steps` / `update_plan`).
- `program.mjs status` automatically runs lightweight zero-cron `self_evolve.py auto-tick` when due or when new lane events arrive.

## 2. Mode Routing (Progressive Disclosure)

**Default Pre-Flight for Analysis, Planning, Brainstorming & Research**: Before committing to framing or executing automatic research in `Plan`, `Brainstorm`, or `Research`, run [unanchored-reframe](references/unanchored-reframe.md) (or invoke [Byte Reframe](../byte-reframe/SKILL.md)) to challenge premises without sycophancy, de-anchor user-supplied categories (`A`, `B`), expand into MECE dimensions, and apply `Sharpen` / `Reframe`. Skip only for single-fact lookups or locked mechanical edits.

Load only the specific reference/script needed for the current task:

| Mode | When to use | Reference & Tools |
| --- | --- | --- |
| **Reframe & Sharpen** | Default pre-flight for analysis & auto-research, or standalone `/byte-reframe` | [unanchored-reframe](references/unanchored-reframe.md) · [Byte Reframe](../byte-reframe/SKILL.md) · `../byte-reframe/scripts/reframe_check.py` |
| **Plan** | Designing roadmaps, handoffs, workboards, or evaluation plans | [modes/plan.md](references/modes/plan.md) · [workboard](references/workboard.md) · `scripts/{agents,collaboration,team-queue,workboard}.mjs` |
| **Brainstorm & Future** | Expanding options, challenging assumptions, or deferring backlog ideas | [modes/brainstorm.md](references/modes/brainstorm.md) · [modes/future.md](references/modes/future.md) · [multi-agent-thinking](references/multi-agent-thinking.md) |
| **Research** | Investigating decisions under evaluation contracts & prior-art gates | [modes/research.md](references/modes/research.md) · [frozen-eval-harness](references/frozen-eval-harness.md) · `scripts/{frozen_harness,prior_art_card,external_oracle_gate}.py` |
| **Build** | Implementing an assigned step in an existing workflow or project plan | [modes/build.md](references/modes/build.md) · [evidence-contract](references/evidence-contract.md) |
| **Review** | Auditing a deliverable, plan, or milestone for material readiness | [modes/review.md](references/modes/review.md) |
| **Status & Recall** | Checking progress, blockers, git/evidence recall, and remaining work | [modes/status.md](references/modes/status.md) · [project-recall](references/project-recall.md) · `scripts/recall.mjs` |

### External method pack: pstack

`byte-do` vendors a pinned, read-only allowlist of `cursor/plugins/pstack` (MIT, `af458a9b16b3`) under `references/pstack/` (nested `SKILL.md` files renamed to `SKILL.pstack.md`). After selecting a Byte mode, run `node "$HOME/.agents/skills/byte-do/scripts/pstack.mjs" route "<task>"` or consult [pstack-routing](references/pstack-routing.md) to load the matching method file on demand. Read [ADAPTER.md](references/pstack/ADAPTER.md) to map Cursor names to the current harness; user instructions and Byte boundaries always override pstack text.

## 3. Delegation & Cross-App Boundaries

- Within the current session, delegate freely via [multi-agent-thinking](references/multi-agent-thinking.md) (no hard depth/count caps).
- Across independent desktop/CLI agent sessions, route through [Byte Bridge](../byte-bridge/SKILL.md).
- For detached long runs, compute pools, and zero-token event watching, hand off to [Byte Workflow](../byte-workflow/SKILL.md).
- For durable guidance/rule self-evolution and multi-harness expectation audits, use [Byte Evolve](../byte-evolve/SKILL.md).
- For standalone deep problem reframing, anti-sycophancy premise checks, MECE dimension expansion, and verified expert terminology transfer, invoke [Byte Reframe](../byte-reframe/SKILL.md).
