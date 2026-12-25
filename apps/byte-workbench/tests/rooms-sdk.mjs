// Optional interoperability check using the SDK pinned by Byte Bridge.
// Host events are fixtures. No desktop sessions, real projects or models are opened.
import { createRequire } from "node:module";
import { randomUUID } from "node:crypto";
import { once } from "node:events";
import { spawnSync } from "node:child_process";
import { mkdirSync, readFileSync, realpathSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";
import assert from "node:assert/strict";
import { createWorkbench } from "../server.mjs";
import { hash } from "../lib/files.mjs";
import { dispatchOnce } from "../lib/rooms/codex-dispatch.mjs";
import { dispatchOnce as agDispatchOnce } from "../lib/rooms/antigravity-dispatch.mjs";

const require = createRequire(new URL("../../../packages/byte-bridge/package.json", import.meta.url));
const { Client } = require("@modelcontextprotocol/sdk/client/index.js");
const { StreamableHTTPClientTransport } = require("@modelcontextprotocol/sdk/client/streamableHttp.js");
const home = realpathSync(mkdtempSync(join(tmpdir(), "byte-room-sdk-")));
const root = join(home, "project with spaces");
const members = ["codex:app:one", "antigravity:app:two"];
mkdirSync(join(root, ".byte-os"), { recursive: true });
writeFileSync(
  join(root, ".byte-os/program.json"),
  JSON.stringify({
    version: 1,
    policy: "policy.md",
    objective: "SDK test",
    status: "active",
    lead: members[0],
    lanes: [
      {
        id: "second",
        dir: "work/second",
        handoff: "second",
        requestSha256: "0".repeat(64),
        owner: members[1],
        title: "Review",
      },
    ],
  }),
);
const server = createWorkbench({
  home,
  roots: [root],
  rooms: true,
  discover: false,
  config: join(home, "catalog.json"),
});
const clients = [];
try {
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const read = (name) =>
    readFileSync(join(home, ".config/byte-workbench/rooms", hash(root).slice(0, 24), name), "utf8");
  const ag = JSON.parse(read("antigravity.json")).mcpServers.byte_rooms;
  const command = JSON.parse(read("hooks.json"))["byte-rooms"].PreToolUse[0].hooks[0].command;
  const url = read("codex.toml").match(/url = "([^"]+)"/)[1];
  assert.equal(url, ag.serverUrl);
  const headers = [{ Authorization: read("codex.toml").match(/Authorization = "([^"]+)"/)[1] }, ag.headers];
  for (const [i, value] of headers.entries()) {
    const client = new Client({ name: "fixture-" + i, version: "1.0.0" });
    await client.connect(
      new StreamableHTTPClientTransport(new URL(url), { requestInit: { headers: value } }),
    );
    clients.push(client);
    assert.equal((await client.listTools()).tools.length, 6);
  }

  async function call(i, name, args) {
    const params = { name, arguments: args };
    if (!i) params._meta = { threadId: "one" };
    else {
      const input = JSON.stringify({
        hookEventName: "PreToolUse",
        toolCall: { name: "mcp_byte_rooms_" + name, args },
        workspacePaths: [root],
        conversationId: "two",
        rootConversationId: "two",
        transcriptPath: join(home, ".gemini/antigravity/brain/two/.system_generated/logs/transcript.jsonl"),
      });
      const result = spawnSync("/bin/sh", ["-c", command], { input, encoding: "utf8", env: { HOME: home } });
      assert.equal(result.status, 0);
      const { overwrite } = JSON.parse(result.stdout);
      assert(overwrite?.stamp);
      params.arguments = { ...args, ...overwrite };
    }
    const result = await clients[i].callTool(params);
    if (result.isError) throw Error(result.content[0].text);
    return JSON.parse(result.content[0].text);
  }
  const { roomId } = await call(0, "room_create", {
    members,
    title: "SDK discussion",
    requestId: randomUUID(),
  });
  const waiting = call(1, "room_read", { roomId, after: 0, waitSeconds: 5 });
  await call(0, "room_post", { roomId, requestId: randomUUID(), text: "Question", mention: members[1] });
  assert.equal((await waiting).messages[0].actor, members[0]);
  await call(1, "room_post", { roomId, requestId: randomUUID(), text: "Answer", replyTo: 1 });
  assert.equal((await call(0, "room_read", { roomId, after: 1 })).messages[0].actor, members[1]);

  // P0 wake -> dispatchOnce -> read -> ack -> reply -> operator review + PreInvocation reminder.
  const cfgDir = join(home, ".config/byte-workbench/rooms", hash(root).slice(0, 24));
  const opKey = JSON.parse(readFileSync(join(cfgDir, "keys.json"), "utf8")).operator;
  const origin = "http://127.0.0.1:" + server.address().port;
  const op = async (opName, args) => {
    const res = await fetch(origin + "/api/rooms?project=" + hash(root).slice(0, 24), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Origin: origin,
        Authorization: "Bearer " + opKey,
      },
      body: JSON.stringify({ op: opName, ...args }),
    });
    const data = await res.json();
    if (!res.ok) throw Error(data.error || String(res.status));
    return data;
  };
  const wakeCodex = await op("post", {
    roomId,
    requestId: randomUUID(),
    text: "Host asks Codex",
    mention: members[0],
    wake: true,
  });
  const dispatched = await dispatchOnce({
    roomId,
    target: members[0],
    expectedProject: root,
    waitSeconds: 0,
    dispatch: (args) => op("dispatch", args),
    readThread: async () => ({
      id: "one",
      hostId: "local",
      cwd: root,
      kind: "codex",
      status: { type: "idle" },
    }),
    sendToThread: async () => ({ ok: true }),
  });
  assert.equal(dispatched.status, "sent");
  assert.equal(dispatched.seq, wakeCodex.seq);
  await call(0, "room_read", { roomId, after: wakeCodex.seq - 1 });
  await call(0, "room_ack", { roomId, seq: wakeCodex.seq, requestId: randomUUID() });
  await call(0, "room_post", { roomId, requestId: randomUUID(), text: "Codex reply", replyTo: wakeCodex.seq });
  await op("review", { roomId, seq: wakeCodex.seq, requestId: randomUUID() });
  const reviewedPage = await op("read", { roomId, after: wakeCodex.seq - 1 });
  assert(reviewedPage.messages[0].delivery.sent);
  assert(reviewedPage.messages[0].delivery.fetched);
  assert(reviewedPage.messages[0].delivery.accepted);
  assert(reviewedPage.messages[0].delivery.reply);
  assert(reviewedPage.messages[0].delivery.reviewed);

  // PreInvocation reminder script via generated hooks.json.
  const wakeAg = await op("post", {
    roomId,
    requestId: randomUUID(),
    text: "Host asks AG privately",
    mention: members[1],
    wake: true,
  });
  const preCmd = JSON.parse(read("hooks.json"))["byte-rooms"].PreInvocation[0].command;
  const preOut = spawnSync("/bin/sh", ["-c", preCmd], {
    input: JSON.stringify({
      hookEventName: "PreInvocation",
      invocationNum: 0,
      conversationId: "two",
      rootConversationId: "two",
      workspacePaths: [root],
      transcriptPath: join(home, ".gemini/antigravity/brain/two/.system_generated/logs/transcript.jsonl"),
    }),
    encoding: "utf8",
    env: { HOME: home },
  });
  assert.equal(preOut.status, 0);
  assert(preOut.stdout.includes("seq=" + wakeAg.seq));
  assert(!preOut.stdout.includes("Host asks AG privately"));
  // Verify same-project plugin bundle was generated privately without touching project .agents/.
  const pluginManifest = JSON.parse(read("plugins/byte-rooms/plugin.json"));
  assert.equal(pluginManifest.name, "byte-rooms");
  assert(JSON.parse(read("project-plugins-snippet.json")).entries[0].path.endsWith("/plugins"));
  // Verify antigravity-dispatch module interop against live operator dispatch.
  const agDry = await agDispatchOnce({
    roomId,
    target: members[1],
    expectedProjectId: "sdk-proj",
    waitSeconds: 0,
    dispatch: (args) => op("dispatch", args),
    getConversation: async () => ({
      id: "two",
      metadata: { projectId: "sdk-proj", rootConversationId: "two" },
      state: { runState: "RUN_STATE_IDLE" },
    }),
    sendMessage: async () => ({ ok: true }),
  });
  assert.equal(agDry.status, "no-event");
  console.log("Two MCP SDK clients exchanged messages, P0/Stage2 wake receipts, plugin bundle and reminder passed.");
} finally {
  await Promise.all(clients.map((client) => client.close()));
  await server.closeWorkbench();
  rmSync(home, { recursive: true, force: true });
}
