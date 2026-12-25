// Requires callbacks supplied by an active authorized Codex desktop coordinator.
// Deliberately contains no standalone transport, credentials, cli or desktop automation.
import { existsSync, realpathSync } from "node:fs";

function normalizePath(p) {
  if (typeof p !== "string" || !p.startsWith("/")) return null;
  try {
    return existsSync(p) ? realpathSync(p) : p.replace(/\/+$/, "") || "/";
  } catch {
    return p.replace(/\/+$/, "") || "/";
  }
}

export async function dispatchOnce({
  dispatch,
  readThread,
  sendToThread,
  roomId,
  target,
  waitSeconds = 25,
  expectedProject,
}) {
  const args = { roomId, target };
  if (
    !/^codex:app:[a-zA-Z0-9_-]{1,120}$/.test(target) ||
    typeof expectedProject !== "string" ||
    !expectedProject.startsWith("/")
  )
    throw Error("Missing approved local session");
  const { event, waiting } = await dispatch({ ...args, waitSeconds });
  if (!event) return { status: waiting ? "already-waiting" : "no-event" };
  if (
    event.target !== target ||
    event.roomId !== roomId ||
    target !== "codex:app:" + event.threadId ||
    !event.ticket
  )
    throw Error("Mismatched wake target");
  const { threadId, ticket, expires, prompt, seq } = event;
  const report = async (result) => {
    let settled = false;
    try {
      const ack = await dispatch({ ...args, ticket, result });
      settled = !!ack;
    } catch {}
    return { status: result, seq, threadId, settled };
  };
  if (typeof readThread !== "function" || typeof sendToThread !== "function")
    return report("unavailable");
  const address = { threadId, hostId: "local" };
  let thread;
  try {
    thread = await readThread(address);
  } catch {
    return report("unavailable");
  }
  const expected = normalizePath(expectedProject);
  const actual = normalizePath(thread?.cwd);
  if (
    !thread ||
    thread.id !== threadId ||
    thread.hostId !== "local" ||
    !expected ||
    actual !== expected ||
    thread.kind !== "codex"
  )
    return report("unavailable");
  if (thread.archived || thread.archivedAt || !["idle", "notLoaded"].includes(thread.status?.type))
    return report("busy");
  let ready = false;
  try {
    ready = Date.now() < expires && !!(await dispatch({ ...args, ticket, checkOnly: true }))?.ready;
  } catch {
    ready = false;
  }
  if (!ready) return report("unavailable");
  // Point of no automatic retry: a failed transport response need not mean the send failed.
  let status = "unknown";
  try {
    const result = await sendToThread({ ...address, prompt });
    if (result && !result.isError) status = "sent";
  } catch {}
  return report(status);
}
