import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { pathToFileURL } from "node:url";
import {
  readTodos,
  writeTodos,
  applyTodoAction,
  exportNativePayload,
  collectNativeTodos,
} from "../../../skills/byte-do/scripts/todo.mjs";
import { createWorkbench } from "../server.mjs";

function makeTempProject() {
  const base = mkdtempSync(join(tmpdir(), "byte-todos-test-"));
  const home = join(base, "home");
  const project = join(base, "project");
  mkdirSync(home, { recursive: true });
  mkdirSync(project, { recursive: true });
  return { base, home, project };
}

test("todo store supports atomic CRUD, optimistic locking and TODO.md mirror", () => {
  const { base, project } = makeTempProject();
  try {
    const initial = readTodos(project);
    assert.equal(initial.revision, 0);
    assert.deepEqual(initial.items, []);

    const r1 = writeTodos(project, 0, (s) =>
      applyTodoAction(s, "add", {
        title: "核验 T3-v0.7b 排雷补丁",
        priority: "P0",
        group: "课题3",
        owner: "lead",
        source: "antigravity",
      }),
    );
    assert.equal(r1.store.revision, 1);
    assert.equal(r1.result.id, "T-001");

    // Stale revision must fail with 409
    assert.throws(
      () =>
        writeTodos(project, 0, (s) =>
          applyTodoAction(s, "add", { title: "冲突写入" }),
        ),
      (err) => err.status === 409,
    );

    const r2 = writeTodos(project, 1, (s) =>
      applyTodoAction(s, "update", {
        id: "T-001",
        status: "doing",
        addEvidence: "research/t3-17b.md",
      }),
    );
    assert.equal(r2.store.revision, 2);
    assert.equal(r2.result.status, "doing");

    const md = readFileSync(join(project, ".byte-os/TODO.md"), "utf8");
    assert.match(md, /T-001/);
    assert.match(md, /核验 T3-v0\.7b 排雷补丁/);
    assert.match(md, /research\/t3-17b\.md/);

    // Native exports for Antigravity, Codex and Claude
    const agy = exportNativePayload(r2.store, { harness: "antigravity" });
    assert.equal(agy.tool, "update_steps");
    assert.equal(agy.payload.steps[0].status, "in_progress");

    const codex = exportNativePayload(r2.store, { harness: "codex" });
    assert.equal(codex.tool, "update_plan");
    assert.equal(codex.payload.plan[0].status, "in_progress");

    const claude = exportNativePayload(r2.store, { harness: "claude" });
    assert.equal(claude.tool, "TodoWrite");
    assert.equal(claude.payload.todos[0].status, "in_progress");
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test("collectNativeTodos reads Antigravity update_steps and Codex update_plan read-only and deduplicates import", () => {
  const { base, home, project } = makeTempProject();
  try {
    // 1. Seed Antigravity conversation summary DB + transcript.jsonl
    const agyDir = join(home, ".gemini/antigravity");
    const agyConvId = "agy-conv-1234";
    const agyLogDir = join(agyDir, "brain", agyConvId, ".system_generated/logs");
    mkdirSync(agyLogDir, { recursive: true });
    const agyDb = new DatabaseSync(join(agyDir, "conversation_summaries.db"));
    agyDb.exec(
      "PRAGMA user_version = 3; CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, agent_name TEXT, workspace_uris TEXT, killed INTEGER DEFAULT 0, last_modified_time INTEGER)",
    );
    agyDb
      .prepare("INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, 0, ?)")
      .run(
        agyConvId,
        "反重力总控",
        "lead",
        JSON.stringify([pathToFileURL(project).href.replace(/\/$/, "")]),
        Date.now(),
      );
    agyDb.close();
    writeFileSync(
      join(agyLogDir, "transcript.jsonl"),
      JSON.stringify({
        step_index: 12,
        created_at: "2026-12-20T07:00:00Z",
        tool_calls: [
          {
            name: "update_steps",
            args: {
              steps: JSON.stringify([
                { title: "完成后端接口", status: "done" },
                { title: "实现控制台面板", status: "in_progress" },
              ]),
            },
          },
        ],
      }) + "\n",
    );

    // 2. Seed Codex state_5.sqlite + rollout.jsonl
    const codexDir = join(home, ".codex");
    const rolloutPath = join(codexDir, "sessions/2026/12/20/rollout-codex-1.jsonl");
    mkdirSync(join(codexDir, "sessions/2026/12/20"), { recursive: true });
    const codexDb = new DatabaseSync(join(codexDir, "state_5.sqlite"));
    codexDb.exec(
      "CREATE TABLE threads (id TEXT PRIMARY KEY, name TEXT, title TEXT, cwd TEXT, rollout_path TEXT, updated_at INTEGER, archived INTEGER)",
    );
    codexDb
      .prepare("INSERT INTO threads VALUES (?, ?, ?, ?, ?, ?, 0)")
      .run("codex-thread-99", "Codex 思考", "Codex 思考", project, rolloutPath, Date.now());
    codexDb.close();
    writeFileSync(
      rolloutPath,
      JSON.stringify({
        timestamp: "2026-12-20T07:01:00Z",
        type: "response_item",
        payload: {
          type: "function_call",
          name: "update_plan",
          arguments: JSON.stringify({
            explanation: "sync",
            plan: [
              { step: "跑通跨平台回归测试", status: "in_progress" },
              { step: "推送干净提交", status: "pending" },
            ],
          }),
        },
      }) + "\n",
    );

    const natives = collectNativeTodos(project, { home });
    assert.equal(natives.length, 2);
    const agyItem = natives.find((n) => n.harness === "antigravity");
    const codexItem = natives.find((n) => n.harness === "codex");
    assert.ok(agyItem && codexItem);
    assert.equal(agyItem.steps.length, 2);
    assert.equal(agyItem.steps[0].status, "done");
    assert.equal(codexItem.steps.length, 2);
    assert.equal(codexItem.steps[0].status, "doing");

    // Import once -> creates 2 items
    const imp1 = writeTodos(project, 0, (s) =>
      applyTodoAction(s, "import_native", {
        harness: codexItem.harness,
        sessionId: codexItem.nativeId,
        steps: codexItem.steps,
      }),
    );
    assert.equal(imp1.result.created.length, 2);
    assert.equal(imp1.result.updated.length, 0);

    // Import again with updated status -> updates in place without duplicating
    const imp2 = writeTodos(project, 1, (s) =>
      applyTodoAction(s, "import_native", {
        harness: codexItem.harness,
        sessionId: codexItem.nativeId,
        steps: [
          { title: "跑通跨平台回归测试", status: "done" },
          { title: "推送干净提交", status: "doing" },
        ],
      }),
    );
    assert.equal(imp2.result.created.length, 0);
    assert.equal(imp2.result.updated.length, 2);
    assert.equal(imp2.store.items.length, 2);
    assert.equal(imp2.store.items[0].status, "done");
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test("workbench HTTP /api/todos supports CRUD, export and revision conflict", async () => {
  const { base, home, project } = makeTempProject();
  const config = join(base, "projects.json");
  const server = createWorkbench({
    roots: [project],
    home,
    config,
    discover: false,
    discoverProjects: false,
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  const baseUrl = `http://127.0.0.1:${port}`;
  try {
    const projRes = await fetch(`${baseUrl}/api/projects`);
    const { projects } = await projRes.json();
    const pid = projects[0].id;

    // Add via POST /api/todos
    const addRes = await fetch(`${baseUrl}/api/todos?project=${encodeURIComponent(pid)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        revision: 0,
        action: "add",
        value: { title: "验证工作台双向待办", priority: "P0", group: "基建" },
      }),
    });
    assert.equal(addRes.status, 200);
    const added = await addRes.json();
    assert.equal(added.todos.revision, 1);
    assert.equal(added.todos.items[0].source, "workbench");
    assert.equal(added.snapshot.counts.todosActive, 1);

    // Toggle done
    const togRes = await fetch(`${baseUrl}/api/todos?project=${encodeURIComponent(pid)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        revision: 1,
        action: "toggle",
        value: { id: added.result.id },
      }),
    });
    assert.equal(togRes.status, 200);
    const toggled = await togRes.json();
    assert.equal(toggled.result.status, "done");
    assert.equal(toggled.snapshot.counts.todosActive, 0);

    // Export for codex
    const expRes = await fetch(
      `${baseUrl}/api/todos/export?project=${encodeURIComponent(pid)}&harness=codex`,
    );
    assert.equal(expRes.status, 200);
    const exp = await expRes.json();
    assert.equal(exp.tool, "update_plan");
    assert.equal(exp.payload.plan[0].status, "completed");

    // Stale revision rejected with 409
    const staleRes = await fetch(`${baseUrl}/api/todos?project=${encodeURIComponent(pid)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        revision: 0,
        action: "add",
        value: { title: "过期版本应被拒" },
      }),
    });
    assert.equal(staleRes.status, 409);
  } finally {
    await server.closeWorkbench();
    rmSync(base, { recursive: true, force: true });
  }
});
