---
name: byte-discuss
description: "Explore a Byte project decision or run event-driven autonomous multi-agent seminars synced to Byte Desktop."
---

Only for an actionable follow-up in an enabled Workbench, reuse or establish [entry registration](../byte-do/SKILL.md#activate-the-project-at-entry).
Keep a discussion-only or read-only request within its requested scope.

# Byte Discuss

Help the user settle the decision. Challenge weak assumptions, compare
alternatives that change the tradeoff, and recommend a direction with
reasons. Ask only about unresolved choices that materially affect the
outcome. Use [Brainstorm](../byte-brainstorm/SKILL.md) or
[Research](../byte-research/SKILL.md) only if the decision benefits from it.

Keep discussion-only requests free of writes. An idea grants no authority
to implement or dispatch work. When explicitly saving a decision, use
the existing project record. In an enabled [board](../byte-plan/references/workboard.md)
reuse the task ID, keep unresolved choices visible and leave proposed
steps pending.

## Event-Driven Autonomous Seminars

Never run seminars on a fixed wall-clock schedule. Open or join a seminar only
when a real inflection point happens (repeated `HOLD`, statistical/method pivot,
sealed milestone handoff, or explicit `SEMINAR_REQUEST:` / `needs_seminar: true`
in a lane artifact):

```bash
python3 -B scripts/seminar_ctl.py evaluate --project <root> --json
python3 -B scripts/seminar_ctl.py open --project <root> --actor <lane> --title "..." --members lead <peer> --trigger decision_pivot --opening "..."
python3 -B scripts/seminar_ctl.py reply --project <root> --room <roomId> --actor <lane> --text "..."
python3 -B scripts/seminar_ctl.py close --project <root> --room <roomId> --summary "..."
python3 -B scripts/mount_rooms_mcp.py --project <root> --apply
```

Every participant speaks only from its own verified session/evidence; never
fabricate replies on another agent's behalf. Rooms mirror atomically to
`.byte-os/seminars/` and Byte Desktop's live `rooms.sqlite`.
