# Byte Skills

Coordinate agent chats, run reusable workflows, and verify results before moving on.

[Quick start](#quick-start) · [Live local demo](#byte-workbench) · [Examples](#example) · [简体中文](README.zh-CN.md)

[![Byte Skills and the Workbench collaboration graph, shown with sample data](assets/byte-workbench-hero.webp)](#byte-workbench)

## Quick start

With Git, Bash, and Python 3 installed, run:

```bash
git clone https://github.com/elan6666/byte-skills.git
cd byte-skills
./install.sh
```

Refresh your client’s skills, then try this in Codex:

```text
$byte-do Implement this change, run the relevant checks, and show the evidence.
```

The default target is `~/.agents/skills`. Add another target only for a client that needs its own copy. Preserve existing links to a shared installation.

<details>
<summary>Other clients, Bridge, and project-local installs</summary>

- Set a custom directory with `./install.sh --target PATH`. Back up local customizations before reinstalling because matching Byte skill directories are replaced.
- For cross-chat delivery, run `./install.sh --bridge`. Bridge requires Node.js 24.15–24.x. See the [connection guide](skills/byte-bridge/references/setup.md) and [client support matrix](packages/byte-bridge/docs/support.en.md).
- For a project-local Codex install, run `npx skills@1.7.4 add elan6666/byte-skills --skill '*' --agent codex --yes --copy` from that project. To use Bridge with this install, also run `python3 .agents/skills/byte-bridge/scripts/bridge.py bootstrap`.
- To compare installed copies against the checkout, run `./install.sh --check`.

</details>

## Choose a skill

Describe the outcome, constraints and acceptance criteria. Let the agent choose its approach and tools. Keep a project-selected `byte-do` entry. Consult other skills for concrete state, handoff or protocol needs.

| Start with | When you need it |
| --- | --- |
| [`byte-do`](skills/byte-do/SKILL.md) | Apply project conventions and let the current host handle ordinary work. |
| [`byte-auto`](skills/byte-auto/SKILL.md) | Recover ownership and evidence after an interruption, external job, or cross-chat return. |
| [`byte-team`](skills/byte-team/SKILL.md) | Assign a lead and worker roles, bind their chats, and queue work shared across workflows. |
| [`byte-workflow`](skills/byte-workflow/SKILL.md) | Save repeatable steps, branches, and acceptance criteria. Check the active step before proceeding. |
| [`byte-bridge`](skills/byte-bridge/SKILL.md) | Send scoped work to another chat or supported client and bring back results with evidence. |
| [`byte-evolve`](skills/byte-evolve/SKILL.md) | Audit/prune prose, sink rules with controls, check upstream updates, and turn lessons into skills. |

In a team, the lead assigns a scoped task, the worker returns the result and its evidence, and the lead verifies acceptance before dependent work proceeds. [Team and queue guide](skills/byte-plan/references/team-queue.md) · [Workflow format and commands](skills/byte-workflow/references/format.md)

<details>
<summary>More skills</summary>

- Explore and decide with [discuss](skills/byte-discuss/SKILL.md), [brainstorm](skills/byte-brainstorm/SKILL.md), and [research](skills/byte-research/SKILL.md).
- Deliver and review with [plan](skills/byte-plan/SKILL.md), [build](skills/byte-build/SKILL.md), and [review](skills/byte-review/SKILL.md).
- Track and hand off work with [status](skills/byte-status/SKILL.md), [relay](skills/byte-relay/SKILL.md), and [design-supervise](skills/byte-design-supervise/SKILL.md).
- Save deferred ideas with [future](skills/byte-future/SKILL.md).

</details>

## As models and clients improve

Preserve domain knowledge, project protocols, permissions, resource limits, ownership and evidence. Let the host drive iteration. When Persistent is active, skip extra Goals, Stop hooks and model timers for the same phase. Use [scripted observation](skills/byte-workflow/references/zero-token-loop.md) for external jobs and verify actual return before promising unattended continuation. Periodic review reminders default to off in new configurations.

After an upgrade, compare native execution and Byte on a case that previously failed. Look at outcome quality, unintended actions, recovery, elapsed time and usage. Retire instructions when the host meets the same requirements. Keep remaining constraints close to the behavior they govern. Prefer tests for mechanically verifiable conditions. See [Byte Evolve](skills/byte-evolve/SKILL.md).

## Byte Workbench

One pixel studio shows desks, handoffs, task evidence and optional compute readings. The cover shows an earlier demo with sample data.

```bash
cd apps/byte-workbench
npm run demo
```

Open [the demo at localhost:4318](http://localhost:4318/?project=demo-office). It requires Node.js 24.15–24.x and runs without model calls. [Connect your own project](apps/byte-workbench/README.md).

## Example

- [Two-chat handoff](examples/bridge-smoke.md) follows a worker assignment through independent verification and continuation in the original chat.
- [Research workflow](examples/gradpert.md) follows an ablation from design through implementation and readiness checks.

[All examples](examples/README.md) · [Bridge source and developer docs](packages/byte-bridge/README.md) · [MIT License](LICENSE)
