---
name: byte-bridge
description: Super Mesh for cross-chat agent collaboration: live Bridge delivery, team orchestration, multi-agent seminars, and local relay handoffs.
---

# Byte Bridge · Super Mesh

Connect independent agent sessions across Codex, Antigravity, ZCode, Claude, and Kimi while preserving original chat ownership, project constraints, and verifiable evidence handoffs. (Short same-task helpers remain native subagents.)

At handoff, pass the affected contract, reusable fix and remaining uncertainty when helpful. Respect project boundaries and existing communication authority. A delivery receipt alone cannot confirm improvement. See [task learning](../byte-evolve/references/learning.md).

## 1. Quick Delivery & Background Queue Guard

```bash
byte-bridge say "<Codex 会话名或 ID>" "任务通知" --wait=0 --json
byte-bridge receipt "<delivery-id>"
byte-bridge ls
```

- First read [App / CLI 接入与排队恢复](references/session-routes.md) and [multi-agent-thinking](references/multi-agent-thinking.md).
- **Never steal the foreground window or move the user's cursor by default.** First check queues read-only via:
  `python3 -B "$HOME/.agents/skills/byte-bridge/scripts/codex_queue_guard.py" status --project . --json`
  to distinguish normal active execution (`queued_waiting_turn_end`) from genuine stalls (`stalled_idle_queue`).
- Use existing shared project documents for rich briefs, decisions, and evidence; keep Bridge messages concise pointers with exact paths and SHA-256 hashes.

## 2. Mode & Capability Index (Progressive Disclosure)

| Capability | Purpose | References & Scripts |
| --- | --- | --- |
| **Bridge Runtime & Handoffs** | Formal `delegate`, `supervise`, `return`, `report`, `acknowledge`, `inbox` | [bridge-only](references/bridge-only.md) · [setup](references/setup.md) · [session-routes](references/session-routes.md) · `scripts/bridge.py` · `scripts/handoff.py` |
| **Team Orchestration** | Define lead/worker roles, bind exact sessions, coordinate multi-chat teams | [modes/team.md](references/modes/team.md) · [delegation-routing](references/delegation-routing.md) · [arena-and-interrogate](references/arena-and-interrogate.md) |
| **Autonomous Seminars** | Trigger/evaluate multi-agent room seminars synced to Byte Desktop (`byte_rooms` MCP) | [modes/discuss.md](references/modes/discuss.md) · `scripts/{mount_rooms_mcp,seminar_ctl}.py` |
| **Local Relay & Receipts** | Immutable local handoff records, event emission, review packaging, session registry | [modes/relay.md](references/modes/relay.md) · [coordination-schema](references/coordination-schema.md) · [handoff-template](references/handoff-template.md) · `scripts/{relay_state,review_package,run_event,session_digest,session_registry,task_receipt}.py` |

## 3. Bundled Runtime Rules

Always invoke the bundled runtime via `python3 scripts/bridge.py <doctor|bootstrap|exec>` (never pick an unrelated global binary). Pass structured arguments on stdin with `shell=False` and run `exec describe --query request.<op> --json` when checking schemas.

## 4. Moderator-Dispatched High-Frequency Seminars (Linked to Reframe & Ledger)

```bash
python3 -B "$HOME/.agents/skills/byte-bridge/scripts/seminar_ctl.py" open --project . --actor lead --title "议题" --members t7 t8 t9 editor --reframe auto --opening "开场问题"
python3 -B "$HOME/.agents/skills/byte-bridge/scripts/seminar_ctl.py" dispatch-round --project . --room <room-id> --targets t7 t8 t9 editor --prompt "本轮聚焦反例与口径对齐" --max-rounds 3 --reframe auto
python3 -B "$HOME/.agents/skills/byte-bridge/scripts/seminar_ctl.py" close --project . --room <room-id> --summary "共识与排程定案"
```

- In `auto`, each participant selects useful methods for the actual question. [Examples](references/unanchored-reframe.md) and project skills are available as needed. Explicit `--reframe light|full|skip` formats remain available. `evaluate` keeps unverified text hints separate from structured requests and room activity.
- `close` records a seminar decision in an existing ledger. Only explicitly selected report formats get a format tag. No method grants additional authority.
