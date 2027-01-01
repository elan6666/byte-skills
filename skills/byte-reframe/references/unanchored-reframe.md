# Unanchored Reframing, MECE Expansion, Autonomous Decisions & Sharpen-Reframe

When analyzing a problem, brainstorming, designing a plan, or running research, treat the user's initial framing (`A`, `B`) as raw clues rather than fixed boundaries. Never flatter or mirror a flawed premise.

## 1. Anti-Sycophancy & Premise Audit (反迎合与前提质疑)

- Test the stated premise before optimizing inside it. If `A` and `B` overlap, merge them; if a premise is wrong, out of scope, or optimizes a proxy rather than the real decision, state the flaw plainly and remove or revise it.
- Keep user hard constraints (deadlines, safety/data boundaries, frozen holdouts, budget caps, spending/external-publish limits) intact; challenge only framing assumptions, hypotheses, and candidate criteria.

## 2. De-anchoring & MECE Taxonomy Expansion (去锚定与 MECE 维度扩展)

- Step back to the root decision or physical/system mechanism.
- Diverge across the full problem space to surface missing dimensions (`C, D, E, F, G...`), then regroup into an orthogonal **MECE** (Mutually Exclusive, Collectively Exhaustive) taxonomy.
- Explicitly report every delta against the prompt: what was **merged**, **dropped**, or **added**, and why.

## 3. Autonomous Decision Rule (自主抉择原则：能开会/原型定夺就不问用户)

- Whenever a choice stays **within existing authorization boundaries** and can be settled by a cheap prototype, an external verifiable check, or a focused seminar round (`seminar_ctl.py` / `byte-bridge`), **decide autonomously and record the rationale + evidence in `.byte-os/decisions.tsv`** (via `decision_log.py`).
- **Never pause to ask the user to pick between technical options, datasets, model variants, refactors, or scheduling order** when existing goals, budgets, and hard redlines already bound the choice.
- Escalate to the user **only** for new spend/billing, external publication or public outreach, irreversible destructive operations, modifying hard safety/seal redlines, or changing top-level goals.

## 4. Sharpen: Deeper Rather Than Bigger (做深不做大)

Answer four concrete questions (skip only for locked trivial edits):

1. **What would a top specialist do here that was not asked?** Name the hidden confounder, strong baseline, or failure mode.
2. **What is the rawest primary material?** Point directly to raw artifacts, entrypoints, traces, equations, tables, or primary sources rather than second-hand summaries.
3. **Which exact methods, invariants, and tools decide it?** Name concrete tests, decompositions, bounds, or scripts instead of generic prose.
4. **What external judge outside this chat proves the answer right?** Define positive/negative controls, pre-registered thresholds, independent splits, or reproducible verification commands.

## 5. Reframe: Expert Vocabulary & Cross-Field Transfer (术语映射与跨领域借词)

Use full reframing during new initiatives, seminar openings, pivots, or governance stalls:

1. **Disambiguate**: If the prompt could mean 2–3 distinct problems, name each with its exact term and distinguishing signal, then pick and justify the primary framing.
2. **Leverage vocabulary**: List 8–12 high-leverage technical terms (plain definition, mapped phrase, exact action handle). **Only include links directly opened and verified; delete any unverified URL rather than guessing.**
3. **Cross-field analogies**: Borrow 2–3 neighboring fields that solved the same structural problem under different names; state what transfers, **where the analogy breaks**, and which terms carry back.
4. **Sharpened restatement**: Rewrite the problem cleanly with the orthogonal dimensions, exact terms, and external judge.

## 6. Cross-Scenario Automatic Trigger Matrix (通用三档触发矩阵)

| Tier | Auto-Trigger Across General Domains | Required Output |
| --- | --- | --- |
| **Full (4 steps)** | New project/version launch; seminar room opening; direction/strategy pivot; `>= 2` consecutive rounds of governance/doc churn with zero new empirical/build evidence; explicit `/byte-reframe` | Premise Audit + MECE Delta + Sharpen 4 Questions + Verified Vocabulary & Analogy Failure Boundaries + Autonomous Decision Proposal |
| **Light (2.5 steps)** | Complex problem/bottleneck diagnosis; pre-handoff major spec/brief (`plan`, `research`, `architecture`, `product`, `incident`, `strategy`); peer/editorial premise audit | Premise Audit (merge/drop/revise) + MECE Dimensions + Independent External Judge |
| **Skip (0 overhead)** | Single-fact lookup; mechanical typo/lint fix; locked execution/batch run; offline deterministic replay | Execute directly without ceremony |

- **General Domain Coverage**: Applies identically to **Scientific Research** (splits, leakage, controls), **Software Architecture / Refactoring** (coupling, invariants, benchmarks), **Product & Feature Design** (user job-to-be-done, cannibalization, retention metrics), **Operations / Business Strategy** (unit economics, bottlenecks, counterfactuals), and **Debugging / Incident / Perf** (repro isolation, root cause vs symptom, regression test).

## 7. Architecture Principles: Zoom-Out First (4-Step Elevation Order), Open-Closed Registry & Skill Hook SPI

Whenever designing, optimizing, or fixing Byte collaboration, skills, scheduling, or system workflows, follow the **Zoom-Out First · 4-Step Elevation Order（先整体长远、后当下落地）** instead of writing local band-aids:

1. **Whole-System（整体联动）**：Audit how the change links end-to-end across all 5 Super-Skills (`byte-do` routing/status → `byte-reframe` tiering → `byte-bridge` seminars/Team → `byte-workflow` watchers/ledger → `byte-evolve` stall & dead-link audit), eliminating unwired islands ("设计了没用上").
2. **Long-Horizon & Open-Closed（长远可扩展）**：Design **Open-Closed Registries** and **Convention over Configuration** (`hooks:` frontmatter self-registration + open custom slots in `skillHooks`) so future interfaces, components, or workflows auto-activate without closed-world allowlist edits (**No-Silent-Drop**).
3. **Upstream-First / Generalize-Before-Specialize（先通用后个性）**：Sink every reusable mechanism into the **Domain-Agnostic Core** (`byte-skills` / `~/.agents/skills`) first (**Separation of Mechanism and Policy**); express project specifics solely as a thin **Domain Overlay** in `.byte-os/program.json#skillHooks` or `.agents/skills/`.
4. **Tactical Execution（回归当下实效）**：Once the generic substrate is sound, immediately resume the active task inside authorized boundaries (settling choices via cheap prototypes or 1-round autonomous seminars) to produce real build/empirical evidence rather than governance churn.

For any change, consider upstream causes, direct and indirect consumers, defaults, tests and installed copies. Modify only affected surfaces. Preserve an unaffected case. When the same issue returns after a change, revisit the original test and assumption. See the task learning guide in `byte-evolve`. A one-off correction or change of preference need not become a rule.

For reader-facing work use `byte-reframe/references/reader-context.md`. Establish the audience and their actual task. Introduce unfamiliar objects by function before relying on a name. Keep exact terms when the reader needs them to act. Check independent entry points in isolation.

### Declarative Skill Hook Contract (SPI Slots)

- Core default slots: `team_compose` (`["byte-reframe:light", "byte-bridge:team"]`), `pre_analysis` (`["byte-reframe:light"]`), `seminar_open` (`["byte-reframe:full"]`), `pre_handoff` (`["byte-reframe:light"]`), `pre_review` (`[]`), `post_decision` (`["decision-log", "self-evolve"]`), `post_task` (`["byte-evolve:learn"]`), plus unrestricted custom slots (e.g. `interface_1`).
- Three-layer merge in `skill_hooks.py` & `program.mjs`: **Core Defaults → Frontmatter Auto-Discovery (`hooks:`) → `program.json#skillHooks` Overlay** (respecting optional `disabled`), while `self_evolve.py` flags any unmounted local skills (`unmounted_project_skills`) or broken hooks (`broken_skill_hook`).
