# Project continuity

Use only for a user-authorized ongoing project. Keep roles, goals, compute
limits and completion criteria in the project. Each independent workstream
has a designated owner, an original handoff and its own directory. For example

```json
{"version":1,"status":"active","objective":"Verify the release","lead":"alpha:app:a",
 "policy":"notes/limits.md","lanes":[{"id":"compat","owner":"beta:app:b",
 "title":"Compatibility","handoff":"compat-1","requestSha256":"<prepared file SHA-256>",
 "dir":"notes/compat"}]}
```

Store this in `.byte-os/program.json`. Set status to active, paused or complete.
When the user changes the lead, preserve ongoing lanes and their claims by
setting each existing lane's `handoffFrom` to its verified original issuer.
Without this field the current lead must have issued the request. Keep the
original owner and hash unchanged. Only the current lead can acknowledge
events. New requests use the new lead by default.
Put stop conditions, scope, external dependency ownership and recovery
instructions in the policy file. Recheck user instructions and live work
before acting. Changing owners requires a verified handoff. The files prove
cooperative state only. They cannot authenticate people or grant permissions.

Optional chat settings belong in that same file. Fix the model per native
session and select effort at a work boundary. For example, add these fields

```json
{
  "sessionProfiles": [
    {"owner":"alpha:app:a","model":"Model A","aliases":["Coordinator"]},
    {"name":"Second reader","mode":"on_demand","model":"Model B","levels":{"light":"Research","standard":"Research","hard":"Research"}}
  ],
  "sessionReadbacks": {
    "alpha:app:a":{"model":"Model A","effort":"high","at":"2026-01-05T09:00:00Z"}
  }
}
```

Bind an owner only after checking the native identity of the lead or lane.
Aliases match todo owners exactly, ignoring spaces and case. A named slot
without an owner (`planned` or `on_demand`) is a note and never receives
work. Record only a host-confirmed model and effort with the time observed.
Omit unavailable observations. Check `program.mjs status` for drift before
handoff. The display compares a dated snapshot, never changes host settings
and does not watch, start, or message a chat.

`program.mjs profile --session alpha:app:a --difficulty hard` previews a single
turn. Omit `levels` to leave reasoning effort to the session. This produces
no effort override or change request, even when a readback exists. If a project
explicitly specifies all three levels, a coordinator can use the returned Codex app options
with an already authorized native message after checking the host, session,
claim and current work. A prepared handoff has not been taken. Never send a
dummy message to switch effort. If the host cannot change effort, retain
the actual setting and report the gap. A snapshot is historical.

- At entry use `activate.mjs --surface app` or the verified CLI surface.
  From the project root, `node "$HOME/.agents/skills/byte-do/scripts/program.mjs" status`
  reads all lanes. A missing, changed or mismatched reference requires inspection.
- Each owner keeps a compact `current.md` in their directory with the next
  action, prior results and any external run handle. Persist a material change
  or dependency once in `events/<id>.md` using a fresh lowercase slug and
  atomic publication. Mixed-case ASCII IDs are preserved. Names differing only in case conflict within a lane. Use authorized native delivery to point the recipient
  to this exact event. Continue other authorized work without waiting on review.
- For a multi-write event, finish and check `events/.draft-<id>.md` in your lane.
  A dot-prefixed file stays outside the inbox. Run
  `program.mjs emit --session beta:app:b --lane compat --id <id> --hash <draft SHA-256>`
  from the project root. It publishes the exact checked bytes in one step,
  preserves the draft, and refuses to replace an existing event. An owner can
  remove their temporary draft after verifying the returned digest. On an
  interrupted return, check `status` before retrying. An event hash covers the
  document only. Check referenced artifacts separately.
- The coordinator reads the evidence and records the actual disposition with
  `program.mjs ack --session alpha:app:a --lane compat --id <id> --hash <event SHA-256> --decision "<decision>"`.
  This creates `receipts/<id>.md` once. Acknowledgment does not approve the
  referenced work. Review the initial handoff separately.
- `program.mjs wait` is an optional attached, single-use file event wait.
  It checks existing unresolved work before waiting and after subscribing.
  It never wakes a closed host. There is no background timer or model call.
  After interruption read status first, verify the original run and resume only
  the outstanding action. Never treat a missing receipt as permission to rerun.
