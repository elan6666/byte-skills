# Arena, Interrogate, and Zero-Waste Cross-Chat Closure

Harness-agnostic multi-model patterns adapted from `pstack` for Antigravity,
Codex, and any independent desktop/CLI sessions.

## 1. Arena (Parallel Competition + Cross-Judge + Grafting)

Use when a single attempt at a non-trivial design, proof strategy, or artifact
would lock in the wrong shape:

1. **Frame**: state the exact deliverable and derive 3–6 gradeable rubric
   criteria (kept from candidates so they optimize for the task, not the rubric).
2. **Fan out**: launch N independent candidates (different model families when
   available) in isolated output paths/worktrees with the exact same prompt and
   grounding. Ask each for its artifact plus a brief rationale listing rejected
   alternatives.
3. **Cross-judge**: have a read-only judge from a *different* vendor than the
   parent score candidates by sanitized label only (never model name) and
   recommend a base.
4. **Pick a base**: read every candidate end-to-end, compare criterion by
   criterion against the cross-judge verdict, and select the cleanest, most
   extensible base.
5. **Graft**: hand-integrate the strongest 1–2 ideas from losing candidates so
   one coherent mental model remains (never mechanical copy-paste).
6. **Verify**: run real checks on the merged artifact before accepting it.

## 2. Interrogate (Execution-Proven Adversarial Review)

Use to stress-test code, experiment scripts, or critical designs before freeze:

- Give independent adversaries the scope, plain-language intent, and one rule:
  **only findings proven by an actual run survive**.
- Require each surviving finding to carry the exact command, real output, and
  expected output. Drop pure style, naming, hypothetical risks, or unexecuted
  claims.
- Re-run every reported command yourself to confirm, merge findings sharing a
  root cause, and keep every verified bug (do not pick only one reviewer's list).

## 3. Zero-Waste Cross-Chat Closure

Never lose a review score, counterexample, peer idea, or 3-line feedback hook
between chats:

1. **Decompose and register**: when an event arrives (e.g. editor `ED-*` review,
   peer critique, or execution-side feedback), record each distinct score,
   counterexample, and actionable suggestion into `.byte-os/decisions.tsv` via
   `byte-workflow/scripts/decision_log.py register-feedback` with an explicit
   `source` key and `owner`.
2. **Route with pointers**: send concise `byte-bridge say` / `send_message`
   pointers naming the exact event path, SHA-256, and required closure items.
3. **Close with proof**: when the owner responds, append a `resolve` row
   sharing the same `source` and status
   `adopted | deferred_slow_track | rejected_with_reason` plus an evidence
   pointer. Never edit or delete prior ledger rows.
4. **Gate before sealing**: run
   `decision_log.py verify --file .byte-os/decisions.tsv --project . --fail-on-open`
   before finalizing a milestone or paper so no feedback silently slips through.
