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

- Run `./install.sh --all --bridge` to sync `~/.agents/skills`, `~/.codex/skills`, and `~/.gemini/config/skills` (when present) and install the bundled Bridge runtime; later reinstalls automatically preserve existing Bridge installations.
- Set a custom directory with `./install.sh --target PATH`. Back up local customizations before reinstalling because matching Byte skill directories are replaced.
- For cross-chat delivery, run `./install.sh --bridge`. Bridge requires Node.js 24.15–24.x. See the [connection guide](skills/byte-bridge/references/setup.md) and [client support matrix](packages/byte-bridge/docs/support.en.md).
- For a project-local Codex install, run `npx skills@1.7.4 add elan6666/byte-skills --skill '*' --agent codex --yes --copy` from that project. To use Bridge with this install, also run `python3 .agents/skills/byte-bridge/scripts/bridge.py bootstrap`.
- To compare installed copies against the checkout, run `./install.sh --all --check`.

</details>

## Choose a skill (5 Super-Skills Linked Architecture)

Describe the goal and constraints in ordinary language. The active model can choose, combine, invent, change or skip methods as evidence warrants. `byte-reframe:adaptive` replaces automatic tier assignment. Old `--task` text is ignored. `pstack.mjs route` returns a catalog or resolves explicit `--use NAME` selections. [Project hooks](skills/byte-reframe/scripts/skill_hooks.py) preserve explicit formats and opt-outs.

| Start with | When you need |
| --- | --- |
| [`byte-do`](skills/byte-do/SKILL.md) | Super router & mode dispatcher (`Plan` / `Brainstorm` / `Research` / `Build` / `Review` / `Status`), surfacing `resolvedSkillHooks`, pre-flight reframing, and the vendored `pstack` method pack. |
| [`byte-reframe`](skills/byte-reframe/SKILL.md) | Optional tools for testing assumptions, generating alternatives and evaluating decisive evidence. |
| [`byte-bridge`](skills/byte-bridge/SKILL.md) | Cross-chat delivery & autonomous seminar rooms (`seminar_ctl.py` attaches Reframe/overlay skills and logs closed seminar decisions to `.byte-os/decisions.tsv`). |
| [`byte-workflow`](skills/byte-workflow/SKILL.md) | Reusable workflows, detached run recovery, zero-token watching (`zero_token_watch.py`), GPU/Colab compute pools, and the 7-col decision ledger (`decision_log.py`). |
| [`byte-evolve`](skills/byte-evolve/SKILL.md) | Local comparisons, follow-up evidence, cross-client reviews, impact and skill linkage checks. |

[Task learning](skills/byte-evolve/references/learning.md) uses local measured comparisons and later checks. To enable the default beyond explicit calls on your own clients, run `python3 -B scripts/learning_defaults.py install codex antigravity claude` after installing skills. Select only the clients you use. `check` verifies the block and `remove` reverses it. Ordinary tasks need no receipts. No training or new background service is involved.

In a team, the lead assigns scoped work, workers return verifiable artifacts, and technical choices inside authorized boundaries converge autonomously via prototypes or 1-round seminars. [Multi-agent thinking guide](skills/byte-bridge/references/multi-agent-thinking.md) · [Workflow format and commands](skills/byte-workflow/references/format.md)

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
