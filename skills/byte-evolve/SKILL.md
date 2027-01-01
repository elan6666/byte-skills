---
name: byte-evolve
description: Improve outcomes, methods, skills and their checks on real tasks. Review cross-harness feedback, dependency impact, and evidence of transfer without cron.
---

# Byte Evolve · Super Evolve

Audit and continuously evolve Byte projects, roles, and skills from verified project & multi-harness evidence — automatically at event/entry boundaries without user reminders or cron timers.

## Task learning by default

Use [task learning](references/learning.md) without waiting for a prompt. Match local `learning.py status` evidence by the actual problem and stakes. For meaningful measured comparisons run `learning.py observe --proof FILE`. Preserve neutral and worse outcomes. Inspect conflicts before reusing a combination. For verified improvements, fix the outcome and the underlying method, check affected consumers and test transfer on later matching tasks. Revisit the check when it misses a regression. Keep private evidence local and skip routine logs.

## 1. Zero-Cron Automatic Self-Evolution

Event-driven self-evolution runs automatically inside `program.mjs status` and `byte-workflow/scripts/zero_token_watch.py` via:

```bash
python3 -B "$HOME/.agents/skills/byte-evolve/scripts/self_evolve.py" auto-tick --project . --event-threshold 2 --cadence-hours 6
```

To force a full pulse or audit the last N days of user requests across **all harnesses** (Codex, Antigravity, Claude Code) for unmet expectations (`general` vs `project` scope):

```bash
python3 -B "$HOME/.agents/skills/byte-evolve/scripts/expectation_audit.py" scan --project . --days 3 --write --json
python3 -B "$HOME/.agents/skills/byte-evolve/scripts/self_evolve.py" pulse --project . --force --event-driven --json
```

## 2. Core Principles (Keep the Model Free)

- Remove obsolete constraints instead of piling on prose; keep project hard boundaries, ownership, and verifiable acceptance, leaving reasoning and tool choice free.
- Use the simplest durable solution for a verified issue. Options include a better interface, implementation, test, skill or example. Remove redundant guidance.
- Sink mechanically checkable invariants into `.byte-os/rules.json` with anti-vacuous positive/negative controls and verify via:
  `python3 "$HOME/.agents/skills/byte-evolve/scripts/audit_docs.py" hygiene --project . --check-update --verify-controls`
- Run instruction/skill ablations using strict blinding (no `eval/test/judge/score/candidate` leaks, A/B order swap, verbosity check, negative-control task; see [prose-ablation-and-invariants](references/prose-ablation-and-invariants.md)).
- **Generalize-Before-Specialize (Open-Closed Core–Overlay)**: Put reusable improvements in the narrowest maintained owner. Byte core owns cross-domain mechanisms. Mount project-specific skills via YAML frontmatter `hooks:` (self-registering) or `.byte-os/program.json#skillHooks` across core slots (`team_compose`, `pre_analysis`, `seminar_open`, `pre_handoff`, `pre_review`, `post_decision`) or any custom slot (no closed-world slot cap).
- `reframeSignal` describes the project default. Assess any event hints in context. Text matches are unverified observations. They cannot select a method or establish a failure.
- Keep personal preferences and private examples local. Share only validated, portable mechanisms.

## 3. Governance Toolkit Index

- `scripts/expectation_audit.py`: multi-harness (Codex / Antigravity / Claude) 3-day user expectation drift audit → `.byte-os/expectation-audit.json`.
- `scripts/self_evolve.py`: periodic + event-driven pulse & `auto-tick` → `.byte-os/{evolve-state,evolve-proposals}.json`.
- `scripts/audit_docs.py`: `inventory`, `hygiene`, `check-rules`, `archive-stale`, `ablation-init/score` ([details](references/prose-ablation-and-invariants.md)).
- `scripts/fast_router.py` & `scripts/watchdog.py`: 0-token event routing & lease/checkpoint watchdog.
- `scripts/gate_lock.py` & `scripts/milestone_git_guard.py`: experiment lock verification & pre-milestone secret/binary guard.
- `scripts/quota_guard.py` & `scripts/update_check.py`: per-harness quota failover & clean checkout sync.
