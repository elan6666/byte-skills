---
name: byte-workflow
description: Super Runner for Byte workflows, detached run recovery, zero-token event watching, and multi-GPU / Colab compute supervision.
---

# Byte Workflow · Super Runner

Execute saved workflows, recover detached/interrupted outcomes, run zero-token event watchers, and manage remote GPU + authorized Colab compute pools without LLM polling loops.

At a verified finish or retry, check the method that produced the outcome. Surface reusable fixes with evidence. Preserve the recorded outcome, owner, frozen criteria and run identities. Learning never extends a finished job or blocks acceptance. See [task learning](../byte-evolve/references/learning.md).

If a step has a real baseline comparison, include [methodOutcome](../byte-evolve/references/learning.md) in its verified project-local `step_result`. An accepted advance captures the outcome automatically, including setbacks. Keep step acceptance independent. Skip invented metrics and ordinary bookkeeping.

## 1. Zero-Token Event Loop (No Cron Needed)

When waiting on multi-agent events, GPU lease releases, or Codex queues, prefer one zero-token watcher over polling or background cron jobs:

```bash
python3 -B "$HOME/.agents/skills/byte-workflow/scripts/zero_token_watch.py" --project . --interval 20 --max-seconds 2400
```

- Exits immediately on active lane events, compute-lease changes, seminar posts or stalled queues. The watcher exposes local outcome summaries and capability signals. Reassess the task on wake. Cached tiers cannot choose an approach or start work.
- Also consult [zero-token watcher guide](references/zero-token-loop.md) and [long-running-work](references/long-running-work.md).

## 2. Mode & Compute Pool Index (Progressive Disclosure)

| Capability | Purpose | References & Scripts |
| --- | --- | --- |
| **Workflow Engine** | Define/run pinned workflows (`start-run`, `arm-run`, `return-run`, `ack-return`) | [format](references/format.md) · [high-trust-research-loop](references/high-trust-research-loop.md) · `scripts/{workflow,zero_token_runs}.py` |
| **Detached Recovery** | Recover interrupted runs/outcomes across chats or external keepalive probes | [modes/auto.md](references/modes/auto.md) · `scripts/{external_keepalive,continuation_check,continuation_route}.py` |
| **Compute & Colab Pool** | K-adaptive `Colab-first -> Server 5090` warm-worker & multi-slot pooling, verified stop-all | [colab-multi-gpu-playbook](references/colab-multi-gpu-playbook.md) · [modes/design-supervise.md](references/modes/design-supervise.md) · [workflow](references/workflow.md) · `scripts/{colab_pool,cloud_shard_runner}.py` |
| **Decision & Closure Ledger** | Append-only 7-col TSV trail (`--reframe`, `--decided-by`) linked with `seminar_ctl.py` | [long-running-work](references/long-running-work.md) · `scripts/decision_log.py` |

## 3. Compute & Acceptance Discipline

- **Colab-first, then RTX 5090 (`GPU 0`)**: For sanitized/non-sealed workloads that fit card VRAM, run `colab_pool.py acquire-multi` + `dispatch-multi-slot` (`warm-worker` preferred over multi-proc on T4; use `colab upload`, avoid concurrent `colab ssh`, and stop immediately on HTTP `412` while keeping acquired `K >= 1` cards). Fall back to server RTX 5090 (`GPU 0`) only when Colab fails/412-saturates, VRAM exceeds the Colab card, or raw `.h5ad` / sealed panels are required; keep `GPU 1` reserved for colleagues.
- Keep sensitive/sealed/raw artifacts (`*.h5ad`, `heldout`, `kolf2.1j`, credentials) strictly out of Colab; verify SHA-256 on retrieved outputs.
- Stop Colab runtimes via verified `-s <runtime-id>` (`colab_pool.py stop-all`) and confirm `Active assignments: 0` via `colab usage` before closing a lease.
- Mechanical gate pass is never scientific acceptance; keep formal evaluation boundaries intact.
