import { test } from "node:test";
import assert from "node:assert/strict";
import { once } from "node:events";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { randomBytes, randomUUID, createHash } from "node:crypto";
import { spawnSync } from "node:child_process";
import { DatabaseSync } from "node:sqlite";
import {
  realpathSync,
  mkdtempSync,
  mkdirSync,
  writeFileSync,
  rmSync,
  readFileSync,
} from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";
import { createDesktopServer } from "./server.mjs";
import { verifyStamp } from "../byte-workbench/lib/rooms/antigravity.mjs";
import { hash } from "../byte-workbench/lib/files.mjs";

const sha = (buf) => createHash("sha256").update(buf).digest("hex");

function writeClaimedHandoff(root, { id, from, to, task, dir }) {
  const briefPath = `${dir}/brief.md`;
  mkdirSync(join(root, dir), { recursive: true });
  const briefBuf = Buffer.from(`# ${task}\n\n离线测试任务单。\n`);
  writeFileSync(join(root, briefPath), briefBuf);

  const hDir = join(root, ".byte-os/handoffs", id);
  mkdirSync(hDir, { recursive: true });
  const prepared = JSON.stringify({
    version: 1,
    id,
    state: "prepared",
    at: "2026-12-25T10:00:00Z",
    from,
    to,
    task,
    brief: { path: briefPath, sha256: sha(briefBuf) },
  });
  writeFileSync(join(hDir, "prepared.json"), prepared);
  const requestSha256 = sha(Buffer.from(prepared));

  const claimed = JSON.stringify({
    version: 1,
    id,
    state: "claimed",
    at: "2026-12-25T10:05:00Z",
    previous: requestSha256,
    actor: to,
  });
  writeFileSync(join(hDir, "claimed.json"), claimed);
  return requestSha256;
}

function seedNativeHome(nativeHome, root) {
  const codexDir = join(nativeHome, ".codex");
  mkdirSync(codexDir, { recursive: true });
  const codexDb = new DatabaseSync(join(codexDir, "state_5.sqlite"));
  codexDb.exec(`
    CREATE TABLE threads(
      id TEXT PRIMARY KEY, title TEXT, name TEXT, cwd TEXT,
      updated_at INTEGER, model TEXT, archived INTEGER DEFAULT 0, attached_thread_parent_id TEXT
    );
  `);
  const insertCodex = codexDb.prepare(
    "INSERT INTO threads(id,title,name,cwd,updated_at,model,archived,attached_thread_parent_id) VALUES(?,?,?,?,?,?,?,?)",
  );
  insertCodex.run("lead-1", "旧标题", "主控会话", root, 1735100000, "gpt-5", 0, null);
  insertCodex.run("codex-child", "子代理", "", root, 1735100005, "gpt-5", 0, "lead-1");
  insertCodex.run("codex-extra", "未登记讨论", "", root, 1735100001, "gpt-5", 0, null);
  codexDb.close();

  const agDir = join(nativeHome, ".gemini/antigravity");
  mkdirSync(agDir, { recursive: true });
  const agDb = new DatabaseSync(join(agDir, "conversation_summaries.db"));
  agDb.exec(`
    PRAGMA user_version = 3;
    CREATE TABLE conversation_summaries(
      conversation_id TEXT PRIMARY KEY, title TEXT, agent_name TEXT,
      parent_conversation_id TEXT, last_modified_time INTEGER, killed INTEGER DEFAULT 0, workspace_uris TEXT
    );
  `);
  const ws = JSON.stringify([pathToFileURL(root).href.replace(/\/$/, "")]);
  const insertAg = agDb.prepare("INSERT INTO conversation_summaries VALUES(?,?,?,?,?,?,?)");
  insertAg.run("ag-peer", "评审会话", "reviewer", null, 1735100002, 0, ws);
  insertAg.run("ag-child", "反重力子会话", "", "ag-peer", 1735100006, 0, ws);
  agDb.close();

  const zcDir = join(nativeHome, ".zcode/cli/db");
  mkdirSync(zcDir, { recursive: true });
  const zcDb = new DatabaseSync(join(zcDir, "db.sqlite"));
  zcDb.exec(`
    CREATE TABLE session(
      id TEXT PRIMARY KEY, title TEXT, directory TEXT,
      time_updated INTEGER, parent_id TEXT, time_archived INTEGER, time_deleted INTEGER
    );
  `);
  zcDb.prepare("INSERT INTO session VALUES(?,?,?,?,?,?,?)").run("zc-1", "Zcode 会话", root, 1735100003, null, null, null);
  zcDb.close();
}

function writeProgramFixture(root, status = "active") {
  const lead = "codex:app:lead-1";
  const req1 = writeClaimedHandoff(root, {
    id: "h-review",
    from: lead,
    to: "antigravity:app:ag-peer",
    task: "方法评审",
    dir: "notes/review",
  });
  mkdirSync(join(root, "notes/review/events"), { recursive: true });
  writeFileSync(join(root, "notes/review/current.md"), "# 进展\n\n- 完成初版评估\n");
  writeFileSync(join(root, "notes/review/events/ev-01-check.md"), "# 事件\n\n请复核样本数量。\n");

  mkdirSync(join(root, "notes/paused"), { recursive: true });
  writeFileSync(join(root, "notes/paused/current.md"), "# 暂停线说明\n\n等待恢复。\n");

  mkdirSync(join(root, ".byte-os"), { recursive: true });
  writeFileSync(
    join(root, ".byte-os/program.json"),
    JSON.stringify({
      version: 1,
      status,
      lead,
      leadTitle: "总控",
      computePolicy: "Colab 优先于服务器",
      objective: "Desktop 0.6 offline test",
      policy: "policy.md",
      lanes: [
        {
          id: "review",
          owner: "antigravity:app:ag-peer",
          title: "方法评审",
          dir: "notes/review",
          handoff: "h-review",
          requestSha256: req1,
        },
        {
          id: "external",
          owner: "antigravity:app:ext-peer",
          title: "外部观察",
          dir: "notes/ext",
          handoff: "h-ext",
          requestSha256: "1".repeat(64),
        },
      ],
      pausedLanes: [
        {
          id: "archive",
          owner: "antigravity:app:paused-peer",
          title: "已暂停课题",
          dir: "notes/paused",
          mode: "paused",
        },
      ],
    }),
  );
}

async function setup(t, { withRoot = true } = {}) {
  const base = realpathSync(mkdtempSync(join(tmpdir(), "byte-desktop-06-")));
  const dataHome = join(base, "data");
  const nativeHome = join(base, "native");
  const root = withRoot ? join(base, "project") : null;
  mkdirSync(dataHome, { recursive: true, mode: 0o700 });
  mkdirSync(nativeHome, { recursive: true, mode: 0o700 });
  if (root) {
    mkdirSync(root, { recursive: true });
    seedNativeHome(nativeHome, root);
    writeProgramFixture(root, "active");
  }
  const secret = randomBytes(32).toString("hex");
  const server = createDesktopServer({ root, nativeHome, dataHome, secret });
  t.after(async () => {
    await server.closeDesktop();
    rmSync(base, { recursive: true, force: true });
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const port = server.address().port;
  const origin = `http://127.0.0.1:${port}`;
  const cookieHeader = { cookie: `byteDesktop=${secret}` };
  const projectId = root ? hash(root).slice(0, 24) : null;
  const configDir = projectId ? join(dataHome, ".config/byte-workbench/rooms", projectId) : null;
  const postRooms = (payload, extraHeaders = {}) =>
    fetch(`${origin}/api/rooms`, {
      method: "POST",
      headers: { ...cookieHeader, origin, "Content-Type": "application/json", ...extraHeaders },
      body: JSON.stringify(payload),
    });
  return { base, dataHome, nativeHome, root, secret, port, origin, server, cookieHeader, projectId, configDir, postRooms };
}

test("security checks enforce cookie, cross-site and origin boundaries", async (t) => {
  const { origin, cookieHeader } = await setup(t);
  for (const path of ["/", "/app.css", "/app.js", "/studio2d.js", "/api/state", "/api/todos", "/api/doc?path=notes/review/current.md"]) {
    assert.equal((await fetch(origin + path)).status, 403);
    assert.equal((await fetch(origin + path, { headers: { cookie: "byteDesktop=wrong" } })).status, 403);
  }
  assert.equal((await fetch(origin + "/api/hygiene", { method: "POST" })).status, 403);
  assert.equal(
    (await fetch(origin + "/api/state", { headers: { ...cookieHeader, "sec-fetch-site": "cross-site" } })).status,
    403,
  );
  assert.equal(
    (await fetch(origin + "/api/state", { headers: { ...cookieHeader, origin: "http://evil.example" } })).status,
    403,
  );
  assert.equal((await fetch(origin + "/api/state", { headers: cookieHeader })).status, 200);
});

test("state exposes overview lanes and registered members only; /api/doc enforces allowlist and sha", async (t) => {
  const { origin, cookieHeader } = await setup(t);
  const res = await fetch(origin + "/api/state", { headers: cookieHeader });
  assert.equal(res.status, 200);
  const state = await res.json();
  assert.equal(state.program.status, "active");
  assert.ok(state.program.overview);
  assert.equal(state.program.overview.lanes.length, 2);
  assert.equal(state.program.overview.pausedLanes.length, 1);
  assert.equal(state.program.overview.unhandled, 1);
  assert.equal(state.sessions, undefined);

  const memberIds = state.members.map((m) => m.id);
  assert.ok(memberIds.includes("codex:app:lead-1"));
  assert.ok(memberIds.includes("antigravity:app:ag-peer"));
  assert.ok(memberIds.includes("antigravity:app:ext-peer"));
  assert.ok(!memberIds.includes("codex:app:codex-extra"));
  assert.ok(!memberIds.some((id) => id.includes("child")));
  assert.ok(!memberIds.some((id) => id.startsWith("zcode:")));

  const reviewLane = state.program.overview.lanes.find((l) => l.id === "review");
  assert.equal(reviewLane.claim, "claimed");
  assert.ok(reviewLane.current?.sha256);
  const extLane = state.program.overview.lanes.find((l) => l.id === "external");
  assert.equal(extLane.claim, "invalid");

  // Allowed doc with matching sha
  const okDoc = await fetch(
    `${origin}/api/doc?path=${encodeURIComponent(reviewLane.current.path)}&sha=${reviewLane.current.sha256}`,
    { headers: cookieHeader },
  );
  assert.equal(okDoc.status, 200);
  const docJson = await okDoc.json();
  assert.match(docJson.text, /完成初版评估/);

  // Allowed paused lane current.md
  const paused = state.program.overview.pausedLanes[0];
  const okPaused = await fetch(
    `${origin}/api/doc?path=${encodeURIComponent(paused.current.path)}&sha=${paused.current.sha256}`,
    { headers: cookieHeader },
  );
  assert.equal(okPaused.status, 200);
  assert.match((await okPaused.json()).text, /等待恢复/);

  // Wrong sha -> 409
  const staleDoc = await fetch(
    `${origin}/api/doc?path=${encodeURIComponent(reviewLane.current.path)}&sha=${"0".repeat(64)}`,
    { headers: cookieHeader },
  );
  assert.equal(staleDoc.status, 409);

  // Disallowed paths -> 403
  for (const bad of [".byte-os/program.json", "../x.md", "notes/review/brief.md"]) {
    const r = await fetch(`${origin}/api/doc?path=${encodeURIComponent(bad)}`, { headers: cookieHeader });
    assert.equal(r.status, 403, `Expected 403 for ${bad}`);
  }
});

test("MCP lists 6 tools without cookie; rooms API injects server-side auth; todos round-trip", async (t) => {
  const { origin, cookieHeader, projectId, configDir, root, postRooms } = await setup(t);
  const keys = JSON.parse(readFileSync(join(configDir, "keys.json"), "utf8"));

  const mcpRes = await fetch(`${origin}/mcp/rooms/${projectId}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${keys.codex}`, "Content-Type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list", params: {} }),
  });
  assert.equal(mcpRes.status, 200);
  assert.equal((await mcpRes.json()).result.tools.length, 6);

  const createRes = await postRooms({
    op: "create",
    requestId: randomUUID(),
    title: "测试研讨",
    members: ["codex:app:lead-1", "antigravity:app:ag-peer"],
  });
  assert.equal(createRes.status, 200);
  const { roomId } = await createRes.json();

  const postRes = await postRooms({
    op: "post",
    requestId: randomUUID(),
    roomId,
    text: "请确认测试切分口径",
    mention: "codex:app:lead-1",
    wake: true,
  });
  assert.equal(postRes.status, 200);

  const readRes = await postRooms({ op: "read", roomId });
  assert.equal(readRes.status, 200);
  const page = await readRes.json();
  assert.equal(page.messages[0].delivery.route, "queued");

  const addRes = await fetch(`${origin}/api/todos`, {
    method: "POST",
    headers: { ...cookieHeader, origin, "Content-Type": "application/json" },
    body: JSON.stringify({
      action: "add",
      revision: 0,
      value: { title: "核对切分表", priority: "P1", note: "来源：研讨 #1" },
    }),
  });
  assert.equal(addRes.status, 200);
  const added = await addRes.json();
  assert.equal(added.counts.active, 1);
  assert.equal(added.result.source, "byte");

  const toggleRes = await fetch(`${origin}/api/todos`, {
    method: "POST",
    headers: { ...cookieHeader, origin, "Content-Type": "application/json" },
    body: JSON.stringify({ action: "toggle", revision: added.revision, value: { id: added.result.id } }),
  });
  assert.equal(toggleRes.status, 200);
  assert.equal((await toggleRes.json()).counts.done, 1);

  const saved = JSON.parse(readFileSync(join(root, ".byte-os/todos.json"), "utf8"));
  assert.equal(saved.items[0].status, "done");
});

test("noProject hook denies by default, allows when opted in, and denies after revoke", async (t) => {
  const { configDir, nativeHome, postRooms } = await setup(t);
  const target = "antigravity:app:ag-peer";
  const keys = JSON.parse(readFileSync(join(configDir, "keys.json"), "utf8"));
  const hookScript = fileURLToPath(new URL("../byte-workbench/lib/rooms/antigravity.mjs", import.meta.url));
  const hookKey = join(configDir, "hook-key.json");

  function runHook(peer = "ag-peer") {
    const event = {
      hookEventName: "PreToolUse",
      toolCall: { name: "mcp_byte_rooms_room_list", args: {} },
      conversationId: peer,
      workspacePaths: [],
      rootConversationId: peer,
      transcriptPath: join(
        nativeHome,
        ".gemini/antigravity/brain",
        peer,
        ".system_generated/logs/transcript_full.jsonl",
      ),
    };
    const res = spawnSync(process.execPath, [hookScript, hookKey], {
      input: JSON.stringify(event),
      env: { ...process.env, HOME: nativeHome },
      encoding: "utf8",
    });
    assert.equal(res.status, 0);
    return JSON.parse(res.stdout);
  }

  assert.equal(runHook().decision, "deny");
  assert.equal((await postRooms({ op: "noProject", member: target, enable: true })).status, 200);
  const allowed = runHook();
  assert.equal(allowed.decision, "allow");
  assert.equal(verifyStamp(keys.key)("room_list", {}, allowed.overwrite.stamp), target);
  assert.equal((await postRooms({ op: "noProject", member: target, enable: false })).status, 200);
  assert.equal(runHook().decision, "deny");
});

test("server without root returns project null, 404 for project APIs, and closes cleanly", async (t) => {
  const { origin, cookieHeader, server, port } = await setup(t, { withRoot: false });
  const state = await (await fetch(origin + "/api/state", { headers: cookieHeader })).json();
  assert.equal(state.project, null);
  assert.equal((await fetch(origin + "/api/rooms", { method: "POST", headers: { ...cookieHeader, origin } })).status, 404);
  assert.equal((await fetch(origin + "/api/todos", { headers: cookieHeader })).status, 404);
  assert.equal((await fetch(origin + "/api/doc?path=a.md", { headers: cookieHeader })).status, 404);

  await server.closeDesktop();
  await assert.rejects(() => fetch(`http://127.0.0.1:${port}/api/state`));
});

test("optional compute, health and appUpdate fields degrade gracefully and parse cleanly when present", async (t) => {
  const { origin, cookieHeader, root, nativeHome } = await setup(t);

  // Absent optional files -> null (generic project compatibility)
  const baseState = await (await fetch(origin + "/api/state", { headers: cookieHeader })).json();
  assert.equal(baseState.compute, null);
  assert.equal(baseState.health, null);
  assert.ok(baseState.appUpdate);
  assert.equal(typeof baseState.appUpdate.version, "string");

  // Write sample compute-lease.json, evolve-state.json, research-board.json
  writeFileSync(
    join(root, ".byte-os/compute-lease.json"),
    JSON.stringify({
      updatedAt: "2026-12-25T21:40:00+08:00",
      priority: "colab_over_gpu0",
      gpu0: { status: "leased", owner: "t3", note: "stage 1a" },
      gpu1: { status: "reserved_colleague_forbidden", owner: "colleague" },
      colab: {
        balanceCU: 702.5,
        activeAssignments: 1,
        leases: [
          { id: "l-active", owner: "ag", gpuType: "T4", status: "active", budgetCapCU: 10 },
          { id: "l-done", owner: "t3", gpuType: "L4", status: "released" },
        ],
      },
    }),
  );
  writeFileSync(
    join(root, ".byte-os/evolve-state.json"),
    JSON.stringify({
      lastPulseAt: "2026-12-25T13:00:00Z",
      lastStatus: "healthy",
      pulseCount: 2,
      encodedRulesCount: 6,
      gateLocksCount: 2,
      lessonSignalsCount: 0,
    }),
  );
  writeFileSync(
    join(root, ".byte-os/research-board.json"),
    JSON.stringify({
      topics: {
        "1": {
          name: "课题 1",
          owner: "antigravity:app:ag-peer",
          benchmark_floor: { version: "R6.3f", v63_score: 64.64, target_internal: 76.0, gap_to_target: 11.36 },
          editor_latest_ruling: { verdict: "revise_and_resubmit", candidate: "v17.0", Q: 75.6 },
        },
      },
    }),
  );

  const richState = await (await fetch(origin + "/api/state", { headers: cookieHeader })).json();
  assert.equal(richState.compute.gpu0.status, "leased");
  assert.equal(richState.compute.gpu0.owner, "t3");
  assert.equal(richState.compute.gpu1.status, "reserved_colleague_forbidden");
  assert.equal(richState.compute.colab.balanceCU, 702.5);
  assert.equal(richState.compute.colab.activeLeases.length, 1);
  assert.equal(richState.compute.colab.activeLeases[0].id, "l-active");
  assert.equal(richState.compute.colab.totalLeases, 2);

  assert.equal(richState.health.evolve.lastStatus, "healthy");
  assert.equal(richState.health.evolve.encodedRulesCount, 6);
  assert.equal(richState.health.evolve.gateLocksCount, 2);
  assert.equal(richState.health.topics.length, 1);
  assert.equal(richState.health.topics[0].score, 64.64);
  assert.equal(richState.health.topics[0].target, 76.0);

  // /studio2d.js served with CSP
  const jsRes = await fetch(origin + "/studio2d.js", { headers: cookieHeader });
  assert.equal(jsRes.status, 200);
  assert.match(jsRes.headers.get("content-type") || "", /javascript/);
  assert.match(jsRes.headers.get("content-security-policy") || "", /script-src 'self'/);

  // /api/hygiene rejects GET and executes safely on POST
  assert.equal((await fetch(origin + "/api/hygiene", { method: "GET", headers: cookieHeader })).status, 405);
  const hygRes = await fetch(origin + "/api/hygiene", {
    method: "POST",
    headers: { ...cookieHeader, origin, "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  assert.equal(hygRes.status, 200);
  const hygJson = await hygRes.json();
  assert.equal(hygJson.ok, true);
  assert.ok(hygJson.health?.evolve);

  // /api/attention/ack enforces cookie and decrements pendingCount
  assert.equal((await fetch(origin + "/api/attention/ack", { method: "POST" })).status, 403);
  writeFileSync(
    join(root, ".byte-os/attention.json"),
    JSON.stringify({
      schema: 1,
      updatedAt: "2026-12-25T14:00:00Z",
      pendingCount: 1,
      items: [
        {
          id: "att-1",
          source: "fast_path",
          severity: "P0",
          kind: "milestone_or_blocker",
          title: "课题 1 连续受阻",
          detail: "failure_streak=2",
          sha256: "abc123",
          acked: false,
          ackedAt: null,
        },
      ],
    }),
  );
  const attState = await (await fetch(origin + "/api/state", { headers: cookieHeader })).json();
  assert.equal(attState.attention.pendingCount, 1);
  const ackRes = await fetch(origin + "/api/attention/ack", {
    method: "POST",
    headers: { ...cookieHeader, origin, "Content-Type": "application/json" },
    body: JSON.stringify({ id: "att-1" }),
  });
  assert.equal(ackRes.status, 200);
  const ackJson = await ackRes.json();
  assert.equal(ackJson.ok, true);
  assert.equal(ackJson.attention.pendingCount, 0);

  // /api/quota enforces cookie and runs configure -> report breach -> pause -> resume
  assert.equal((await fetch(origin + "/api/quota", { method: "POST" })).status, 403);
  const qCfg = await fetch(origin + "/api/quota", {
    method: "POST",
    headers: { ...cookieHeader, origin, "Content-Type": "application/json" },
    body: JSON.stringify({ op: "configure", enabled: true, sets: ["codex=20", "antigravity=50"] }),
  });
  assert.equal(qCfg.status, 200);
  const qCfgJson = await qCfg.json();
  assert.equal(qCfgJson.ok, true);
  assert.equal(qCfgJson.quota.enabled, true);
  assert.equal(qCfgJson.programStatus, "active");

  const qBreach = await fetch(origin + "/api/quota", {
    method: "POST",
    headers: { ...cookieHeader, origin, "Content-Type": "application/json" },
    body: JSON.stringify({ op: "report", harness: "antigravity", remaining: 42 }),
  });
  assert.equal(qBreach.status, 200);
  const qBreachJson = await qBreach.json();
  assert.equal(qBreachJson.quota.pauseState.paused, true);
  assert.equal(qBreachJson.programStatus, "paused");

  const qResume = await fetch(origin + "/api/quota", {
    method: "POST",
    headers: { ...cookieHeader, origin, "Content-Type": "application/json" },
    body: JSON.stringify({ op: "resume" }),
  });
  assert.equal(qResume.status, 200);
  const qResumeJson = await qResume.json();
  assert.equal(qResumeJson.quota.pauseState.paused, false);
  assert.equal(qResumeJson.programStatus, "active");

  // Compute panel: active/recent leases, queued parallel plans, sanitized local sessions, and /api/compute/refresh
  writeFileSync(
    join(root, ".byte-os/compute-lease.json"),
    JSON.stringify({
      schema: 1,
      updatedAt: "2026-12-26T23:40:00+08:00",
      gpu0: { status: "idle", owner: null },
      gpu1: { status: "reserved_colleague_forbidden", owner: "colleague" },
      colab: {
        balanceCU: 699.04,
        usageRatePerHr: 5.4,
        activeAssignments: 1,
        lastCheckedAt: "2026-12-26T23:40:00+08:00",
        leases: [
          {
            id: "lease-active-1",
            owner: "t7",
            topic: "1",
            gpuType: "A100",
            budgetCapCU: 36,
            note: "STATE 余 14 折并发训练",
            startedAt: "2026-12-26T23:30:00+08:00",
            status: "active",
          },
          {
            id: "lease-rel-0",
            owner: "ag",
            topic: "1",
            gpuType: "L4",
            status: "released",
            releasedAt: "2026-12-26T18:20:00+08:00",
            releaseNote: "已完成核空归零",
          },
        ],
      },
    }),
  );
  mkdirSync(join(root, ".byte-os/coordination"), { recursive: true });
  writeFileSync(
    join(root, ".byte-os/coordination/colab-gpu0-parallel-plan-20261226.json"),
    JSON.stringify({
      schema: 1,
      plans: {
        topic1_state_remaining_14folds: {
          label: "课题1 STATE 14折",
          total_shards: 14,
          cloud_workers: 3,
          local_gpus: 1,
          estimated_total_cu: 36.0,
          estimated_wall_minutes: 160,
          speedup_factor: 3.5,
        },
      },
    }),
  );
  mkdirSync(join(nativeHome, ".config/colab-cli"), { recursive: true });
  writeFileSync(
    join(nativeHome, ".config/colab-cli/sessions.json"),
    JSON.stringify([{ id: "sess-a100", name: "t7-a100", accelerator: "A100", token: "SECRET_SHOULD_NOT_LEAK", status: "running" }]),
  );

  const compState = await (await fetch(origin + "/api/state", { headers: cookieHeader })).json();
  assert.equal(compState.compute.colab.balanceCU, 699.04);
  assert.equal(compState.compute.colab.activeLeases.length, 1);
  assert.equal(compState.compute.colab.recentLeases.length, 1);
  assert.equal(compState.compute.colab.queuedPlans.length, 1);
  assert.equal(compState.compute.colab.queuedPlans[0].label, "课题1 STATE 14折");
  assert.equal(compState.compute.colab.liveSessions.length, 1);
  assert.equal(compState.compute.colab.liveSessions[0].gpuType, "A100");
  assert.equal("token" in compState.compute.colab.liveSessions[0], false);

  assert.equal((await fetch(origin + "/api/compute/refresh", { method: "POST" })).status, 403);
  const compRefresh = await fetch(origin + "/api/compute/refresh", {
    method: "POST",
    headers: { ...cookieHeader, origin, "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  assert.equal(compRefresh.status, 200);
  const compRefreshJson = await compRefresh.json();
  assert.equal(compRefreshJson.ok, true);
  assert.equal(compRefreshJson.compute.colab.queuedPlans.length, 1);
});

test("seminar UI formatters render date and Beijing time (Asia/Shanghai)", () => {
  const desktopJs = readFileSync(new URL("./ui/app.js", import.meta.url), "utf8");
  const workbenchRoomsJs = readFileSync(new URL("../byte-workbench/public/rooms.js", import.meta.url), "utf8");
  const sampleUtcMs = Date.UTC(2026, 11, 29, 6, 20, 41); // 2026-12-29 14:20:41 UTC+8

  for (const [name, src] of [
    ["desktop ui/app.js", desktopJs],
    ["workbench public/rooms.js", workbenchRoomsJs],
  ]) {
    const start = src.indexOf("const BEIJING_PARTS_FMT");
    const end = src.indexOf("function formatFullBeijingTime") !== -1
      ? src.indexOf("\n}\n", src.indexOf("function formatFullBeijingTime")) + 3
      : src.indexOf(";\nconst isWaiting", start) + 1;
    assert.ok(start !== -1 && end > start, `${name} should define BEIJING_PARTS_FMT helpers`);
    const fn = new Function(
      `${src.slice(start, end)}; return { formatTime, formatShortBeijingTime, formatFullBeijingTime };`,
    );
    const { formatTime, formatShortBeijingTime, formatFullBeijingTime } = fn();
    assert.equal(formatTime(sampleUtcMs), "2026-12-29 14:20 北京时间", `${name} full date+minute`);
    assert.equal(formatShortBeijingTime(sampleUtcMs), "12-29 14:20 北京时间", `${name} short date+minute`);
    assert.equal(
      formatFullBeijingTime(sampleUtcMs),
      "2026-12-29 14:20:41 北京时间 (UTC+8)",
      `${name} full tooltip`,
    );
  }
});
