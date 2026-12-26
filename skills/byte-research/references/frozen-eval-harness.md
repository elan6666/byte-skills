# Frozen Custody, Blind-Audit & Evaluation Harness Standard

Do **not** re-implement data packaging, hash manifests, blind verification,
process-group timeouts, or scoring wrappers for each new model or baseline.
Repeatedly rewriting evaluation wrappers wastes review cycles on synthetic edge
cases (broadcasting bugs, stringified `None`, partial-fold reads, stale
checkpoints) instead of scientific progress.

## 1. Core Architecture: Frozen Base + Thin Model Plugin

1. **Freeze one audited harness base per project** using the reusable
   primitives in `skills/byte-research/scripts/frozen_harness.py`:
   - Atomic `0400` read-only canonical JSON anchors (`write_frozen_json` /
     `read_frozen_json`) with strict symlink and mode checks.
   - Strict schema validation (`validate_strict_schema`) rejecting `None`
     coercion, stringified booleans (`"false"`), `NaN/Inf`, and missing
     required competitors.
   - **Two-phase blind verification before scoring**
     (`two_phase_blind_verify_then_score`): verify all slot IDs, distinct
     identities, manifests, and parent hashes *before* opening any ground-truth
     label file (`label_reads == 0` on any missing slot, duplicate substitute,
     or tampered manifest).
   - **SSH-resilient process-group supervision** (`watch_process_group`):
     detached session (`start_new_session=True`), exclusive `O_EXCL|O_NOFOLLOW`
     `0400` host-local stdout/stderr logs, first-error persistence before
     diagnostics, and monotonic wall-clock cutoff with pre-accounted grace for
     `SIGTERM -> SIGKILL` cleanup.
   - **Normal vs `-OB` parity** (`assert_normal_and_optimize_parity`): verify
     identical scientific outputs when Python `assert` statements are stripped.
2. **New candidates ship thin model plugins only** (target `< 200` LOC of
   pure `fit(train_pack) -> pred` code plugged into the frozen harness).
3. **Never maintain a second label constructor or scoring script** when an
   audited project evaluator already exists; export sealed predictions `F` to
   the single canonical evaluator and verify byte-exact handoff once.
