# Byte Skills

Coordinate agent chats, run reusable workflows, and verify results before moving on.

[Quick start](#quick-start) · [Live local demo](#byte-workbench) · [Examples](#example) · [简体中文](README.zh-CN.md)

[![Byte Skills and the Workbench collaboration graph, shown with sample data](assets/byte-workbench-hero.webp)](#byte-workbench)

## Quick start

With Git, Bash, and Python 3 installed, run:

```bash
git clone https://github.com/elan6666/byte-skills.git
cd byte-skills
./install.sh --all
```

Refresh your client’s skills, then try this in Codex:

```text
$byte-do Implement this change, run the relevant checks, and show the evidence.
```

The installer puts the Byte skills in `~/.agents/skills` and `~/.codex/skills`. Invocation syntax varies by client.

<details>
<summary>Other clients, Bridge, and project-local installs</summary>

- Set a custom directory with `./install.sh --target PATH`. Back up local customizations before reinstalling because matching Byte skill directories are replaced.
- For cross-chat delivery, run `./install.sh --all --bridge`. Bridge requires Node.js 24.15–24.x. See the [connection guide](skills/byte-bridge/references/setup.md) and [client support matrix](packages/byte-bridge/docs/support.en.md).
- For a project-local Codex install, run `npx skills@1.7.4 add elan6666/byte-skills --skill '*' --agent codex --yes --copy` from that project. To use Bridge with this install, also run `python3 .agents/skills/byte-bridge/scripts/bridge.py bootstrap`.
- To compare installed copies against the checkout, run `./install.sh --all --check`.

</details>

## Choose a skill

| Start with | When you need it |
| --- | --- |
| [`byte-do`](skills/byte-do/SKILL.md) | Describe a task and let Byte select the relevant skills and checks. |
| [`byte-auto`](skills/byte-auto/SKILL.md) | Carry an authorized task through implementation, verification, and acceptance. |
| [`byte-team`](skills/byte-team/SKILL.md) | Assign a lead and worker roles, bind their chats, and queue work shared across workflows. |
| [`byte-workflow`](skills/byte-workflow/SKILL.md) | Save repeatable steps, branches, and acceptance criteria. Check the active step before proceeding. |
| [`byte-bridge`](skills/byte-bridge/SKILL.md) | Send scoped work to another chat or supported client and bring back results with evidence. |
| [`byte-evolve`](skills/byte-evolve/SKILL.md) | Turn confirmed preferences and lessons into better role instructions, project guidance, or skills. |

In a team, the lead assigns a scoped task, the worker returns the result and its evidence, and the lead verifies acceptance before dependent work proceeds. [Team and queue guide](skills/byte-plan/references/team-queue.md) · [Workflow format and commands](skills/byte-workflow/references/format.md)

<details>
<summary>More skills</summary>

- Explore and decide with [discuss](skills/byte-discuss/SKILL.md), [brainstorm](skills/byte-brainstorm/SKILL.md), and [research](skills/byte-research/SKILL.md).
- Deliver and review with [plan](skills/byte-plan/SKILL.md), [build](skills/byte-build/SKILL.md), and [review](skills/byte-review/SKILL.md).
- Track and hand off work with [status](skills/byte-status/SKILL.md), [relay](skills/byte-relay/SKILL.md), and [design-supervise](skills/byte-design-supervise/SKILL.md).
- Save deferred ideas with [future](skills/byte-future/SKILL.md).

</details>

## Byte Workbench

See the task board, collaboration graph, and Pixel Office in one local dashboard. The cover shows the Workbench’s built-in demo with sample data.

```bash
cd apps/byte-workbench
npm run demo
```

Open [the demo at localhost:4318](http://localhost:4318/?project=demo-office). It requires Node.js 24.15–24.x and runs without model calls. [Connect your own project](apps/byte-workbench/README.md).

## Example

- [Two-chat handoff](examples/bridge-smoke.md) follows a worker assignment through independent verification and continuation in the original chat.
- [Research workflow](examples/gradpert.md) follows an ablation from design through implementation and readiness checks.

[All examples](examples/README.md) · [Bridge source and developer docs](packages/byte-bridge/README.md) · [MIT License](LICENSE)
