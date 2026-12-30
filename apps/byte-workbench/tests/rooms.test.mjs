import test from "node:test";
import assert from "node:assert/strict";
import {
  realpathSync,
  mkdtempSync,
  mkdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
  existsSync,
  statSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { once } from "node:events";
import { randomUUID } from "node:crypto";
import { createWorkbench } from "../server.mjs";
import { stampHook } from "../lib/rooms/antigravity.mjs";
import { hash } from "../lib/files.mjs";
import { roomRoster } from "../lib/rooms/roster.mjs";
import { dispatchOnce } from "../lib/rooms/codex-dispatch.mjs";
import { dispatchOnce as agDispatchOnce } from "../lib/rooms/antigravity-dispatch.mjs";
import { reminder } from "../lib/rooms/reminder.mjs";
import { RoomStore } from "../lib/rooms/store.mjs";
import { DatabaseSync } from "node:sqlite";

const a = "codex:app:main",
  b = "antigravity:app:peer",
  c = "codex:app:review";
const program = {
  version: 1,
  status: "active",
  objective: "test",
  policy: "policy.md",
  lead: a,
  lanes: [{ owner: b, title: "评审" }, { owner: c, title: "复核" }, { owner: "codex:cli:other" }].map(
    (lane, i) => ({
      id: "lane" + i,
      dir: "work/" + i,
      handoff: "test" + i,
      title: "test",
      requestSha256: "0".repeat(64),
      ...lane,
    }),
  ),
  pausedLanes: [{ owner: "antigravity:app:paused", title: "文书" }],
};

async function setup(t, rooms = true, { wakeTtlMs } = {}) {
  const home = realpathSync(mkdtempSync(join(tmpdir(), "wb-room-"))),
    root = join(home, "project");
  const file = join(root, ".byte-os/program.json");
  mkdirSync(join(root, ".byte-os"), { recursive: true });
  const save = (p) => writeFileSync(file, JSON.stringify(p));
  save(program);
  const run = async () => {
    const server = createWorkbench({
      home,
      rooms,
      roots: [root],
      discover: false,
      config: join(home, "catalog.json"),
      ...(wakeTtlMs !== undefined ? { wakeTtlMs } : {}),
    });
    server.listen(0, "127.0.0.1");
    await once(server, "listening");
    return server;
  };
  let server = await run();
  t.after(async () => {
    await server.closeWorkbench();
    rmSync(home, { recursive: true, force: true });
  });
  const restart = async () => {
    await server.closeWorkbench();
    server = await run();
  };
  const id = hash(root).slice(0, 24),
    dir = join(home, ".config/byte-workbench/rooms", id);
  const keys = rooms && JSON.parse(readFileSync(join(dir, "keys.json")));
  const origin = () => "http://127.0.0.1:" + server.address().port;
  const send = (input, client = "codex", options = {}) =>
    fetch(origin() + (client === "operator" ? "/api/rooms?project=" + id : "/mcp/rooms/" + id), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer " + keys[client],
        ...(client === "operator" ? { Origin: origin() } : {}),
        ...options,
      },
      body: JSON.stringify(input),
    });
  function hook(name, args, extra) {
    return stampHook(
      {
        hookEventName: "PreToolUse",
        toolCall: { name: "mcp_byte_rooms_room_" + name, args },
        workspacePaths: [root],
        conversationId: "peer",
        rootConversationId: "peer",
        transcriptPath: join(home, ".gemini/antigravity/brain/peer/.system_generated/logs/transcript.jsonl"),
        ...extra,
      },
      { root, home, key: keys.key },
    );
  }
  async function call(actor, op, args = {}) {
    const [client, , threadId] = actor.split(":");
    const input =
      client === "operator"
        ? { op, ...args }
        : {
            jsonrpc: "2.0",
            id: 1,
            method: "tools/call",
            params: {
              name: "room_" + op,
              _meta: client === "codex" ? { threadId } : {},
              arguments:
                client === "antigravity" && !args.stamp ? { ...args, ...hook(op, args).overwrite } : args,
            },
          };
    const response = await send(input, client);
    const data = await response.json();
    if (data.error) throw Error(data.error.message ?? data.error);
    if (client === "operator") return data;
    const value = data.result.content[0].text;
    if (data.result.isError) throw Error(value);
    return JSON.parse(value);
  }
  const create = async (members, actor = "operator") =>
    (await call(actor, "create", { title: "切分核对", members, requestId: randomUUID() })).roomId;
  return { home, root, id, dir, keys, origin, call, hook, send, save, restart, create };
}

test("opt-in, local configuration, transport negotiation, separate operator and host credentials", async (t) => {
  const off = await setup(t, false);
  assert(!existsSync(off.dir));
  assert.equal((await off.send({})).status, 404);
  const f = await setup(t);
  const send = f.send;
  assert.equal(statSync(f.dir).mode & 0o077, 0);
  assert(!existsSync(join(f.root, ".agents")));
  const ag = JSON.parse(readFileSync(join(f.dir,"antigravity.json"))).mcpServers.byte_rooms;
  assert.equal(ag.tools.room_post.eager, false);
  assert.equal(ag.tools.room_read.eager, true);
  assert.equal(ag.tools.room_dispatch.eager, false);
  // Private plugin bundle generated without touching project .agents/.
  assert(existsSync(join(f.dir, "plugins", "byte-rooms", "plugin.json")));
  assert(existsSync(join(f.dir, "plugins", "byte-rooms", "mcp_config.json")));
  assert(existsSync(join(f.dir, "plugins", "byte-rooms", "hooks.json")));
  const snippet = JSON.parse(readFileSync(join(f.dir, "project-plugins-snippet.json"), "utf8"));
  assert.deepEqual(snippet.entries, [{ path: join(f.dir, "plugins") }]);
  assert(!existsSync(join(f.root, ".agents")));
  const rule = new RegExp(JSON.parse(readFileSync(join(f.dir,"hooks.json")))["byte-rooms"].PreToolUse[0].matcher);
  assert(rule.test("call_mcp_tool") && rule.test("mcp_byte_rooms_room_read"));
  assert(!rule.test("mcp_unrelated_room_read"));
  assert.equal((await send({}, "operator", { Origin: "https://example.com" })).status, 403);
  assert.equal((await send({}, "operator", { Authorization: "Bearer " + f.keys.codex })).status, 403);
  assert.equal((await send({}, "unknown")).status, 401);
  const rpc = (method, params = {}) => send({ id: 1, jsonrpc: "2.0", method, params }).then((r) => r.json());
  assert.equal(
    (await rpc("initialize", { protocolVersion: "2025-06-18" })).result.protocolVersion,
    "2025-06-18",
  );
  assert.equal((await send({ jsonrpc: "2.0", method: "notifications/initialized" })).status, 202);
  assert.deepEqual(
    (await rpc("tools/list")).result.tools.map((x) => x.name),
    ["room_list", "room_create", "room_read", "room_post", "room_ack", "room_dispatch"],
  );
  assert((await rpc("tools/call", { name: "room_list" })).result.isError);
  assert.equal((await rpc("tools/call", { name: "room_list", arguments: { actor: a } })).error.code, -32602);
});

test("two-way discussion, same original peers in multiple rooms, no cross-room access or duplicate dispatch", async (t) => {
  const { call, create, restart, dir } = await setup(t);
  const roomId = await create([a, b], a);
  await assert.rejects(create([a, b], c));
  await assert.rejects(create([a, "codex:cli:other"]));
  await assert.rejects(create([a, "antigravity:app:paused"]));
  const group = await create([a, b, c], b);
  assert.equal((await call(b, "list")).rooms.length, 2);
  assert.deepEqual(
    (await call(c, "list")).rooms.map((r) => r.id),
    [group],
  );
  await assert.rejects(call(c, "read", { roomId }));
  const post = { roomId, requestId: randomUUID(), mention: b, text: "请核对样本数" };
  await assert.rejects(call(a, "post", { ...post, mention: c }));
  await assert.rejects(call(a, "post", { ...post, replyTo: 1 }));
  const receipts = await Promise.all([call(a, "post", post), call(a, "post", post)]);
  assert.equal(receipts.filter((r) => r.replay).length, 1);
  await assert.rejects(call(a, "post", { ...post, text: "内容不同" }));
  const peerRoom = async () => (await call(b, "list")).rooms.find((r) => r.id === roomId);
  assert.equal((await peerRoom()).lastMention, 1);
  const page = await call(b, "read", { roomId, after: 0 });
  assert.equal((await peerRoom()).lastMention, null);
  assert.equal((await peerRoom()).fetchedThrough, 1);
  assert.equal(page.messages[0].actor, a);
  assert.equal(page.messages.length, 1);
  const waiting = call(a, "read", { roomId, after: 1, waitSeconds: 5 });
  await call(b, "post", { roomId, requestId: randomUUID(), replyTo: 1, text: "已核对" });
  assert.equal((await waiting).messages[0].actor, b);
  assert.equal(
    (await call("operator", "list")).rooms.find((r) => r.id === roomId).members.find((m) => m.id === b)
      .fetched,
    1,
  );
  await restart();
  assert((await call(a, "post", post)).replay);
  assert.equal((await call(b, "read", { roomId })).next, 2);
  await call("operator", "close", { roomId, requestId: randomUUID(), summary: "结论待确认" });
  await assert.rejects(call(b, "post", { roomId, requestId: randomUUID(), text: "继续" }));
  assert.equal((await call(b, "read", { roomId })).room.summary, "结论待确认");
  assert(!readFileSync(join(dir, "rooms.sqlite")).includes("Bearer "));
});

test("Antigravity hook rejects mismatched surface and subagents, binds payload and consumes nonce", async (t) => {
  const { call, hook } = await setup(t);
  assert.equal(hook("list", {}, { rootConversationId: "another" }).decision, "deny");
  assert.equal(hook("list", {}, { transcriptPath: "/tmp/unverified" }).decision, "deny");
  assert.deepEqual(
    hook("list", {}, { toolCall: { name: "call_mcp_tool", args: { ServerName: "elsewhere" } } }),
    {},
  );
  const signed = hook(
    "list",
    {},
    {
      toolCall: {
        name: "call_mcp_tool",
        args: {
          ServerName: "byte_rooms",
          ToolName: "room_list",
          Arguments: "{}",
        },
      },
    },
  );
  const args = JSON.parse(signed.overwrite.Arguments);
  await assert.rejects(call(b, "read", { roomId: "elsewhere", ...args }));
  assert.equal((await call(b, "list", args)).actor, b);
  await assert.rejects(call(b, "list", args));
});

test("App full transcript and display-only tool summary preserve the signed MCP payload", async (t) => {
  const { home, hook, call } = await setup(t);
  const transcriptPath = join(home, ".gemini/antigravity/brain/peer/.system_generated/logs/transcript_full.jsonl");
  const event = { transcriptPath };
  const stamp = hook("list", { toolSummary: "查看房间" }, event);
  assert.equal(stamp.decision, "allow");
  assert.equal((await call(b, "list", stamp.overwrite)).actor, b);
  assert.equal(hook("list", {}, { ...event, workspacePaths: [] }).decision, "deny");
  assert.equal(hook("list", {}, { transcriptPath: transcriptPath.replace("/antigravity/", "/antigravity-cli/") }).decision, "deny");
});

test("bounded read cursors, live revocation, round close and participant list", async (t) => {
  const { call, create, root, save } = await setup(t);
  const roomId = await create([a, b]);
  for (let n = 0; n < 13; n++)
    await call(a, "post", { roomId, requestId: randomUUID(), text: "x".repeat(3000) });
  const first = await call(b, "read", { roomId, after: 0 });
  assert.equal(first.next, 4);
  assert(first.more);
  assert.equal((await call(b, "read", { roomId, after: first.next })).messages[0].seq, 5);
  await assert.rejects(call(b, "read", { roomId, after: 42 }));
  const latest = await call(b, "read", { roomId });
  assert.equal(latest.next, 13);
  assert.equal(latest.after, 9);
  assert(!latest.more);
  save({ ...program, pausedLanes: [{ owner: b }] });
  await assert.rejects(call(b, "read", { roomId }));
  assert(!roomRoster(root).people.find((p) => p.id === a).paused);
  save({ ...program, roundClose: { only: ["T-1"] } });
  await assert.rejects(call(a, "list"));
  await assert.rejects(create([a, c]));
  assert((await call("operator", "list")).locked);
});

test("short room index, pause flag and no receipt leakage to other roles", async (t) => {
  const { call, create, root } = await setup(t);
  const roomId = await create([a, b]);
  await call("operator", "close", { roomId, requestId: randomUUID(), summary: "private minutes" });
  for (let n = 0; n < 12; n++) await create([a, b]);
  const index = await call(a, "list");
  assert.equal(index.rooms.length, 12);
  const last = await call(a, "list", { before: index.nextBefore });
  assert.equal(last.rooms[0].id, roomId);
  assert.equal(last.nextBefore, null);
  assert(!JSON.stringify(last).includes("private minutes"));
  assert.equal((await call(c, "list")).rooms.length, 0);
  mkdirSync(join(root, ".byte-os/coordination"));
  writeFileSync(join(root, ".byte-os/coordination/paused.flag"), "");
  await assert.rejects(call(b, "list"));
  await assert.rejects(create([a, b]));
});

test("navigation grant is confined to a clicked project shell and never authorizes a cross-site API", async (t) => {
  const { origin, id } = await setup(t);
  const headers = { "Sec-Fetch-User": "?1", "Sec-Fetch-Dest": "document", "Sec-Fetch-Site": "cross-site" };
  const url = origin() + "/api/rooms?project=" + id;
  assert.equal((await fetch(url, { headers })).status, 403);
  assert.equal((await fetch(origin() + "/?project=" + id, { headers })).status, 403);
});

test("P0 four wake modes, five-stage receipts, passive default, demo refusal and workboard isolation", async (t) => {
  const f = await setup(t);
  const { call, create, root } = f;
  const boardPath = join(root, ".byte-os/workboard.json");
  const todoPath = join(root, ".byte-os/todos.json");
  const roomId = await create([a, b, c]);

  // Non-host cannot request wake.
  await assert.rejects(
    call(a, "post", { roomId, requestId: randomUUID(), text: "no wake", mention: c, wake: true }),
  );
  // Demo room rejects wake: true.
  const demoRes = await fetch(f.origin() + "/api/rooms?project=demo-office", {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: f.origin() },
    body: JSON.stringify({
      op: "post",
      roomId: "demo",
      requestId: randomUUID(),
      text: "x",
      mention: "codex:app:demo-main",
      wake: true,
    }),
  });
  assert.equal(demoRes.status, 400);
  assert.match((await demoRes.json()).error, /示例空间/);

  // 1) Passive default mention.
  const p1 = await call("operator", "post", {
    roomId,
    requestId: randomUUID(),
    text: "普通点名",
    mention: c,
  });
  let page = await call("operator", "read", { roomId, after: 0 });
  assert.equal(page.messages.find((m) => m.seq === p1.seq).delivery.wakeMode, "passive");
  assert.equal(page.messages.find((m) => m.seq === p1.seq).delivery.route, null);

  // 2) Coordinator dispatch (queued -> claimed -> sent -> fetched -> ack -> reply -> review).
  const wakeReq = {
    roomId,
    requestId: randomUUID(),
    text: "请核对回归",
    mention: c,
    wake: true,
  };
  const p2 = await call("operator", "post", wakeReq);
  const p2Replay = await call("operator", "post", wakeReq);
  assert.equal(p2Replay.replay, true);
  assert.equal(p2Replay.seq, p2.seq);
  await assert.rejects(call("operator", "post", { ...wakeReq, text: "改内容" }));

  const claimed = await call(a, "dispatch", { roomId, target: c });
  assert.equal(claimed.event.seq, p2.seq);
  assert.equal(claimed.event.target, c);
  assert(!claimed.event.prompt.includes("请核对回归"));
  assert.equal((await call(a, "dispatch", { roomId, target: c })).event, null);
  assert.equal((await call(a, "dispatch", { roomId, target: c, ticket: claimed.event.ticket, checkOnly: true })).ready, true);
  assert.deepEqual(
    await call(a, "dispatch", { roomId, target: c, ticket: claimed.event.ticket, result: "sent" }),
    { result: "sent" },
  );

  // C fetches and advances receipt through ack -> reply -> host review.
  page = await call(c, "read", { roomId, after: p2.seq - 1 });
  const dAfterFetch = page.messages[0].delivery;
  assert.equal(dAfterFetch.wakeMode, "coordinator_dispatch");
  assert.equal(dAfterFetch.route, "sent");
  assert(dAfterFetch.sent && dAfterFetch.fetched);

  const ackReq = { roomId, seq: p2.seq, requestId: randomUUID() };
  await call(c, "ack", ackReq);
  const firstAck = (await call("operator", "read", { roomId, after: p2.seq - 1 })).messages[0].delivery.accepted;
  assert(firstAck);
  assert((await call(c, "ack", ackReq)).replay);
  await call(c, "ack", { roomId, seq: p2.seq, requestId: randomUUID() });
  assert.equal(
    (await call("operator", "read", { roomId, after: p2.seq - 1 })).messages[0].delivery.accepted,
    firstAck,
  );

  const reply = await call(c, "post", {
    roomId,
    requestId: randomUUID(),
    text: "已核对完毕",
    replyTo: p2.seq,
  });
  await assert.rejects(call(c, "ack", { roomId, seq: p2.seq, requestId: randomUUID() }));

  const revReq = { roomId, seq: p2.seq, requestId: randomUUID() };
  await call("operator", "review", revReq);
  const firstRev = (await call("operator", "read", { roomId, after: p2.seq - 1 })).messages[0].delivery.reviewed;
  assert(firstRev);
  assert((await call("operator", "review", revReq)).replay);
  const afterRev = (await call("operator", "read", { roomId, after: p2.seq - 1 })).messages[0].delivery;
  assert.equal(afterRev.reply, reply.seq);
  assert(afterRev.repliedAt);
  assert.equal(afterRev.reviewed, firstRev);
  // Review must never mutate workboard or todos.
  assert(!existsSync(boardPath));
  assert(!existsSync(todoPath));

  // 3) Next-turn reminder for Antigravity idle session.
  const p3 = await call("operator", "post", {
    roomId,
    requestId: randomUUID(),
    text: "AG 讨论私密文字不应注入提醒",
    mention: b,
    wake: true,
  });
  const agPageBefore = await call("operator", "read", { roomId, after: p3.seq - 1 });
  assert.equal(agPageBefore.messages[0].delivery.wakeMode, "next_turn_reminder");
  assert.equal(agPageBefore.messages[0].delivery.route, "nextTurn");
  const injected = await reminder(
    {
      hookEventName: "PreInvocation",
      invocationNum: 0,
      conversationId: "peer",
      rootConversationId: "peer",
      workspacePaths: [root],
      transcriptPath: join(f.home, ".gemini/antigravity/brain/peer/.system_generated/logs/transcript.jsonl"),
    },
    { dir: f.dir, root, home: f.home },
  );
  assert(injected.injectSteps?.[0]?.systemMessage?.systemMessage.includes("seq=" + p3.seq));
  assert(!JSON.stringify(injected).includes("AG 讨论私密文字"));
  // Reminder never marks fetched.
  assert.equal((await call("operator", "read", { roomId, after: p3.seq - 1 })).messages[0].delivery.fetched, null);
  await call(b, "read", { roomId, after: p3.seq - 1 });
  assert.equal((await call("operator", "read", { roomId, after: p3.seq - 1 })).messages[0].delivery.route, "retrieved");

  // 4) Target already waiting (waiting_reader).
  const waitPromise = call(c, "read", { roomId, after: p3.seq, waitSeconds: 5 });
  await new Promise((r) => setTimeout(r, 80));
  assert.equal((await call(a, "dispatch", { roomId, target: c })).waiting, true);
  const p4 = await call("operator", "post", {
    roomId,
    requestId: randomUUID(),
    text: "等待即时接收",
    mention: c,
    wake: true,
  });
  const received = await waitPromise;
  assert.equal(received.messages[0].seq, p4.seq);
  const d4 = (await call("operator", "read", { roomId, after: p4.seq - 1 })).messages[0].delivery;
  assert.equal(d4.wakeMode, "waiting_reader");
  assert.equal(d4.route, "retrieved");
  assert(d4.fetched);
  // Operator list includes lead for coordinator UI.
  assert.equal((await call("operator", "list")).lead, a);
});

test("P0 concurrent cross-room claims, TTL expiry, pause/close and uncertain restart recovery", async (t) => {
  const f = await setup(t, true, { wakeTtlMs: 250 });
  const { call, create, restart, save } = f;
  const r1 = await create([a, b, c]);
  const r2 = await create([a, c]);

  // Cross-room concurrent claim for same target c: exactly one winner.
  await call("operator", "post", { roomId: r1, requestId: randomUUID(), text: "r1", mention: c, wake: true });
  await call("operator", "post", { roomId: r2, requestId: randomUUID(), text: "r2", mention: c, wake: true });
  const claims = await Promise.all([
    call(a, "dispatch", { roomId: r1, target: c }),
    call(a, "dispatch", { roomId: r2, target: c }),
    call("operator", "dispatch", { roomId: r1, target: c }),
  ]);
  const winners = claims.filter((x) => x.event);
  assert.equal(winners.length, 1);

  // Restart marks claimed as unknown and queued as cancelled; never auto-redelivers.
  await restart();
  const wRoom = winners[0].event.roomId;
  const oRoom = wRoom === r1 ? r2 : r1;
  assert.equal((await call("operator", "read", { roomId: wRoom, after: 0 })).messages[0].delivery.route, "unknown");
  assert.equal((await call("operator", "read", { roomId: oRoom, after: 0 })).messages[0].delivery.route, "cancelled");
  // Unfetched unknown within TTL blocks duplicate claim on the same target.
  await call("operator", "post", { roomId: oRoom, requestId: randomUUID(), text: "after", mention: c, wake: true });
  assert.equal((await call(a, "dispatch", { roomId: oRoom, target: c })).event, null);

  // Wait past short TTL -> queued becomes expired, unknown stays unknown.
  await new Promise((r) => setTimeout(r, 320));
  assert.equal((await call("operator", "read", { roomId: oRoom, after: 1 })).messages[0].delivery.route, "expired");

  // Claimed past TTL becomes unknown.
  await call("operator", "post", { roomId: r1, requestId: randomUUID(), text: "expire-claim", mention: c, wake: true });
  const c2 = await call(a, "dispatch", { roomId: r1, target: c });
  assert(c2.event);
  await new Promise((r) => setTimeout(r, 320));
  assert.equal((await call(a, "dispatch", { roomId: r1, target: c, ticket: c2.event.ticket, checkOnly: true })).ready, false);
  assert.equal((await call("operator", "read", { roomId: r1, after: 1 })).messages[0].delivery.route, "unknown");

  // Pause mid-flight still allows settling claimed ticket, then close idempotently settles unknown.
  const f2 = await setup(t);
  const rc = await f2.create([a, c]);
  await f2.call("operator", "post", { roomId: rc, requestId: randomUUID(), text: "pause-settle", mention: c, wake: true });
  const cp = await f2.call(a, "dispatch", { roomId: rc, target: c });
  f2.save({ ...program, status: "paused" });
  assert.equal((await f2.call(a, "dispatch", { roomId: rc, target: c, ticket: cp.event.ticket, checkOnly: true })).ready, false);
  assert.deepEqual(await f2.call(a, "dispatch", { roomId: rc, target: c, ticket: cp.event.ticket, result: "busy" }), { result: "busy" });
  f2.save(program);

  await f2.call("operator", "post", { roomId: rc, requestId: randomUUID(), text: "close-claim", mention: c, wake: true });
  const cc = await f2.call(a, "dispatch", { roomId: rc, target: c });
  await f2.call("operator", "close", { roomId: rc, requestId: randomUUID(), summary: "done" });
  assert.deepEqual(await f2.call(a, "dispatch", { roomId: rc, target: c, ticket: cc.event.ticket, result: "sent" }), {
    result: "unknown",
    closed: true,
  });
  await assert.rejects(f2.call(c, "post", { roomId: rc, requestId: randomUUID(), text: "no" }));
  assert.equal(save, f.save);
});

test("P0 abort disconnect clears waitingUntil and prevents stale dispatch claim", async (t) => {
  const { call, create, origin, keys, id } = await setup(t);
  const roomId = await create([a, c]);
  const ac = new AbortController();
  const readReq = fetch(origin() + "/mcp/rooms/" + id, {
    method: "POST",
    signal: ac.signal,
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + keys.codex },
    body: JSON.stringify({
      jsonrpc: "2.0",
      id: 1,
      method: "tools/call",
      params: { name: "room_read", _meta: { threadId: "review" }, arguments: { roomId, after: 0, waitSeconds: 10 } },
    }),
  }).catch(() => null);
  await new Promise((r) => setTimeout(r, 80));
  assert((await call("operator", "read", { roomId })).room.members.find((m) => m.id === c).waitingUntil > Date.now());
  ac.abort();
  await readReq;
  await new Promise((r) => setTimeout(r, 80));
  assert.equal((await call("operator", "read", { roomId })).room.members.find((m) => m.id === c).waitingUntil, 0);

  // Aborted waiting room_dispatch must not claim a later post.
  const ac2 = new AbortController();
  const dispReq = fetch(origin() + "/mcp/rooms/" + id, {
    method: "POST",
    signal: ac2.signal,
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + keys.codex },
    body: JSON.stringify({
      jsonrpc: "2.0",
      id: 2,
      method: "tools/call",
      params: { name: "room_dispatch", _meta: { threadId: "main" }, arguments: { roomId, target: c, waitSeconds: 10 } },
    }),
  }).catch(() => null);
  await new Promise((r) => setTimeout(r, 80));
  ac2.abort();
  await dispReq;
  await new Promise((r) => setTimeout(r, 80));
  const p = await call("operator", "post", { roomId, requestId: randomUUID(), text: "post-after-abort", mention: c, wake: true });
  assert.equal((await call("operator", "read", { roomId, after: p.seq - 1 })).messages[0].delivery.route, "queued");
});

test("P0 out-of-order pagination preserves unretrieved earlier mentions and blocks premature ack", async (t) => {
  const { call, create } = await setup(t);
  const roomId = await create([a, b]);
  for (let i = 1; i <= 15; i++) {
    await call(a, "post", {
      roomId,
      requestId: randomUUID(),
      text: "msg " + i,
      ...(i === 2 || i === 14 ? { mention: b } : {}),
    });
  }
  const latest = await call(b, "read", { roomId });
  assert.equal(latest.next, 15);
  const idxAfterLatest = (await call(b, "list")).rooms.find((r) => r.id === roomId);
  assert.equal(idxAfterLatest.fetchedThrough, 15);
  assert.equal(idxAfterLatest.lastMention, 2);
  assert.equal(idxAfterLatest.pendingMentions, 1);
  // Cannot ack #2 before reading the page containing #2.
  await assert.rejects(call(b, "ack", { roomId, seq: 2, requestId: randomUUID() }));
  // Reading page containing #2 marks it retrieved and allows ack.
  await call(b, "read", { roomId, after: 1 });
  const idxDone = (await call(b, "list")).rooms.find((r) => r.id === roomId);
  assert.equal(idxDone.lastMention, null);
  assert.equal(idxDone.pendingMentions, 0);
  await call(b, "ack", { roomId, seq: 2, requestId: randomUUID() });
});

test("P0 legacy 0.2 SQLite upgrades cleanly without reconstructing fake fetched receipts", () => {
  const dir = realpathSync(mkdtempSync(join(tmpdir(), "wb-legacy-")));
  try {
    const file = join(dir, "rooms.sqlite");
    const oldDb = new DatabaseSync(file);
    oldDb.exec(`
      CREATE TABLE rooms(id TEXT PRIMARY KEY, title TEXT NOT NULL, created INTEGER NOT NULL, creator TEXT NOT NULL, closed INTEGER, summary TEXT);
      CREATE TABLE members(room TEXT REFERENCES rooms(id), actor TEXT NOT NULL, label TEXT NOT NULL, fetched INTEGER DEFAULT 0, PRIMARY KEY(room,actor));
      CREATE TABLE posts(room TEXT REFERENCES rooms(id), seq INTEGER, actor TEXT NOT NULL, text TEXT NOT NULL, mention TEXT, replyTo INTEGER, at INTEGER NOT NULL, PRIMARY KEY(room,seq));
      CREATE TABLE requests(actor TEXT, id TEXT, digest TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(actor,id));
    `);
    oldDb.prepare("INSERT INTO rooms VALUES(?,?,?,?,NULL,NULL)").run("old-room", "旧房", Date.now(), "operator");
    oldDb.prepare("INSERT INTO members VALUES(?,?,?,?)").run("old-room", a, "主", 1);
    oldDb.prepare("INSERT INTO members VALUES(?,?,?,?)").run("old-room", b, "评", 1);
    oldDb.prepare("INSERT INTO posts VALUES(?,?,?,?,?,?,?)").run("old-room", 1, a, "老点名", b, null, Date.now());
    oldDb.close();

    const store = new RoomStore(file, () => ({ locked: false, people: [{ id: a, label: "主" }, { id: b, label: "评" }] }));
    const oldPage = store.read("operator", { roomId: "old-room", after: 0 });
    assert.equal(oldPage.messages[0].delivery.legacy, true);
    assert.equal(oldPage.messages[0].delivery.fetched, null);
    assert.equal(oldPage.messages[0].delivery.wakeMode, "legacy");
    // New posts written after upgrade get full P0 receipts.
    const next = store.write("operator", "post", { roomId: "old-room", requestId: randomUUID(), text: "新点名", mention: b });
    const newPage = store.read("operator", { roomId: "old-room", after: 1 });
    assert.equal(newPage.messages[0].seq, next.seq);
    assert.equal(newPage.messages[0].delivery.wakeMode, "passive");
    assert.equal(newPage.messages[0].delivery.legacy, undefined);
    store.close();
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("P0 codex-dispatch dispatchOnce handles all statuses without retrying uncertain sends", async () => {
  const target = "codex:app:review";
  const base = { roomId: "room-1", target, expectedProject: "/tmp/proj" };
  const makeEvent = (overrides = {}) => ({
    ticket: "t-1",
    roomId: "room-1",
    seq: 3,
    target,
    threadId: "review",
    expires: Date.now() + 60000,
    prompt: "safe prompt",
    ...overrides,
  });

  // no-event & already-waiting
  assert.equal((await dispatchOnce({ ...base, dispatch: async () => ({ event: null }) })).status, "no-event");
  assert.equal(
    (await dispatchOnce({ ...base, dispatch: async () => ({ event: null, waiting: true }) })).status,
    "already-waiting",
  );

  // readThread throws -> unavailable
  const settled = [];
  const resThrow = await dispatchOnce({
    ...base,
    dispatch: async (arg) => {
      if (arg.result) { settled.push(arg.result); return { result: arg.result }; }
      return { event: makeEvent() };
    },
    readThread: async () => { throw Error("boom"); },
    sendToThread: async () => ({ ok: true }),
  });
  assert.equal(resThrow.status, "unavailable");
  assert.equal(resThrow.settled, true);
  assert.deepEqual(settled, ["unavailable"]);

  // cwd mismatch -> unavailable
  const resCwd = await dispatchOnce({
    ...base,
    dispatch: async (arg) => arg.result ? { result: arg.result } : { event: makeEvent() },
    readThread: async () => ({ id: "review", hostId: "local", cwd: "/other", kind: "codex", status: { type: "idle" } }),
    sendToThread: async () => ({ ok: true }),
  });
  assert.equal(resCwd.status, "unavailable");

  // busy thread -> busy
  const resBusy = await dispatchOnce({
    ...base,
    dispatch: async (arg) => arg.result ? { result: arg.result } : { event: makeEvent() },
    readThread: async () => ({ id: "review", hostId: "local", cwd: "/tmp/proj", kind: "codex", status: { type: "running" } }),
    sendToThread: async () => ({ ok: true }),
  });
  assert.equal(resBusy.status, "busy");

  // checkOnly false -> unavailable
  const resCheck = await dispatchOnce({
    ...base,
    dispatch: async (arg) => {
      if (arg.checkOnly) return { ready: false };
      return arg.result ? { result: arg.result } : { event: makeEvent() };
    },
    readThread: async () => ({ id: "review", hostId: "local", cwd: "/tmp/proj", kind: "codex", status: { type: "idle" } }),
    sendToThread: async () => ({ ok: true }),
  });
  assert.equal(resCheck.status, "unavailable");

  // sendToThread isError or throws -> unknown, called exactly once (no retry)
  let sendCalls = 0;
  const resErr = await dispatchOnce({
    ...base,
    dispatch: async (arg) => arg.checkOnly ? { ready: true } : arg.result ? { result: arg.result } : { event: makeEvent() },
    readThread: async () => ({ id: "review", hostId: "local", cwd: "/tmp/proj", kind: "codex", status: { type: "idle" } }),
    sendToThread: async () => { sendCalls++; return { isError: true }; },
  });
  assert.equal(resErr.status, "unknown");
  assert.equal(sendCalls, 1);

  sendCalls = 0;
  const resSendThrow = await dispatchOnce({
    ...base,
    dispatch: async (arg) => arg.checkOnly ? { ready: true } : arg.result ? { result: arg.result } : { event: makeEvent() },
    readThread: async () => ({ id: "review", hostId: "local", cwd: "/tmp/proj", kind: "codex", status: { type: "idle" } }),
    sendToThread: async () => { sendCalls++; throw Error("transport lost"); },
  });
  assert.equal(resSendThrow.status, "unknown");
  assert.equal(sendCalls, 1);

  // success -> sent
  const resSent = await dispatchOnce({
    ...base,
    dispatch: async (arg) => arg.checkOnly ? { ready: true } : arg.result ? { result: arg.result } : { event: makeEvent() },
    readThread: async () => ({ id: "review", hostId: "local", cwd: "/tmp/proj/", kind: "codex", status: { type: "idle" } }),
    sendToThread: async () => ({ ok: true }),
  });
  assert.equal(resSent.status, "sent");
  assert.equal(resSent.settled, true);
});

test("P0 reminder guards invocationNum, missing/legacy DB, No Project and pause/close/expiry", async (t) => {
  const f = await setup(t);
  const event = (extra = {}) => ({
    hookEventName: "PreInvocation",
    invocationNum: 0,
    conversationId: "peer",
    rootConversationId: "peer",
    workspacePaths: [f.root],
    transcriptPath: join(f.home, ".gemini/antigravity/brain/peer/.system_generated/logs/transcript.jsonl"),
    ...extra,
  });
  // invocationNum !== 0 ignored
  assert.deepEqual(await reminder(event({ invocationNum: 1 }), { dir: f.dir, root: f.root, home: f.home }), {});
  // Missing sqlite returns {}
  const emptyDir = realpathSync(mkdtempSync(join(tmpdir(), "wb-rem-empty-")));
  t.after(() => rmSync(emptyDir, { recursive: true, force: true }));
  assert.deepEqual(await reminder(event(), { dir: emptyDir, root: f.root, home: f.home }), {});
  // Legacy sqlite without room_delivery returns {}
  const legDb = new DatabaseSync(join(emptyDir, "rooms.sqlite"));
  legDb.exec("CREATE TABLE rooms(id TEXT PRIMARY KEY);");
  legDb.close();
  assert.deepEqual(await reminder(event(), { dir: emptyDir, root: f.root, home: f.home }), {});

  // No Project denied until opted in
  const roomId = await f.create([a, b]);
  await f.call("operator", "post", { roomId, requestId: randomUUID(), text: "secret", mention: b, wake: true });
  assert.deepEqual(await reminder(event({ workspacePaths: [] }), { dir: f.dir, root: f.root, home: f.home }), {});
  writeFileSync(join(f.dir, "no-project.json"), JSON.stringify([b]), { mode: 0o600 });
  const allowed = await reminder(event({ workspacePaths: [] }), { dir: f.dir, root: f.root, home: f.home });
  assert(allowed.injectSteps?.[0]?.systemMessage?.systemMessage.includes(roomId));
  assert(!JSON.stringify(allowed).includes("secret"));

  // Paused project suppresses reminder
  f.save({ ...program, status: "paused" });
  assert.deepEqual(await reminder(event({ workspacePaths: [] }), { dir: f.dir, root: f.root, home: f.home }), {});
  f.save(program);
  // Closed room suppresses reminder
  await f.call("operator", "close", { roomId, requestId: randomUUID(), summary: "closed" });
  assert.deepEqual(await reminder(event({ workspacePaths: [] }), { dir: f.dir, root: f.root, home: f.home }), {});
});

test("Stage 2 Antigravity same-project dispatchOnce, cross-harness isolation and noProject fallback", async (t) => {
  // 1) Unit tests for antigravity-dispatch.mjs dispatchOnce
  const target = "antigravity:app:peer";
  const base = { roomId: "room-ag", target, expectedProjectId: "proj-123" };
  const makeEvent = (overrides = {}) => ({
    ticket: "ag-t-1",
    roomId: "room-ag",
    seq: 2,
    target,
    conversationId: "peer",
    expires: Date.now() + 60000,
    prompt: "safe ag prompt",
    ...overrides,
  });

  await assert.rejects(
    agDispatchOnce({
      ...base,
      expectedProjectId: "outside-of-project",
      dispatch: async () => ({ event: null }),
    }),
  );
  assert.equal((await agDispatchOnce({ ...base, dispatch: async () => ({ event: null }) })).status, "no-event");
  assert.equal(
    (await agDispatchOnce({ ...base, dispatch: async () => ({ event: null, waiting: true }) })).status,
    "already-waiting",
  );
  // getConversation throws -> unavailable
  assert.equal(
    (await agDispatchOnce({
      ...base,
      dispatch: async (arg) => arg.result ? { result: arg.result } : { event: makeEvent() },
      getConversation: async () => { throw Error("ls down"); },
      sendMessage: async () => ({ ok: true }),
    })).status,
    "unavailable",
  );
  // cross-project or outside-of-project -> unavailable
  assert.equal(
    (await agDispatchOnce({
      ...base,
      dispatch: async (arg) => arg.result ? { result: arg.result } : { event: makeEvent() },
      getConversation: async () => ({ id: "peer", metadata: { projectId: "outside-of-project", rootConversationId: "peer" }, state: { runState: "RUN_STATE_IDLE" } }),
      sendMessage: async () => ({ ok: true }),
    })).status,
    "unavailable",
  );
  assert.equal(
    (await agDispatchOnce({
      ...base,
      dispatch: async (arg) => arg.result ? { result: arg.result } : { event: makeEvent() },
      getConversation: async () => ({ id: "peer", metadata: { projectId: "other-proj", rootConversationId: "peer" }, state: { runState: "RUN_STATE_IDLE" } }),
      sendMessage: async () => ({ ok: true }),
    })).status,
    "unavailable",
  );
  // running or archived -> busy
  assert.equal(
    (await agDispatchOnce({
      ...base,
      dispatch: async (arg) => arg.result ? { result: arg.result } : { event: makeEvent() },
      getConversation: async () => ({ id: "peer", metadata: { projectId: "proj-123", rootConversationId: "peer" }, state: { runState: "RUN_STATE_RUNNING" } }),
      sendMessage: async () => ({ ok: true }),
    })).status,
    "busy",
  );
  // sendMessage error -> unknown, called once
  let calls = 0;
  const resErr = await agDispatchOnce({
    ...base,
    dispatch: async (arg) => arg.checkOnly ? { ready: true } : arg.result ? { result: arg.result } : { event: makeEvent() },
    getConversation: async () => ({ id: "peer", metadata: { projectId: "proj-123", rootConversationId: "peer" }, state: { runState: "RUN_STATE_IDLE" } }),
    sendMessage: async () => { calls++; return { isError: true }; },
  });
  assert.equal(resErr.status, "unknown");
  assert.equal(calls, 1);
  // happy path -> sent
  const resSent = await agDispatchOnce({
    ...base,
    dispatch: async (arg) => arg.checkOnly ? { ready: true } : arg.result ? { result: arg.result } : { event: makeEvent() },
    getConversation: async () => ({ id: "peer", metadata: { projectId: "proj-123", rootConversationId: "peer" }, state: { runState: "RUN_STATE_IDLE" } }),
    sendMessage: async () => ({ ok: true }),
  });
  assert.equal(resSent.status, "sent");
  assert.equal(resSent.settled, true);

  // 2) Live server integration with Antigravity lead vs noProject peer vs cross-harness isolation
  const f = await setup(t);
  const agLead = "antigravity:app:ag-lead";
  const agPeer = "antigravity:app:ag-peer";
  const agNoProj = "antigravity:app:ag-noproj";
  const codexMember = "codex:app:cx-member";
  f.save({
    version: 1,
    status: "active",
    objective: "ag coord test",
    policy: "policy.md",
    lead: agLead,
    lanes: [
      { id: "l1", dir: "work/1", handoff: "h1", requestSha256: "0".repeat(64), owner: agPeer, title: "AG Peer" },
      { id: "l2", dir: "work/2", handoff: "h2", requestSha256: "0".repeat(64), owner: agNoProj, title: "AG NoProj" },
      { id: "l3", dir: "work/3", handoff: "h3", requestSha256: "0".repeat(64), owner: codexMember, title: "CX Member" },
    ],
  });
  writeFileSync(join(f.dir, "no-project.json"), JSON.stringify([agNoProj]), { mode: 0o600 });
  const agCall = async (id, op, args = {}) => {
    const signed = f.hook(op, args, {
      conversationId: id,
      rootConversationId: id,
      transcriptPath: join(f.home, ".gemini/antigravity/brain", id, ".system_generated/logs/transcript.jsonl"),
    });
    assert.equal(signed.decision, "allow");
    return f.call("antigravity:app:" + id, op, { ...args, ...signed.overwrite });
  };
  const roomId = await f.create([agLead, agPeer, agNoProj, codexMember]);
  // Same-project AG peer gets coordinator_dispatch (queued) when AG is lead
  const pPeer = await f.call("operator", "post", { roomId, requestId: randomUUID(), text: "wake ag", mention: agPeer, wake: true });
  assert.equal((await f.call("operator", "read", { roomId, after: pPeer.seq - 1 })).messages[0].delivery.wakeMode, "coordinator_dispatch");
  assert.equal((await f.call("operator", "read", { roomId, after: pPeer.seq - 1 })).messages[0].delivery.route, "queued");
  // AG lead can dispatch same-project AG peer, but NOT Codex member
  await assert.rejects(agCall("ag-lead", "dispatch", { roomId, target: codexMember }));
  const claimed = await agCall("ag-lead", "dispatch", { roomId, target: agPeer });
  assert.equal(claimed.event.conversationId, "ag-peer");
  assert.equal(claimed.event.seq, pPeer.seq);
  assert.deepEqual(
    await agCall("ag-lead", "dispatch", { roomId, target: agPeer, ticket: claimed.event.ticket, result: "sent" }),
    { result: "sent" },
  );
  // No Project AG member automatically falls back to next_turn_reminder and refuses dispatch
  const pNoProj = await f.call("operator", "post", { roomId, requestId: randomUUID(), text: "noproj", mention: agNoProj, wake: true });
  const dNoProj = (await f.call("operator", "read", { roomId, after: pNoProj.seq - 1 })).messages[0].delivery;
  assert.equal(dNoProj.wakeMode, "next_turn_reminder");
  assert.equal(dNoProj.route, "nextTurn");
  await assert.rejects(agCall("ag-lead", "dispatch", { roomId, target: agNoProj }));
});

test("RoomStore list(host) and read() include created and lastAt timestamps", async (t) => {
  const f = await setup(t);
  const roomId = await f.create([a, b]);
  const beforeList = await f.call("operator", "list");
  const initialRoom = beforeList.rooms.find((r) => r.id === roomId);
  assert.ok(Number.isFinite(initialRoom.created), "room list should expose created timestamp");
  assert.equal(initialRoom.lastAt, initialRoom.created, "initial lastAt falls back to created");

  await new Promise((r) => setTimeout(r, 15));
  await f.call("operator", "post", { roomId, requestId: randomUUID(), text: "第一条研讨发言" });
  const afterList = await f.call("operator", "list");
  const updatedRoom = afterList.rooms.find((r) => r.id === roomId);
  assert.ok(updatedRoom.lastAt >= updatedRoom.created, "lastAt updates to latest post timestamp");
  const page = await f.call("operator", "read", { roomId, after: 0 });
  assert.equal(page.room.created, updatedRoom.created);
  assert.equal(page.room.lastAt, updatedRoom.lastAt);
  assert.equal(page.messages[0].at, updatedRoom.lastAt);
});
