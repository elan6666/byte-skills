# High-Trust Research Workflow Loop (Anti-Bad-Loop, Dual Compute Pool & Cross-Harness)

This guide distills recurring user principles across Antigravity and Codex into a lightweight, high-trust operating protocol for multi-session iterative research and engineering workflows.

## 1. Lightweight High-Trust Roster (Avoid Multi-Chat Overhead)

Do not add persistent sessions for ceremony. Keep the active roster minimal and purposeful:

- **Core persistent roles**:
  1. **Topic Lead / Researcher(s)**: own exploration, implementation, ablations, and honest boundary discovery inside each active topic.
  2. **Independent Reviewer / Editor**: performs adversarial scientific review against the project's frozen rubric; reviews only milestones that have already passed deterministic gates.
  3. **Thin Coordinator / Writer (Lead)**: manages compute scheduling, version registry, shared TodoList (`.byte-os/todos.json`), deterministic gate upkeep, major milestone reports to the PI, and formal manuscript drafting. Never act as a human relay forwarding noisy micro-steps.
- **On-demand Red-Team / Independent Replayer**: keep paused (`pausedLanes`) during routine iteration so it consumes zero tokens. Invoke it only before freezing a major release, before formal holdout evaluation, or to settle a decisive mechanism dispute; return it to standby immediately after delivery.
- **Pause authority**: never override an explicit user pause order on a session without the user's confirmation.

## 2. Inverted Trust Pyramid (Fix Quality Before Automating)

Never automate a loop that produces unverified code, silent fallbacks, or leaky evaluations:

1. **Deterministic zero-token gate first** (reduce prose rules and LLM-review token tax):
   - **Pre-compute (`preflight`)**: before launching any GPU/Colab job, run a fast static/AST check to block syntax errors, forbidden holdout/restricted file reads, ground-truth mask leakage, mismatched ablation step/epoch budgets, pre-fold statistic leakage, fit-process truth loading, hidden-column leakage into reference vectors, silent key fallbacks, and hardcoded `0.0` constants in unit-test receipts.
   - **Pre-review (`audit-event`)**: before sending a milestone to the independent reviewer, verify every linked script, manifest, JSON ledger, and SHA-256 hash (`0` broken links, `0` hash mismatches, `0` vacuous `pairs_checked == 0` audits, `0` mutated already-acked immutable events, and full disclosure of all primary metric columns).
   - **Self-evolving regression loop**: whenever human or independent editorial review catches a real bug or shortcut, immediately encode it as a new deterministic rule + regression self-test case so no topic repeats that mistake.
2. **Mechanical pass != scientific acceptance**: passing deterministic checks only grants entry to scientific review. Separate transport delivery, intake, execution, mechanical check, and scientific acceptance.

## 3. Unified Compute Pool (Remote GPU Servers + Authorized Colab)

Keep local Mac strictly for coordination, editing, lightweight CPU checks, and Workbench UI. Execute heavy training and evaluation on authorized compute only:

- **Remote GPU servers**:
  - Always inspect live load (`nvidia-smi`, active jobs) before launching; split GPUs across parallel topics (e.g., GPU 0 vs GPU 1) and yield politely on contention.
  - Use bounded attached waits or zero-token run watchers (`zero_token_loop.py` / `program.mjs wait`); never poll in a model loop or hang bare interactive SSH sessions.
  - Preserve shared read-only datasets; never keep unique trained weights or code solely on volatile/RAID-0 scratch storage.
- **Authorized Google Colab (e.g., Colab Pro+)**:
  - Treat Colab as a first-class elastic compute tier whenever the user has authorized Colab compute for the project.
  - **Strict data boundary**: upload **DEV-ONLY** slices, public scripts, or synthetic fixtures only. **Never upload formal holdout sets, restricted/embargoed datasets, private credentials, or unapproved raw data** to Colab or Drive.
  - **Provenance & integrity**: record runtime tier (`colab:<gpu-type>`), exact input bundle SHA-256, script SHA-256, downloaded artifact SHA-256, and zero-holdout sentinels in the event report and version registry.
  - **Auth & CAPTCHA rule**: operate Colab through approved browser/automation paths without bypassing logins, quotas, or CAPTCHAs; pause for the user if interactive authentication is required.

## 4. Cross-Harness Collaboration (Antigravity, Codex & Workbench)

- **Single shared TodoList**: track cross-chat and cross-harness tasks in `.byte-os/todos.json` (mirrored to `.byte-os/TODO.md`) via `node "$HOME/.agents/skills/byte-do/scripts/todo.mjs"`. Sync with native checklists (`update_steps` in Antigravity, `update_plan` in Codex) and inspect via Byte Workbench.
- **Document-first handoffs**: exchange immutable event files (`events/<id>.md`) and concise notifications with exact paths and SHA-256 prefixes instead of pasting huge logs.
- **Immutable events & race-free `ack`**: never edit an already-acknowledged event file in place (write a new patch/revision event instead). Before calling `program.mjs ack`, confirm the file SHA-256 has stabilized so the author is not mid-write.
- **Cross-app Codex delivery & visual steer**: when delivering messages into a live Codex desktop thread, use official async bridge delivery (`byte-bridge`) for data handoffs, and whenever desktop GUI interaction or mid-turn **Steer** confirmation is needed, prefer **visual Computer Use (screenshot → inspect live UI state & button coordinates → click/steer → screenshot verify)** over blind AX switching. Never resend an already-queued message.
- **Continuous loop until goal (`Branch STOP != Project Halt`)**: when an authorized long-running research goal has not yet reached its target bar (e.g., top-conference Oral quality), an editorial `STOP` on one falsified branch must **not** halt the whole topic or bounce back to the PI for an A/B menu. Immediately feed the falsified boundary + fresh external research (e.g., automated web/Deep-Research retrieval, auto-collected by the coordinator rather than left uncollected in a browser tab) + auxiliary researcher proposals into the independent editor to lock the next structurally distinct, higher-leverage direction and resume execution automatically. Only stop on explicit user pause, budget exhaustion, or verified goal attainment.
- **Optional cross-harness quota balancing (Opt-in, default OFF)**: keep `quotaBalancing.enabled` set to `false` (disabled) by default in `.byte-os/program.json` so routine projects follow fixed role boundaries without cross-harness quota checks or task rerouting. Only when the user explicitly opts in (`quotaBalancing.enabled: true` with an optional `reserveFloorPct`, e.g., `10`), dynamically tilt heavy implementation, standalone repo builds, multi-hypothesis matrix design, and remote server execution toward whichever harness currently holds higher remaining quota (e.g., Codex vs Antigravity), keep the lower-quota side ultra-thin, and pause quota-consuming tasks on a harness once it reaches `reserveFloorPct`. Combine with batched multi-experiment matrices (2–3 orthogonal hypotheses per turn) to cut round-trip token overhead.

## 5. Versioning, Full-Coverage Rigor & Honest Stopping

- **Linear version registry**: freeze the baseline reference permanently and assign monotonically increasing version numbers (`R6.1 -> R6.2 -> R6.3` or `v0.1 -> v0.2`) to every formal method iteration in a central `version-registry.md` with comparable columns (scenarios, metrics, deltas, artifact SHAs, verdict).
- **Full dataset & multi-axis fairness**: never cherry-pick a handful of conditions or favorable slices. Always report exact total condition counts, coverage ratios, matched splits/information/budgets, both full-feature and top-differential axes (e.g., All-Gene + `DEG100`), split-half theoretical bounds, and tail-harm metrics alongside strong simple baselines and correspondence-breaking controls.
- **Fast honest stopping**: when strong controls or counterexamples falsify a claim, retract the overclaim immediately, preserve the validated boundary, and pivot or stop instead of grinding in a local fine-tuning loop.
- **Holdout custody**: keep all formal holdout sets and embargoed external datasets 100% sealed until explicit written user authorization; validate formal entrypoints end-to-end on isolated synthetic fixtures first.

## 6. Concise Milestone Reporting to the User (PI)

- **No noisy micro-updates**: report only on verified stage milestones, critical risk interceptions, or decisions requiring user sign-off.
- **Plain-language 3-part structure (separated by topic)**:
  1. **Zero-jargon context**: briefly explain in plain language what was tested and why it matters.
  2. **Compact comparison table**: version number, scenario, core metrics, observed performance, and review verdict.
  3. **What changed & decision needed**: bulleted improvements/retractions per version plus concrete next-step choices (if user input is needed).

## 7. Stall Self-Diagnosis, Self-Evolving `AGENTS.md` & Byte Synergy

Do not wait for the user to notice slow progress or recurring failures. Couple the project's `AGENTS.md` with Byte's deterministic runtime as a self-evolving loop:

1. **Stall & recurrence triggers (automatic diagnosis)**:
   - If a topic shows `< 2` points improvement across **2 consecutive review cycles** or repeats the **same class of review flaw twice**, pause incremental tweaking immediately and diagnose the root cause:
     - *Engineering/verification gap* (e.g., forked DEV vs formal scoring paths, missing destructive property tests) → encode a new deterministic rule + regression case in `.byte-os/research-trust-gate.py`.
     - *Scientific ceiling / local optimum* → trigger a V6.3 proposal-level pivot with independent editorial critique (Q/N + closest prior art) and designated strategic direction decision-maker before spending more GPU hours.
     - *Compute or cross-harness friction* → automate recovery (e.g., VPN/SSH repair or authorized Colab DEV-ONLY offload) rather than retrying manually.
2. **Keep `AGENTS.md` thin while code gates grow thicker**:
   - Treat `AGENTS.md` as a living, concise pointer charter (active roster, decision authority, stall triggers, and pointers to Byte state/tools).
   - Every time a prose rule is successfully lowered into a deterministic gate or CLI tool, prune the redundant prose from `AGENTS.md` to minimize Rules Token Tax.
3. **Evolution ledger & upstream skill sync**:
   - Log each system upgrade (`symptom -> root cause -> artifact changed -> verification`) in `.byte-os/system-evolution-log.md`.
   - Upstream validated, project-agnostic improvements into `/byte-workflow` and sync across active harnesses (Antigravity + Codex) with full unit-test verification.
