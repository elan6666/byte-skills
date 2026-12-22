# Observe external jobs and handoffs

Prefer a native attached wait when it covers the run. Use `wait-run` for
structured receipts, detached processes or progress checks without model
polling. A watcher consumes no model tokens while observing. A model invoked
to handle an alert still consumes tokens. Verify the host's return path
before ending a turn. Process exit alone cannot establish chat resumption.

Keep the existing owner, run identity and permissions. Use the approved
project route for remote work. Monitoring grants no authority to launch
jobs, change permissions, install services or contact other chats.

## Register and watch a real run

For an actionable long job, verify the run, PID and paths in the owning
runtime. Use the project directory shown in Workbench. A linked worktree may
record technical evidence in its own checkout while the display uses the
primary project directory. Byte entry activation prints that directory.

```bash
python3 -B ~/.agents/skills/byte-workflow/scripts/zero_token_loop.py wait-run \
  --project /absolute/workbench/project --run-id RUN_ID --attempt 1 \
  --owner-session codex:EXACT_CURRENT_THREAD --gpu 0 \
  --host user@server --pid 12345 \
  --start-ticks VERIFIED_LINUX_START_TICKS --command-sha256 VERIFIED_COMMAND_SHA256 \
  --log-file /data/project/run/train.log --done-file /data/project/run/result.json \
  --expect-json '{"run_id":"RUN_ID","status":"evaluated"}' \
  --progress-file /data/project/run/progress.json --stall-timeout 2400 \
  --interval 60 --timeout 10800
```

Registration merges this attempt into the project's `.byte-os/active-runs.json`.
Reusing a run ID for a distinct process requires its own attempt number. A
completion file can be checked against the expected top-level fields. Exit
without a required receipt is a failure. Transport errors and a stalled
progress file return their own observations and leave the job running.
The Workbench links terminal observations to a local evidence receipt.
Pick a real progress file and timeout appropriate to the stage. Avoid a
heartbeat log that continues changing while the job makes no progress.

In a single chat, let the current turn wait on this bounded command, then
validate the terminal receipt and take the next authorized step. Confirm
actual native wake delivery before relying on a client to resume after its
turn ends. A directly attached wait owns its event return. The background
tick leaves that return to the waiter. For cross-chat delivery, follow
Byte Bridge's verified handoff workflow.

## Other observation routes

- `wait-signal` waits for configured files. Use it when the recipient can
  stay attached. For authorized cross-chat delivery, preserve the project's
  verified route. See [Bridge](../../byte-bridge/SKILL.md).
- `post` and `board` share numbered messages and reader cursors for teams
  already using this board. Inspect the relevant subcommand's `--help`.
- `tick` checks unverified manifests, registered jobs and team inactivity.
  It skips paused outcomes and jobs owned by `wait-run` for alert delivery.
  Activity timestamps are hints. Verify the actual task before resuming.
  A dry run suppresses delivery but may inspect configured remote jobs.

## Optional scheduled observation

Only for explicitly requested scheduled monitoring and authorized delivery
to a verified session, choose a single driver. Check for an existing config
first. `init` writes `.byte-os/loop-config.json` and replaces any prior config.
For a new project using the manifest convention below, for example

```bash
python3 -B ~/.agents/skills/byte-workflow/scripts/zero_token_loop.py init \
  --project "$PWD" --lead "codex:EXACT_THREAD_ID" --watch-dir .byte-os/returns
python3 -B ~/.agents/skills/byte-workflow/scripts/zero_token_loop.py tick \
  --project "$PWD" --dry-run
```

The default patterns are `*-steer-input.json` and `*-mentor-verified.json`.
`--retro-every N` enables an optional review suggestion every N successful
manifest notifications. Zero disables it. Existing positive settings remain
in effect. The optional `init --install-launchd` installs a macOS LaunchAgent
and requires authorization for that persistent change. Verify its actual
target, stop condition and delivery before relying on unattended operation.
