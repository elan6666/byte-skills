// Requires callbacks supplied by an active authorized Antigravity desktop coordinator
// operating in the exact same project (never cross-project or outside-of-project).
// Deliberately contains no standalone CLI, credentials persistence, or foreground automation.

export function createConversationClient({
  address = process.env.ANTIGRAVITY_LS_ADDRESS,
  csrfToken = process.env.ANTIGRAVITY_CSRF_TOKEN,
} = {}) {
  return {
    async getConversation(conversationId) {
      if (!address || !csrfToken) throw Error("Missing Antigravity conversation service context");
      if (typeof conversationId !== "string" || !/^[a-zA-Z0-9_-]{1,120}$/.test(conversationId))
        throw Error("Invalid conversation ID");
      const res = await fetch(`http://${address}/product.v1.ConversationService/GetConversation`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Connect-Protocol-Version": "1",
          "x-antigravity-csrf-token": csrfToken,
        },
        body: JSON.stringify({ conversationId }),
      });
      if (!res.ok) throw Error(`GetConversation failed: HTTP ${res.status}`);
      return res.json();
    },
  };
}

export async function dispatchOnce({
  dispatch,
  getConversation,
  sendMessage,
  roomId,
  target,
  waitSeconds = 25,
  expectedProjectId,
}) {
  const args = { roomId, target };
  if (
    !/^antigravity:app:[a-zA-Z0-9_-]{1,120}$/.test(target) ||
    typeof expectedProjectId !== "string" ||
    !expectedProjectId.trim() ||
    expectedProjectId === "outside-of-project"
  )
    throw Error("Missing approved same-project Antigravity session");
  const { event, waiting } = await dispatch({ ...args, waitSeconds });
  if (!event) return { status: waiting ? "already-waiting" : "no-event" };
  if (
    event.target !== target ||
    event.roomId !== roomId ||
    target !== "antigravity:app:" + event.conversationId ||
    !event.ticket
  )
    throw Error("Mismatched wake target");
  const { conversationId, ticket, expires, prompt, seq } = event;
  const report = async (result) => {
    let settled = false;
    try {
      const ack = await dispatch({ ...args, ticket, result });
      settled = !!ack;
    } catch {}
    return { status: result, seq, conversationId, settled };
  };
  if (typeof getConversation !== "function" || typeof sendMessage !== "function")
    return report("unavailable");
  let conv;
  try {
    conv = await getConversation(conversationId);
  } catch {
    return report("unavailable");
  }
  const projectId = conv?.metadata?.projectId;
  const rootId = conv?.metadata?.rootConversationId;
  if (
    !conv ||
    conv.id !== conversationId ||
    !projectId ||
    projectId === "outside-of-project" ||
    projectId !== expectedProjectId ||
    (rootId !== undefined && rootId !== conversationId)
  )
    return report("unavailable");
  if (conv.annotations?.archived || conv.state?.runState !== "RUN_STATE_IDLE")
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
    const result = await sendMessage({ recipient: conversationId, message: prompt });
    if (result && !result.isError) status = "sent";
  } catch {}
  return report(status);
}
