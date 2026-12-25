import { readProgramConfig } from "../../../../skills/byte-do/scripts/program.mjs";
export const host = "operator";
const address = /^(codex|antigravity):app:([a-zA-Z0-9_-]{1,120})$/;

// Only exact desktop addresses from the project program can be invited.
// Historical assignments, displaySessions and profiles never grant access.
export function roomRoster(root) {
  const config = readProgramConfig(root);
  const program = config?.raw ?? {};
  const people = new Map();
  function add(id, label, paused) {
    if (typeof id !== "string") return;
    const match = address.exec(id);
    if (!match) return;
    people.set(id, {
      id,
      harness: match[1],
      label: String(label || match[2]).slice(0, 100),
      paused: !!paused || !!people.get(id)?.paused,
    });
  }
  add(program.lead, program.leadTitle || "总控");
  for (const lane of program.lanes ?? []) add(lane.owner, lane.title || lane.id, lane.mode === "paused");
  for (const lane of program.pausedLanes ?? []) add(lane.owner, lane.title || lane.id, true);
  const locked = config?.status !== "active" || !!program.roundClose;
  return { people: [...people.values()], locked, lead: program.lead };
}

export const demoRoster = {
  locked: false,
  people: [
    { id: "codex:app:demo-main", harness: "codex", label: "方案设计" },
    { id: "antigravity:app:demo-peer", harness: "antigravity", label: "方法评审" },
    { id: "codex:app:demo-review", harness: "codex", label: "独立复核" },
  ],
};
