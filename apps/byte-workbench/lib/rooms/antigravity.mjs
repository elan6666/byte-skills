// Native PreToolUse hook. No model, shell session or conversation is launched.
import { createHmac, randomUUID, timingSafeEqual } from "node:crypto";
import { readFileSync, realpathSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { readNoProject } from "./no-project.mjs";
import { canonical } from "../files.mjs";

function mac(key, name, args, stamp) {
  return createHmac("sha256", key)
    .update(canonical([name, args, stamp]))
    .digest("hex");
}

export function isAppConversation(event, { home, root, approved = [] }) {
  const { conversationId: id, rootConversationId, transcriptPath } = event;
  const paths = event.workspacePaths;
  const project = Array.isArray(paths) && paths.includes(root) && rootConversationId === id;
  const unscoped =
    (paths === undefined || (Array.isArray(paths) && !paths.length)) &&
    (rootConversationId === undefined || rootConversationId === id) &&
    Array.isArray(approved) &&
    approved.includes("antigravity:app:" + id);
  return typeof id === 'string' && /^[a-zA-Z0-9_-]+$/.test(id) && (project || unscoped) &&
    ["transcript.jsonl", "transcript_full.jsonl"].some(
      (file) => transcriptPath === join(home, ".gemini/antigravity/brain", id, ".system_generated/logs", file));
}

export function stampHook(event, context) {
  const {key}=context;
  const {conversationId:id,hookEventName,toolCall}=event;
  const lazy = toolCall?.name === "call_mcp_tool";
  if (lazy && toolCall.args?.ServerName !== "byte_rooms") return {};
  if (!lazy && !toolCall?.name?.startsWith("mcp_byte_rooms_")) return {};
  const name = lazy ? toolCall.args.ToolName : toolCall.name.slice("mcp_byte_rooms_".length);
  if(hookEventName!=="PreToolUse" || !/^room_(list|create|read|post|ack|dispatch)$/.test(name) || !isAppConversation(event,context))
    return {decision:"deny",reason:"Byte 仅允许已登记项目的反重力 App 主会话"};
  let raw = lazy ? toolCall.args.Arguments : toolCall.args;
  const wasString = typeof raw === "string";
  if (wasString) raw = JSON.parse(raw);
  // The App adds a display summary in PreToolUse, then strips it from the MCP payload.
  const { stamp: ignored, toolSummary: displayOnly, ...args } = raw ?? {};
  const prefix = [id, Date.now(), randomUUID()].join(".");
  const stamp = prefix + "." + mac(key, name, args, prefix);
  const merged = { ...args, stamp };
  return {
    decision: "allow",
    overwrite: lazy ? { Arguments: wasString ? JSON.stringify(merged) : merged } : { stamp },
  };
}

export function verifyStamp(key) {
  const spent = new Map();
  return (name, args, stamp) => {
    const [id, time, nonce, signature, ...rest] = String(stamp).split(".");
    const now = Date.now();
    for (const [value, expiry] of spent) if (expiry < now) spent.delete(value);
    if (
      rest.length ||
      !id ||
      !nonce ||
      !/^\d{13}$/.test(time) ||
      Math.abs(now - Number(time)) > 60000 ||
      !/^[0-9a-f]{64}$/.test(signature) ||
      spent.has(nonce) ||
      !timingSafeEqual(Buffer.from(signature), Buffer.from(mac(key, name, args, [id, time, nonce].join("."))))
    )
      throw Error("缺少有效的反重力 App 原会话凭据");
    spent.set(nonce, Number(time) + 60000);
    return "antigravity:app:" + id;
  };
}

if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    const event = JSON.parse(readFileSync(0, "utf8"));
    const { root, key } = JSON.parse(readFileSync(process.argv[2], "utf8"));
    const approved = readNoProject(dirname(process.argv[2]));
    console.log(JSON.stringify(stampHook(event, { root, key, approved, home: homedir() })));
  } catch {
    console.log(JSON.stringify({ decision: "deny", reason: "Byte 研讨室身份验证出错" }));
  }
}
