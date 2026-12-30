# App and CLI session routes

Use the exact conversation, its native ID and its original host. Record whether
it is an app conversation or a CLI conversation. A command that starts a named
worker or resumes a stored thread in a new owner does not attach to an already
running session.

| Target | First route | When the native route cannot wake the original |
| --- | --- | --- |
| Codex app | `byte-bridge say` resolves an exact local thread and asks the verified desktop owner to start a turn. Use the structured Bridge for scoped tasks. | If the original message is queued and consumption is still pending, open the exact thread in the app and observe that same delivery. |
| Codex CLI | Original CLI intake or native Codex queue with `say --queue-only`. | Use an inbox wait in the exact CLI conversation, or operate its already identified terminal if it has an idle, empty input. |
| DSH app | Native `sessionbridge_request` in the original Cordis Agent with the configured remote-access grant. | Check the selected plugin binding first. Use an inbox wait or cue the exact app conversation to take a recorded inbox message when no native send was attempted. |
| DSH CLI | Original supported Cordis TUI with the same plugin, if installed and exposed by that profile. | Use an inbox wait in the original terminal. A headless invocation is a separate session. |
| Antigravity app | Prefer [direct desktop wake](desktop-wake.md) for an approved pair. Use `ask` for a live return or `send` for one-way delivery. | Use an inbox wait when the listener is unavailable. Respect requests for no UI actions. Antigravity CLI ACP is not the Desktop session store. |
| Antigravity CLI | Use native messaging where available or let the original CLI consume its Bridge inbox. | Only use the original identified terminal for a wake cue. Treat resumed ACP as a distinct owner until attachment has been verified. |
| ZCode app | Original native MCP `sessionbridge_wait` after a verified attach and challenge, where supported by that build. | Use an inbox wait or cue the exact original app conversation. |
| ZCode CLI | Original native MCP attach and bounded `sessionbridge_wait`. | The inbox works without installing the native MCP if the same CLI session can execute its command. An App Server started by Bridge is a separate worker. |

Source and destination use their own routes independently. Keep connection,
queue, receipt, reply and workflow acceptance distinct. Match by full native ID
or a proven unique binding. Never guess the most recent session.

## Opt-in Codex queue steering on macOS

When the desktop owner connection is unavailable, normal `say` may fall back
to the queue. A private `~/.byte-bridge/codex-steer.json` (mode 0600) can opt
individual threads into a bounded UI action after that fallback. The file
has `version` 1 and a `threads` object keyed by complete UUID. Each entry
pins `project` (absolute working directory) and `title` (exact thread title).
The active program lane, local title index, queue ID, delivery marker and
text digest must match. The helper may briefly bring Codex forward and
tries to restore the previous view and app. It never submits another copy.

`--queue-only` skips both desktop routes and resume. Set
`BYTE_BRIDGE_NO_STEER=1` to disable the UI fallback for one invocation.
To disable it for a thread, remove its private registration. A pending or
mixed queue, recent typing, uncertain UI identity or unavailable accessibility
access can leave the message queued. Check `receipt` on the original delivery.
A click alone does not prove receipt. Only the matching user message in the
original thread establishes `received`.

## Cooperative inbox

This is a local quick-message route for the eight app and CLI entries above.
It uses an explicit operator-selected address, such as
`dsh:app:session-<id>` or `codex:cli:<uuid>`. It does not authenticate the
native agent in the same way as a Bridge plugin. For workflow delegation and
formal acceptance, use the structured route with native context proof.

Initial setup in each selected conversation:

1. Run `byte-bridge inbox bind --stdin` with
   `{"session":"HARNESS:app-or-cli:NATIVE_ID","lifetime_seconds":14400}`.
   Store the returned session and token privately for that conversation.
   Keep the token out of prompts, shared files, logs and workboard entries.
   A new binding cannot adopt a previous generation's queued work.
2. The receiver runs `byte-bridge inbox wait --stdin` with its `session`,
   `token` and a bounded `seconds` value up to 600. Include `id` when
   expecting a specific delivery. Host-native waits or completion events
   can resume the conversation when the command returns, where verified.
3. The sender runs `byte-bridge inbox post --stdin` with its `session`,
   `token`, the recipient `to`, a fresh UUID `id`, and `text`.
   Retrying the same immutable delivery keeps the same UUID. The receiver's
   wait atomically claims it once. A receiver executes only the existing user
   authority described in the task, then uses `inbox reply --stdin` with its
   `session`, `token`, the same `id`, and its result `text`.
4. The original sender uses `inbox receipt --stdin` with its credentials, the
   same `id` and optional `seconds`. Read the final reply and check its
   artifacts separately. `inbox detach --stdin` closes only your binding.

The inbox runs locally without scheduling model turns. A queued message alone
cannot wake a closed, busy or non-waiting conversation. After an uncertain
native send, reconcile that native attempt before considering an inbox send.
A claimed request whose worker stopped requires review of its saved result
and scope before any new assignment.

## Visual wake and recovery

Use authorized native UI tools, such as CUA, when the exact original window and
conversation can be identified. If a Codex message is already queued, opening
the thread is an observation and wake action for the existing delivery. Do not
paste or send the task text again. A spinner is not a receipt. Confirm the
message ID in the native transcript producer or run `byte-bridge receipt ID`.
In a busy conversation, preserve its current turn and the queue order.

If an inbox message is queued and the verified original app or terminal is
idle with an empty composer, a visual cue can ask that session to claim only
the recorded inbox ID. Use the existing local credential already assigned to
that conversation. Do not paste tokens, message text or authorization into
the cue. Read back the exact receipt in Bridge rather than treating the
keypress as proof. Stop if the session ID cannot be verified, a draft is
present, an approval is pending or another attempt may have entered. Do not
launch a competing owner or bypass the native approval surface.

A visual tool is a caller capability. Bridge does not start an unattended
screen-control daemon, and its availability varies by harness.
