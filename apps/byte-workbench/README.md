# Byte Workbench

[简体中文](README.zh-CN.md) · English

One pixel studio per project, including legacy view links. Select a desk for receipt times or open a document to verify its digest. The star marks the registered lead. Animation is decorative. Handoffs, tasks, evidence, sessions and history expand in place. A single project opens automatically.

A new delivery on the same task and route moves already reviewed receipts to history. All original records remain available under document handoffs. A newer delivery cannot approve an older one. Copy the short reference if shell paths do not survive text input. Use it only in the verified shared project and original conversation.

## Optional discussion rooms

[Byte Rooms](docs/rooms.zh-CN.md) lets existing Codex and Antigravity app conversations discuss a topic over HTTP MCP. The host can choose two or more participants and record minutes. Rooms are opt-in and never launch agents or change task status.

## Document handoffs

Use a [pinned document](../../skills/byte-do/references/document-handoff.md) for
a handoff on a shared filesystem. The dashboard can copy the pickup command.
Send it once through the authorized channel. A receiver claims the work and
returns a separate file. The sender checks the evidence before recording a
decision. Open a reference to verify its digest and view it as plain text.
These cooperative records neither wake an idle client nor authenticate it.
Run `node tests/handoff-bench.mjs` here to measure local file notifications
and snapshots without model calls.

Optional [session profiles](../../skills/byte-do/references/program.md) show
a model, optional effort preferences and the last dated host observation. Prepared,
on-demand and future roles do not count as active. The board does not send
requests or change models.

## Run

Requires Node.js **24.15–24.x**, the same range as the bundled Bridge runtime.
No additional npm dependencies, database setup or model calls are needed.
From the Byte repository:

```bash
bash scripts/workbench.sh
# Open http://localhost:4317 and select a project.
```

Pin a project directory, use a different port, or disable native catalog discovery:

```bash
bash scripts/workbench.sh --project /absolute/path/to/project --port 4317
bash scripts/workbench.sh --no-discovery --project /absolute/path/to/project
# Discover sessions in configured and pinned projects only
bash scripts/workbench.sh --no-project-discovery --project /absolute/path/to/project
```

Or run an isolated example office without reading real client databases:

```bash
cd apps/byte-workbench
npm run demo
# http://localhost:4318/?project=demo-office
```

The server binds only to `127.0.0.1`. Keep the process running while using the
workbench; Ctrl+C stops it. It does not install a background service or scheduler.

## Optional compute panel

Pass `--compute-config /absolute/path/compute.json` at launch. Keep this owner-only regular file (mode 600) outside the checkout. Supply an absolute `project` path and at least one of `ssh.host` (a previously trusted SSH host) and `colab` (an absolute CLI path). Optional `ssh.key` and `ssh.socket` are absolute local paths. Keep secrets out of this file. Optional `receipts` entries pair a project-relative `folder` with a display `label`.

A location such as `runs/worker*/monitor` follows up to 48 recently updated receipt folders for that worker. Only one prefix wildcard is supported, immediately before the final directory. Overlapping paths are counted once.

GPU readings are host-wide. Colab reports account totals. Check timestamps and individual job receipts for actual execution. The panel is read-only. Project updates stream via SSE.

## Task desk and project recall

**任务台** filters the loaded task window by state or words in the goal and
acceptance criteria. Open a task for participants, artifact links and event
history. Older events use stable sequence cursors; repeated pages are deduplicated.
History is scoped to that exact project, task and its delivery subjects. A plan can link to multiple execution records in its project. Open each record to inspect handoffs, receipts and evidence. Cards identify who should respond to input requests or review a reported result.

**项目记忆** searches saved project notes, lessons, coordination and the newest
5000 Bridge task summaries. Chinese substring and mixed-language conjunctive
queries work. Search returns short extracts; expand only useful entries, with
their source and SHA-256. A changed source requires searching again. Copying one
entry includes its provenance and its historical-data boundary.

This is source-backed lexical retrieval, not automatic transcript capture, AI
summarization, semantic search or automatic injection into agent chats. Sources
are reread on demand and never changed. `<private>` blocks and common credentials
are redacted before indexing; avoid storing arbitrary secrets in notes.

The same helper works from an installed `byte-status` skill, without this server:

```bash
node skills/byte-status/scripts/recall.mjs --project /absolute/project --query 'database migration'
```

[Source scope, character budgets and limitations](../../skills/byte-status/references/project-recall.md).
No new dependencies, model calls, monitors or execution authority are added.

## Status boundaries

- A recently edited catalog entry does **not** prove that its chat is running.
- An unexpired Bridge registration does **not** prove that an agent is online.
- Bridge schema 8 and 9 observations lack timestamps. A stored `running` observation is
  displayed as a historical execution record. Stale or uncertain records use
  synchronization-waiting behavior; work poses describe recorded task state.
  This version does not offer a live token stream or tool transcript.
- Transport receipt, native execution observation, result report, independent
  verification, and overall acceptance remain separate states.
- A saved supervision configuration is not evidence that the scheduler is active
  or that the remote process is alive. Existing Byte supervision still owns those
  checks; this workbench does not create or run them.
- Claude, OpenCode, DSH, Hermes, Pi and Kimi are visible when registered through
  Bridge. The selected project's native catalog also supports Codex, Zcode and Antigravity.
- Projects are scoped by canonical directory. Worktrees and different host paths
  are not silently merged into the same office.

## Local data and permissions

The adapter opens existing SQLite databases read-only and never initializes,
migrates or repairs them. It reads metadata, not full native chat transcripts:

```text
~/.codex/state_5.sqlite
~/.zcode/cli/db/db.sqlite
~/.gemini/antigravity/conversation_summaries.db
SELECTED_PROJECT/.session-bridge/{project.json,bridge.sqlite}
SELECTED_PROJECT/.byte-os/coordination/state.json
```

“Register project” only writes `~/.config/byte-workbench/projects.json` (override
with `--config /absolute/settings.json`). It does not connect a chat, grant
permissions, delegate tasks, start training, change ownership, acknowledge a
return, or create an automation. There are no agent execution endpoints.

Database queries are bounded: up to 500 chats per native catalog and 500 tasks
per project; the timeline displays recent events. Counts describe that loaded
window, not an unlimited archive. Missing/incompatible sources produce an
explicit warning or unknown state.

Artifact access requires a selected project, task ID, registered artifact index,
matching hash, allowed extension and a real path inside the project. Dotfile paths
are blocked. Text is served as plain text. Images and PDFs can be downloaded. Registered PNG and JPEG files with a matching hash can also be previewed inside the task.
The endpoint does not execute HTML, SVG or Markdown content. Cross-origin and
unexpected Host requests are rejected; the page uses no remote scripts, fonts,
analytics or assets. This is a local desktop companion, not a public server.

## Verify

```bash
cd apps/byte-workbench
npm run check
npm test

# Optional Chromium UI test, using an existing local executable:
CHROME_BIN=/absolute/path/to/chromium node tests/browser-smoke.mjs \
  --output /absolute/path/to/local-test-results
```

The browser check covers legacy links, desk selection, file verification, narrow screens and inline details. Add `--live` with the local workbench URL to test live readings. See `public/studio.js` and `public/studio-art.js` for the studio, and `lib/compute.mjs` and `public/compute.js` for read-only compute telemetry.

## Display registration, plans and collaboration

Live projects now show only explicitly registered chats. Use **登记展示会话** to
select participants, or uncheck them to remove them from display. Catalog discovery
is only a candidate picker; it grants no execution permissions.

Document endpoints do not automatically become registered desks. Plans, handoff decisions and job receipts have separate sources.

The task board records objectives, solutions, steps and acceptance criteria. Done
steps require evidence references. Progress is a count of recorded completed steps,
not independently accepted outcomes or inferred runtime progress. Native catalogs,
Bridge and workflow state remain read-only. The editable local planning/display
ledger is `.byte-os/workboard.json`, with revision checks, locking and atomic writes.

Updated Byte skills tell the current host agent to maintain enabled project plans
as discussion and work advance. This does not install a conversation watcher or
call an extra model from the web app. [Agent instructions and schema](../../skills/byte-plan/references/workboard.md).
