# Learning during ordinary work

The assistant owns this follow-through. Never ask the user to run a retrospective. Keep it internal unless a result, trade-off or limitation matters. A useful improvement can come from an unexpectedly good outcome as well as a failure.

| Lens | Decision and action | Check |
|---|---|---|
| Single-loop learning | Verify the actual outcome the user needs. Correct the deliverable in the same task. | Use real inputs, rendered output or user acceptance when available. |
| Double-loop learning | Identify the hidden premise, missing information, handoff, incentive or measure behind the result. Test a simpler or better method. | Replay the original difficulty and a case where the change should leave behavior intact. |
| Systems thinking and co-evolution | Trace upstream sources and downstream users of the changed contract. Repair the relevant entry, script, skill, example, test and installation together. Remove superseded work. | Exercise the path the user actually enters and an unaffected path. Record limitations on dynamic routes. |
| Meta-learning | Did the method transfer on another task? When it fails, ask why the earlier check passed. Improve the trigger, test, scope, distribution or rollback. | Compare like tasks using the original outcome plus cost or false alarms. Retire ineffective rules. A new file, quiet period or green self-test alone cannot establish transfer. |

## During a task

Use existing relevant lessons before acting. On correction, rework, repeated friction, a failure, a cheaper success or an uncovered gap, resolve the current need and test the cause. Where authorized, make the smallest reversible improvement directly in the maintained source and verify its use. A removed step, corrected default, runnable check, example or better skill may suffice. Keep a local preference local. Put portable mechanisms in the owning shared tool, domain knowledge in a domain skill and private facts only in that project. Do not make every lesson a Byte rule. Never change user goals, lower scientific or safety standards, patch vendor files, promote private context, or expand permissions. Respect requests for read-only work, planning, pause or narrow edits. Don't turn speculative ideas into permanent policy.

Consider the whole affected system even for small fixes. Check producers, callers, public contracts, negative cases, installed copies, old paths and monitoring. Review only relevant surfaces. For trusted source checkouts, `python3 -B ~/.agents/skills/byte-evolve/scripts/impact.py --project . skills/example/SKILL.md` lists likely direct and transitive consumers of a tracked or unignored source under the supported source directories. It reads source text, never executes project code, and cannot see every indirect or out-of-tree dependency. Inspect generated copies and installed entry points separately. Do not run it on private datasets. Skip this helper when the dependency is already clear.

## Transfer across situations

- Writing and teaching. A reader fails before the first example. Test their presumed starting knowledge, introduce the object's role, and read the summary in isolation. Preserve diagnostic codes for a specialist.
- Software and data. A fix works on sorted rows. Question whether order is an identifier, test a permutation and duplicate keys, then check the exporter and its consumers.
- Product and operations. A faster queue hides abandoned jobs. Compare all requests, timeouts and cost before changing the default. Keep the previous path for cases that still need it.
- Research. A stronger average hides a changed denominator. Correct the claim, test the reporting utility and check that tables, plots and handoffs use the same population.
- Creative work. If a legible desktop layout breaks on mobile, adjust the layout source, export and preview sizes together. Leave unrelated brand choices alone.

## Compare methods during real work

The assistant handles this without a manual invocation. At a meaningful decision, check relevant local `learning.py status` results if present. `methods` returns all groups when the compact view omits a relevant case. Match by task structure, stakes, evidence quality and constraints. Prioritize a credible counterexample over a high success count. Direct execution is always available. If the evidence does not transfer, ignore it.

For a measurable comparison, use the real outcome metric and a credible baseline on equivalent inputs. Fix any tolerance before inspecting the result. Check other important outcomes such as correctness, rework and cost. If authorized to keep local evidence, use `python3 -B ~/.agents/skills/byte-evolve/scripts/learning.py observe --proof checks/comparison.json` when a verified check yields data like this illustrative record.

```json
{"methodOutcome":{"task":"import-b","case":"unordered-join-v1","methods":["invariant","counterexample"],"metric":"wrong-rows","direction":"lower","baseline":8,"observed":0,"tolerance":0,"checksPassed":true}}
```

When using Byte Workflow, include a verified `methodOutcome` in the existing project-local `step_result` receipt. A successful `advance` records it after the transition, including an accepted measurement of a worse result. Skip the separate observe command. A failed step, retry, opt-out or ordinary completion adds no measurement. A measurement error never alters workflow acceptance.

Use sanitized project-local labels, with `[]` for direct work. The case identifies the comparison including its baseline, units, input regime and protocol. Use a different case for changed conditions. Method labels are open-ended. A changed method can have a versioned label. Describe a sequence as one label if order matters. Never store prompts, private reasoning, secrets, customer identifiers or raw samples. Leave evidence and the ledger out of Git. Skip writes during read-only work.

The command binds each task to one local proof. It compares finite values in the indicated direction. A failed guard counts as a regression even if the headline improved. Changes inside tolerance remain unclear. Preserve failures and ties. Check that the measurements and controls are real before recording them. A hash cannot prove validity. For qualitative evidence, use the correction and later assessment below. Never invent measurements.

The next relevant task receives evidence for that case and exact combination. No component gets separate credit. Retest promising combinations on fresh work, investigate relevant regressions and narrow or retire failed approaches. New evidence may change the choice at any time. Counts are observations, never causal proof, global priorities or automatic permission. Generalize a validated improvement through the maintained method within authorized scope. Ordinary tasks need no extra record.

## Optional local evidence for changes worth revisiting

Use the project or skill source that owns the change. For a meaningful cross-task improvement, record a small sanitized receipt where local state is allowed. When reusing a skill with its own checkout, check its local ledger there too. Check `status` for relevant pending keys, then `show --key KEY` for the expected outcome. Program entry (including cache), todo transitions, accepted workflows and evolution pulses surface short summaries. Reopening work is a cue to check the reason. When a matching later task supplies evidence, assess the result before finishing. No matching task means no claim of improvement. Ordinary one-offs need no new files or ceremony.

```sh
L="$HOME/.agents/skills/byte-evolve/scripts/learning.py"
python3 -B "$L" status
python3 -B "$L" apply --key stable-id --task import-a --scope skill --change scripts/join.py \
  --assumption "Rows arrive in the same order" --expect "Pair by key after shuffle and reject duplicates" --proof tests/test_join.py
python3 -B "$L" show --key stable-id
python3 -B "$L" assess --key stable-id --revision 1 --task import-b --result helped --proof checks/second-import.json
```

These illustrative paths must be real relative files in the owning checkout. `apply` records an already implemented change, it cannot edit skills. Hashes bind files, the assistant must inspect the evidence and run relevant checks. Use distinct task IDs and new evidence. `unclear` makes no upgrade. `regressed` reopens a review even after success. Fix or narrow the method, then record the new revision. Use `retired` after deliberately dropping an ineffective change. Inspect the original and new counterexamples before modifying the learning mechanism itself. End recursion when the outcome is verified and no actionable gap remains.

The local ledger is `.byte-os/learning.json`. Keep it private, out of Git and free of sensitive text. Scope labels never copy evidence between projects. No background training, remote calls, unsupervised rewriting, cron or extra agent. Project overlays can disable the automatic learning cue with `skillHooks.disabled: ["byte-evolve:learn"]`. A broken ledger never blocks delivery.

For personal clients that should also use this approach outside explicit Byte calls, the checkout offers `python3 scripts/learning_defaults.py install codex antigravity claude`. Select the intended clients only. Use `check` or `remove` in place of `install` to verify or undo the managed block. Normal skill installation leaves global instructions alone. Clients read instructions on their own schedule.
