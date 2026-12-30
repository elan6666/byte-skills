# Prose Ablation, Declarative Rules, and Precision Vocabulary

Load this reference when auditing instruction bloat, authoring `.byte-os/rules.json`,
running a blinded A/B/C instruction ablation, or configuring automatic Byte updates.

## 1. Declarative Rules Schema (`.byte-os/rules.json`)

Every rule replaces fragile prose reminders with a deterministic check. Every rule
must match at least one file (unless `allow_empty_scope: true`) to prevent
**vacuously true** passes, and should ship paired controls verified by `--verify-controls`.

```json
{
  "schema": 1,
  "rules": [
    {
      "id": "no-hardcoded-secret",
      "type": "forbidden_pattern",
      "severity": "P0",
      "scope": ["src/**/*.py"],
      "exclude_globs": ["**/tests/**"],
      "pattern": "api_key\\s*=\\s*['\"][A-Za-z0-9]{16,}['\"]",
      "replaces_prose": "Never hardcode API keys in source files.",
      "replaces_prose_markers": ["Never hardcode API keys"],
      "controls": {
        "positive_control": "api_key = 'sk_live_1234567890abcdef'",
        "negative_control": "api_key = os.environ['API_KEY']"
      }
    }
  ]
}
```

Supported rule types:
- `forbidden_pattern`: line regex; supports inline `# byte-rule-ignore:<rule-id>`.
- `required_pattern`: whole-file regex that must match.
- `max_bytes`: byte ceiling (`maxBytes`) to stop instruction docs from re-bloating.
- `json_invariant`: dotted `jsonPath` with `op` in `exists | equals | not_equals | in`.

### Mistake-Class Elimination Ladder (`correct`)

When the same mistake class appears **twice**, fix it at the highest level that works instead of adding more prose:

1. **Architecture**: give each state one owner and each task one supported path; delete dead alternatives an agent might copy.
2. **Types / schema**: make illegal states unrepresentable so bad inputs fail immediately.
3. **Rule / lint with repair hint**: enforce mechanically in `.byte-os/rules.json` or CI with an error message naming the exact fix (and prove it fails on a real past mistake via `positive_control`).
4. **Behavior test**: assert observable outcomes, not implementation trivia.
5. **Minimal prose (last resort)**: keep only irreducible judgment calls and pair each rule with whatever enforces it; delete duplicated prose beside a verified check.

## 2. Blinded A/B/C Instruction Ablation

1. Prepare snapshots for **A** (full current prose), **B** (domain-only), **C** (minimal root):
   ```bash
   python3 "$HOME/.agents/skills/byte-evolve/scripts/audit_docs.py" ablation-init \
     --project . --out .byte-os/doc-ablation/run-1 \
     --task "Representative hard task" --threshold 2.0 --replicates 3 \
     --doc-a path/to/full.md --doc-b AGENTS.md
   ```
2. Run each blinded slot on a clean commit; record `score`, `probePassed`, and `openedFiles` (leave `blind_key.private.json` unopened during judging).
3. Unblind and apply the preregistered pruning rule:
   ```bash
   python3 "$HOME/.agents/skills/byte-evolve/scripts/audit_docs.py" ablation-score \
     --run-dir .byte-os/doc-ablation/run-1
   ```
   Decision rule: start at `C`; keep `B` only if `median(B) - median(C) >= threshold`; keep `A` only if `median(A) - median(best_smaller) >= threshold`.

### Blinding Non-Negotiables (`eval.md`)

- Never put `eval`, `test`, `judge`, `experiment`, `rubric`, `score`, `compare`, `benchmark`, `candidate`, or `arena` in paths, filenames, or prompts seen by candidates.
- Write organic user prompts with no chain-eliciting cues ("list which skills you used").
- Judge outputs by sanitized labels only, never by model name; for pairwise judging, swap A/B order across two passes (counting flips as ties) and check for verbosity bias.
- Include a negative-control task when a rule or skill edit could over-trigger unrelated work.

## 3. Stale Doc Detection & Reversible Archiving

- `audit_docs.py stale-docs --project .`: flags unreferenced `.byte-os/agents/*.md`, bloated root docs (> 5 KB), conflicting paused/deprecated headers under an active `program.json`, and prose matching `replaces_prose_markers`.
- `audit_docs.py archive-stale --project .` (dry-run by default; add `--apply` to move unreferenced role docs into `.byte-os/archive/docs/<YYYYMMDD>/` with a SHA-256 `manifest.json`). Active docs referenced by `workboard.json`, `program.json`, or root docs are never moved.

## 4. Automatic Upstream Update Check

`install.sh` records `<target>/.byte-install.json` (`sourceRepo`, `remoteUrl`, `branch`, `installedCommit`).
Optional user config at `~/.config/byte-skills/auto-update.json`:

```json
{
  "schema": 1,
  "autoApply": true,
  "ttlHours": 12,
  "allTargets": true,
  "bridge": true,
  "updateApp": true,
  "appPath": "~/Applications/Byte.app",
  "relaunchApp": true
}
```

- `update_check.py check` caches results for `ttlHours` and degrades to `offline_skipped` (exit 0) when offline; also compares `Byte.app` build fingerprint (`.byte-app-build.json`) against current `tree-hash`.
- `update_check.py apply` fails closed on dirty checkouts (`dirty_repo_skipped`) and only runs `git pull --ff-only` before reinstalling and verifying with `./install.sh --check`.
- `update_check.py apply-app` runs `apps/byte-desktop/build.sh --replace <appPath>` to atomically swap the signed macOS bundle (with automatic rollback on failure) and optionally relaunch it.

## 5. High-Leverage Engineering Vocabulary (12 Terms)

Use exact terms instead of vague requests when directing AI engineering work:
- **Interaction feel**: `coyote time` (grace window after leaving boundary), `hitstop` (brief impact freeze), `impact frame` (high-contrast confirmation frame).
- **UI & product**: `perceived latency` (user-felt speed), `optimistic UI` (instant local update + rollback on failure), `graceful degradation` (core keeps working when a dependency fails), `progressive disclosure` (essentials first, details on demand), `information scent` (clear labels before clicking).
- **Concurrency & verification**: `liveness` (tasks eventually progress), `deadlock freedom` (no cyclic stalls), `linearizability` (atomic external ordering), `vacuously true` (assertions passing on empty inputs — guard with positive controls).

## 6. Hardening Checklist ("100×" Prompts)

- Profile and remove the biggest latency/token bottleneck before tuning details.
- Delete redundant code or stale prose without breaking verified behavior.
- Convert every fixed bug into a regression or property-based test.
- Surface hidden invariants and either enforce them in code or write a counterexample test.

## 7. Preregistered Gate Locks & Periodic Self-Evolution

Use `.byte-os/gate-locks/<id>.lock.json` to prevent "green engineering, broken science"
(metric denominator swaps, unequal training sets, omitted negative splits, or vacuous tests):

```json
{
  "schema": 1,
  "id": "exp-stage0",
  "claimedPassPath": "all_gates_passed",
  "metrics": [
    {"id": "ratio", "path": "zero.offdiag_to_diag_rms_ratio", "op": "lt", "threshold": 0.05}
  ],
  "parityGroups": [
    {"id": "n_train", "paths": ["model.n_train", "baseline.n_train"]}
  ],
  "requiredPaths": ["splits.hard", "splits.easy"],
  "positiveControls": [
    {"id": "poison_leak", "path": "controls.wrong_order_leak", "op": "gt", "threshold": 0.5}
  ]
}
```

Commands:
- `python3 "$HOME/.agents/skills/byte-evolve/scripts/gate_lock.py" verify --lock <lock.json> --receipt <receipt.json>`
- `python3 "$HOME/.agents/skills/byte-evolve/scripts/self_evolve.py" pulse --project . --check-update`
  (runs every `7` days by default via `.byte-os/evolve-state.json`; checks upstream Byte updates, `.byte-os/rules.json` controls, stale docs, gate locks, and prose lesson encoding).

Reference principles (`@poteto` / Lauren Tan, `poteto.fyi`):
- **Inverse Trust Pyramid**: push recurring checks down to zero-token deterministic code before LLM review.
- **Don't Automate a Bad Loop**: cheap falsification and preregistered gate locks run before expensive compute.
- **Prose → Code + Blinded A/B/C Ablation**: delete rules that do not beat simpler instructions in blind tests.
- **Bug → Test**: turn every caught failure into a permanent rule/lock/property test, not another prose reminder.
- **`correct` enforcement ladder**: fix recurring agent mistakes at the strongest layer first — architecture → types → lint with fix hint → test → docs last — and prove each check fails on a real past mistake (see `skills/byte-do/references/pstack/skills/correct/SKILL.pstack.md`).
- **Blind-eval skill edits**: validate `SKILL.md` or prompt changes with blinded comparisons before promoting them (see `skills/byte-do/references/pstack/skills/poteto-mode/playbooks/authoring-a-skill.md` and `eval.md`).
