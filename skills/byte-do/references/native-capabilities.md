# Use the current harness first

Check only the capability needed for a concrete decision. Reuse observed
tools and permissions. An installed executable or a different session's
receipt cannot establish authority or availability here.

## Antigravity & Multi-Harness Native Routes

Use these examples only when the current host exposes the relevant feature.
Keep a selected project route and respect its permissions.

| Need | Native route (Antigravity / Modern Harness) | Byte fallback only when missing |
| --- | --- | --- |
| Waiting on training / long command | Attached handle, or background `run_command` with verified return on exit | `zero_token_loop.py wait-run` or host watcher |
| Parallel research / deep thinking fan-out | `invoke_subagent` (3–10 orthogonal lenses, max 10/session), `define_subagent`, `run_workflow` (see [multi-agent-thinking.md](multi-agent-thinking.md)), or `swarm` (when `/swarm` active) | `byte-bridge` only for cross-app/external chats |
| Recurring / timed check | Native `schedule` (`CronExpression` / `DurationSeconds`) | `zero_token_loop.py tick` (0-token polling) |
| Live progress checklist | Native `update_steps` & `update_focus` | `.byte-os/workboard.json` for cross-session persistence |
| Cross-chat / cross-harness handoff | Verify the selected peer and surface. Use the original native route if authorized and supported. | Follow [session routes](../../byte-bridge/references/session-routes.md). A [document handoff](document-handoff.md) can carry pinned evidence. An ACP worker and an existing desktop conversation have separate identities. |
| Remote / sandboxed job launch | Authorized native shell / SSH / MCP tool | Project-configured authorized job queue or explicit user handoff |

Prefer attached waits or events to model polling. A timer needs explicit authorization.

## Codex routes

| Need | Native route to check first | Byte's role |
| --- | --- | --- |
| Persistent execution | Respect the active surface and user-selected mode. On supported desktop models both `/persistent` and `/goal` select Persistent. | Let the host drive iteration. Preserve existing project acceptance. No additional Goal, Stop hook or model timer. |
| Separate native Goal | Only when the user requests it and the host exposes that lifecycle. | Preserve the original owner and scope. Check the existing Goal before creating one. |
| Plan in this chat | An available native plan tracker, or Plan mode when the user selects it | Keep the planning depth small. Save a Byte plan only for a reusable deliverable, a handoff, or an opted-in Workbench. |
| Requested code review | Native review for the specified base, commit, or uncommitted diff | Verify findings against the requested scope and actual artifacts. Use Byte evidence rules for research, product, and runtime reviews. |
| Isolated editing or changing a chat's workspace | Reuse a suitable checkout or managed worktree. Use Codex's worktree controls when an isolated worktree is needed. | Keep task scope, checkout identity and evidence. Moving or forking a chat is distinct from assigning ownership of a Byte task. |
| Independent work within this task | Authorized native subagent for a separable contribution or an independent check | Use [same-chat delegation](../SKILL.md#same-chat-delegation). Keep the original owner and verify returned evidence. |
| Inspect an existing Codex chat | Native read or cursor-based wait by exact host and thread ID | Consult Byte for the active handoff and artifacts. Use saved digests for portable history or when native history is unavailable. |
| Send an authorized follow-up to another Codex chat | Native messaging when the exact target and project allow it. In CLI, probe `codex queue --help` for the required options. | Preserve one delivery route. Keep Bridge for an existing Bridge task, cross-harness work, or a requested Bridge handoff. |
| Wait for a process or scheduler job | Native command handle or scheduler completion event. Keep the turn attached when it can wait. | Attach Byte's watcher for detached jobs, structured progress, or receipt checks. Let scripts do routine observation without model turns. |
| Authorized recurring check | Native automation attached to the existing chat when continuity matters, or the user's selected project schedule | Keep the exact scope, stop condition, and evidence. Use one schedule per purpose and read it back. |
| Project guidance, task history, or connected data | Project `AGENTS.md`, native chat history/search, and an authorized connector for the source | Keep shareable research evidence, lessons, ownership, and the opted-in task board in the project. |

Composer commands such as `/goal`, `/plan`, and `/review` describe user-facing
controls. In an agent turn, use the equivalent callable tool when exposed.
Do not simulate a composer command with shell text or UI input. Managed
worktree controls and native messaging can have different host and permission
requirements.

## Preserve the continuation boundary

- Preserve an active handoff's owner, exact run identity, and verified route.
  An existing Bridge task returns through its recorded transport. For a new
  native handoff, verify the exact host and chat, authorized delivery, actual
  intake, and the evidence needed for acceptance.
- Queuing a message and starting an idle chat are separate checks. Some Codex
  CLI versions expose `codex queue --resume` for an unloaded session on a
  supported daemon. Verify local help, the target daemon and the receiving
  turn. A successful command can include a resume warning.
- Native process-exit or filesystem notifications are useful to a client
  consuming those events. They do not by themselves attach a new model turn
  to an idle chat. A native Stop hook acts at turn completion, while a
  scheduled automation starts model work at its configured time.
- Stay with an attached wait for a specific job where the host can sustain it.
  If a job outlives the turn, use an already authorized event-to-turn or
  scheduled route and verify it. Native Goal, a Stop hook, and scheduled
  model checks should not compete to drive the same phase.
- A permission or approval wait requires the authorized native route.
  A generic shell command, UI interaction, or alternate transport must not
  turn an unapproved action into an approved one.

Use the [Byte fallback](../../byte-workflow/references/format.md#goal-loop)
only when explicitly requested persistence needs a fallback. Missing Goal
tools alone cannot identify the current mode. In [Persistent mode](https://learn.chatgpt.com/docs/long-running-work?surface=app),
Resting uses no model tokens between checks. Resuming to inspect state uses
tokens. For zero-model-token observation, use process events or scripts.

[Codex developer commands](https://learn.chatgpt.com/docs/developer-commands) ·
[Worktrees](https://learn.chatgpt.com/docs/environments/git-worktrees) ·
[Subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents) ·
[Scheduled tasks](https://learn.chatgpt.com/docs/automations?surface=app) ·
[Hooks](https://learn.chatgpt.com/docs/hooks)
