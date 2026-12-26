# Native Multi-Agent Deep Thinking (Task-Driven Fan-Out, Up to 10 Subagents)

For hard, open-ended thinking—original research mechanisms, branch pivots,
mathematical proofs/counterexamples, high-stakes reviews, or complex
architecture—do **not** rely on a single linear chain of thought when the
active host exposes native subagents. Like multi-agent mathematical problem
solving, adaptively fan out **3–10 orthogonal read-only subagents in parallel
(hard cap: up to 10 subagents per session)** within one thinking turn,
cross-examine their outputs adversarially, and synthesize a stronger single
decision.

## 1. Adaptive Fan-Out by Task Complexity (Max 10 / Session, No Blanket Overhead)

| Tier | Typical Task | Fan-Out (per session) |
| --- | --- | --- |
| **Tier 0 · Routine** | Single-file bugfix, command run, receipt/ack, formatting, status check | **0 subagents** (direct single pass) |
| **Tier 1 · Moderate** | Focused debugging, local ablation design, routine diff review | **2–3 subagents** (only where angles truly diverge) |
| **Tier 2 · Deep Research / Major Review** | Original hypothesis, mechanism design, standard pre-registration or milestone review | **4–5 orthogonal subagents** (Core Squad 1–5 or Review Squad) |
| **Tier 3 · Grand-Challenge / Math-Level Pivot / Full Audit** | Conjecture-grade math/theory attack, full-system pivot after falsification, multi-scene pre-submission final audit | **6–10 orthogonal subagents (max 10)** (Full 10-Lens Matrix below) |

Scale down gracefully (`10 -> 5 -> 3 -> 0`) under tight quota or time caps;
never spawn subagents purely for ceremony or with overlapping briefs.

## 2. Native Harness Mapping (Use Host Tools First)

- **Antigravity**: Fan out up to 10 parallel `invoke_subagent` calls (`research`
  for read-only workspace inspection, `define_subagent` for reusable specialist
  lenses, or strictly read-only `self` when live web literature search is
  required). For multi-stage fan-out + programmatic aggregation, use native
  `run_workflow` (`agent`, `parallel`, `pipeline`).
- **Codex**: Fan out up to 10 parallel native subagents (`spawn_agent` /
  parallel subagent calls) with disjoint read-only briefs.
- **Fallback**: Only when the host genuinely lacks native subagents, execute
  the selected orthogonal lenses sequentially in one turn and state clearly
  that no parallel subagents ran.

## 3. Orthogonal Role Templates (Up to 10 Disjoint Lenses)

### Research / Math Problem-Solving Matrix (Core 1–5; Expand to 6–10 for Tier 3)

1. **First-Principles Prover / Mechanism Architect**: Derive 1–2 crisp
   mechanisms or structural invariants from axioms, duality, symmetry, or
   cross-field mathematical tools.
2. **Skeptic / Counterexample Hunter**: Attack candidates aggressively with
   exact degenerate, scaling, centering, or identifiability counterexamples
   before any code or compute is spent.
3. **Trivial-Baseline Challenger**: Construct the strongest 5-line linear,
   shrinkage, per-group calibration, or empirical-mean competitor on identical
   information and prove where it matches or beats the proposal.
4. **Data & Custody Feasibility Auditor**: Inspect actual workspace data
   manifests, axes, missingness, and role boundaries (read-only) to block
   "mathematically pretty, physically unsupported" plans.
5. **Literature & Cross-Field Scout**: Check primary recent literature for
   true novelty gaps (avoiding known `N<=2` dead ends) and import proven
   structural tools from adjacent fields.
6. **Numerical & Gradient Stability Analyst**: Audit spectral radii, condition
   numbers, truncated-iteration / adjoint derivative errors, and mixed-precision
   stability.
7. **Statistical Power & Denominator Auditor**: Verify effective independent
   sample units, cluster/family dependence, multiple-testing bounds, split-half
   ceilings, and edge-case denominators.
8. **Code & Entry-Point Isolation Verifier**: Trace actual production entry
   points against synthetic mocks, silent fallbacks, cross-fold reuse, or
   post-hoc selection leaks.
9. **Falsification & Zero-Gray-Zone Decision Designer**: Build a partition-complete
   go/no-go decision tree (covering partial wins, timeouts, and null intersections)
   plus the cheapest decisive Stage-0 falsifier.
10. **Compute, Memory & Dual-Site Scheduler**: Verify P95 step throughput, peak
    VRAM, wall-clock cutoffs, process-group cleanup, and cloud/local cost caps.

### Independent Review / Editor Squad (3–5 Standard; Up to 10 for Full-System Audit)

- **Standard Review (3–5 subagents)**: (1) Math & Counterexample Auditor,
  (2) Code & Isolation Auditor, (3) Prior-Art & Novelty Verifier,
  (4) Statistics & Denominator Verifier, plus optional (5) Compute & Contract
  Auditor.
- **Full-System / Final Milestone Audit (6–10 subagents)**: Partition across
  all scenes, external native baselines, custody scripts, theorem/counterexample
  checks, and independent score recomputations—up to **10 disjoint read-only
  subagents** in parallel.

## 4. Guardrails

- **Hard cap of 10 per session**: Never exceed 10 concurrent subagents in one
  session; every spawned subagent must own a distinct question or file slice.
- **Read-only by default**: Deep-thinking subagents do not edit repository
  files, launch GPU/cloud compute, touch sealed/blind splits, or send external
  messages unless explicitly authorized for an isolated deliverable.
- **Depth 1**: Subagents do not recursively spawn subagents (unless a top-level
  `run_workflow` script explicitly orchestrates bounded stages within the 10-agent cap).
- **Adversarial synthesis**: The parent thinker/reviewer owns final judgment.
  Explicitly pit counterexamples against proposals, record what was eliminated
  and why, and verify every cited fact against primary files before acting.

## 5. Pre-Review Peer Red-Team Gate (15-Minute Destructive Cross-Check)

When a project runs parallel workers or dual-track researchers on the same
topic, insert a lightweight **Pre-Review Peer Red-Team Gate** before sending
a major deliverable to the independent reviewer:

1. **Author completes self-gate**: Author finishes draft + automated mechanical
   audit (`0 P0 / 0 P1`).
2. **Peer 15-minute destructive red-team**: A same-topic peer (read-only, zero
   edits to author files, optionally fanning out up to 10 orthogonal read-only
   subagents) attacks the author's exact scripts with synthetic edge inputs
   (shape broadcast, empty masks, degenerate ties, missing competitors,
   `-OB` stripped asserts, clock/cleanup leaks).
3. **Patch once, submit clean**: Author fixes all confirmed P0/P1 findings in
   one clean pass and attaches the peer red-team receipt SHA to the review
   packet—eliminating avoidable reviewer rejection loops without weakening
   independent third-party sign-off.
