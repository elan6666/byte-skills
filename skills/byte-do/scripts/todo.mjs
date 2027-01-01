#!/usr/bin/env node
// Project-level cross-chat, cross-harness Todo store & native harness bridge.
// Stores canonical state in <project>/.byte-os/todos.json and mirrors <project>/.byte-os/TODO.md.
// Read-only collection of native Antigravity (update_steps) and Codex (update_plan) checklists.
import {
  existsSync,
  readFileSync,
  writeFileSync,
  mkdirSync,
  renameSync,
  lstatSync,
  realpathSync,
  openSync,
  readSync,
  statSync,
  closeSync,
  unlinkSync,
} from "node:fs";
import { learningStatus } from './learning.mjs';
import { join, resolve } from "node:path";
import { homedir } from "node:os";
import { fileURLToPath, pathToFileURL } from "node:url";
import { parseArgs } from "node:util";
import { DatabaseSync } from "node:sqlite";

export const TODO_STATUSES = new Set([
  "todo",
  "doing",
  "blocked",
  "review",
  "done",
  "archived",
]);
export const TODO_PRIORITIES = new Set(["P0", "P1", "P2"]);
const STATUS_ORDER = {
  doing: 0,
  review: 1,
  blocked: 2,
  todo: 3,
  done: 4,
  archived: 5,
};
const PRIORITY_ORDER = { P0: 0, P1: 1, P2: 2 };
const STATUS_LABELS = {
  todo: "待办",
  doing: "进行中",
  blocked: "受阻",
  review: "待核验",
  done: "已完成",
  archived: "已归档",
};

const MAX_BYTES = 1024 * 1024;
const MAX_ITEMS = 500;
const TAIL_BYTES = 2 * 1024 * 1024;

const isText = (v, max = 240) =>
  typeof v === "string" && v.trim().length > 0 && v.length <= max;
const optText = (v, max = 240) =>
  v === undefined ||
  v === null ||
  v === "" ||
  (typeof v === "string" && v.length <= max);

function normalizeText(v, max = 240) {
  if (typeof v !== "string") return "";
  return v.trim().slice(0, max);
}

function todoPaths(root) {
  const realRoot = realpathSync(root);
  const dir = join(realRoot, ".byte-os");
  if (existsSync(dir) && lstatSync(dir).isSymbolicLink())
    throw Error("Linked Byte state directory");
  const file = join(dir, "todos.json");
  const markdown = join(dir, "TODO.md");
  const lock = join(dir, "todos.lock");
  for (const p of [file, markdown, lock]) {
    if (existsSync(p) && lstatSync(p).isSymbolicLink())
      throw Error("Linked todo state file");
  }
  return { root: realRoot, dir, file, markdown, lock };
}

export function emptyTodos() {
  return {
    schema: 1,
    revision: 0,
    nextSeq: 1,
    updatedAt: null,
    items: [],
  };
}

export function validateTodos(store) {
  if (
    !store ||
    store.schema !== 1 ||
    !Number.isSafeInteger(store.revision) ||
    store.revision < 0 ||
    !Number.isSafeInteger(store.nextSeq) ||
    store.nextSeq < 1
  ) {
    throw Error("Invalid todos schema/revision");
  }
  if (!Array.isArray(store.items) || store.items.length > MAX_ITEMS) {
    throw Error("Invalid todos items list");
  }
  const seen = new Set();
  for (const item of store.items) {
    if (
      !item ||
      !isText(item.id, 64) ||
      !isText(item.title, 240) ||
      !TODO_STATUSES.has(item.status) ||
      !TODO_PRIORITIES.has(item.priority || "P1")
    ) {
      throw Error("Invalid todo item");
    }
    if (seen.has(item.id)) throw Error("Duplicate todo id: " + item.id);
    seen.add(item.id);
    if (
      !optText(item.group, 80) ||
      !optText(item.owner, 80) ||
      !optText(item.source, 60) ||
      !optText(item.note, 2000)
    ) {
      throw Error("Invalid todo metadata on " + item.id);
    }
    if (
      item.evidence !== undefined &&
      (!Array.isArray(item.evidence) ||
        item.evidence.length > 20 ||
        !item.evidence.every((e) => isText(e, 500)))
    ) {
      throw Error("Invalid todo evidence on " + item.id);
    }
    if (item.nativeRef !== undefined && item.nativeRef !== null) {
      const r = item.nativeRef;
      if (
        !r ||
        !isText(r.harness, 40) ||
        !isText(r.sessionId, 200) ||
        !isText(r.stepKey, 240)
      ) {
        throw Error("Invalid nativeRef on " + item.id);
      }
    }
  }
  return store;
}

export function readTodos(root) {
  const { file } = todoPaths(root);
  if (!existsSync(file)) return emptyTodos();
  const raw = readFileSync(file);
  if (raw.length > MAX_BYTES) throw Error("todos.json exceeds 1MB");
  return validateTodos(JSON.parse(raw.toString("utf8")));
}

export function renderTodoMarkdown(store) {
  const items = [...(store.items || [])].sort(
    (a, b) =>
      (STATUS_ORDER[a.status] ?? 9) - (STATUS_ORDER[b.status] ?? 9) ||
      (PRIORITY_ORDER[a.priority] ?? 1) - (PRIORITY_ORDER[b.priority] ?? 1) ||
      a.id.localeCompare(b.id),
  );
  const active = items.filter((i) => !["done", "archived"].includes(i.status));
  const done = items.filter((i) => i.status === "done");
  const lines = [
    "# 项目待办清单（Byte TodoList）",
    "",
    `> 自动由 \`.byte-os/todos.json\` 生成（revision \`${store.revision}\` · 更新时间 \`${store.updatedAt || "未更新"}\` · 活跃 \`${active.length}\` / 已完成 \`${done.length}\`）。`,
    "> 跨对话、跨 Harness（Antigravity / Codex / Claude / Byte 控制台）共享同一真相源，请通过 `todo.mjs` 或 Byte 控制台修改。",
    "",
  ];
  const sections = [
    ["doing", "进行中"],
    ["review", "待核验"],
    ["blocked", "受阻"],
    ["todo", "待办"],
    ["done", "已完成"],
  ];
  for (const [status, heading] of sections) {
    const rows = items.filter((i) => i.status === status);
    if (!rows.length) continue;
    lines.push(`## ${heading} (${rows.length})`, "");
    for (const item of rows) {
      const box = status === "done" ? "x" : " ";
      const meta = [
        `\`${item.id}\``,
        `\`${item.priority}\``,
        item.group ? `[${item.group}]` : "",
        item.owner ? `@${item.owner}` : "",
        item.source ? `via:${item.source}` : "",
      ]
        .filter(Boolean)
        .join(" ");
      lines.push(`- [${box}] ${meta} ${item.title}`);
      if (item.note) lines.push(`  - 备注：${item.note.replace(/\r?\n/g, " ")}`);
      if (item.evidence?.length)
        lines.push(`  - 证据：${item.evidence.map((e) => `\`${e}\``).join(", ")}`);
    }
    lines.push("");
  }
  if (!active.length && !done.length) {
    lines.push("（当前无待办条目）", "");
  }
  return lines.join("\n");
}

function acquireLock(lockPath) {
  for (let attempt = 0; attempt < 25; attempt++) {
    try {
      return openSync(lockPath, "wx", 0o600);
    } catch (err) {
      if (err.code !== "EEXIST") throw err;
      try {
        const st = statSync(lockPath);
        if (Date.now() - st.mtimeMs > 15000) {
          unlinkSync(lockPath);
          continue;
        }
      } catch {
        continue;
      }
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 40);
    }
  }
  const err = Error("Todos store busy; retry shortly");
  err.status = 409;
  throw err;
}

export function writeTodos(root, expectedRevision, mutator) {
  const { dir, file, markdown, lock } = todoPaths(root);
  mkdirSync(dir, { recursive: true, mode: 0o700 });
  const fd = acquireLock(lock);
  let tempJson = null;
  let tempMd = null;
  try {
    const store = readTodos(root);
    if (
      expectedRevision !== null &&
      expectedRevision !== undefined &&
      store.revision !== expectedRevision
    ) {
      const err = Error(
        `待办已更新（当前版本 ${store.revision}，提交版本 ${expectedRevision}），请刷新后重试`,
      );
      err.status = 409;
      throw err;
    }
    const previous = new Map(store.items.map(i => [i.id, i.status]));
    const result = mutator(store);
    store.revision += 1;
    store.updatedAt = new Date().toISOString();
    validateTodos(store);
    const raw = JSON.stringify(store, null, 2) + "\n";
    if (Buffer.byteLength(raw) > MAX_BYTES)
      throw Error("todos.json exceeds 1MB");
    const suffix = `.${process.pid}.${Date.now()}.tmp`;
    tempJson = file + suffix;
    writeFileSync(tempJson, raw, { mode: 0o600, flag: "wx" });
    renameSync(tempJson, file);
    tempJson = null;

    tempMd = markdown + suffix;
    writeFileSync(tempMd, renderTodoMarkdown(store), {
      mode: 0o644,
      flag: "wx",
    });
    renameSync(tempMd, markdown);
    tempMd = null;
    const transitions = store.items.filter(i => previous.get(i.id) !== i.status);
    const reopened = transitions.some(i => previous.get(i.id) === 'done' && i.status !== 'archived');
    const boundary = reopened ? 'reopened' : transitions.some(i => i.status === 'done') ? 'completed' : null;
    return { store, result, ...(boundary ? {learning: {...learningStatus(root), boundary}} : {}) };
  } finally {
    for (const p of [tempJson, tempMd]) {
      if (p && existsSync(p)) {
        try {
          unlinkSync(p);
        } catch {}
      }
    }
    try {
      closeSync(fd);
    } catch {}
    try {
      unlinkSync(lock);
    } catch {}
  }
}

function nextId(store) {
  const id = "T-" + String(store.nextSeq).padStart(3, "0");
  store.nextSeq += 1;
  return id;
}

function normalizeNativeStatus(raw) {
  const s = String(raw || "").toLowerCase();
  if (s === "done" || s === "completed") return "done";
  if (s === "in_progress" || s === "doing") return "doing";
  if (s === "failed" || s === "blocked") return "blocked";
  if (s === "skipped" || s === "cancelled" || s === "archived")
    return "archived";
  return "todo";
}

export function applyTodoAction(store, action, payload = {}) {
  const now = new Date().toISOString();
  if (action === "add") {
    const title = normalizeText(payload.title, 240);
    if (!title) throw Error("待办标题不能为空");
    const status = payload.status || "todo";
    const priority = payload.priority || "P1";
    if (!TODO_STATUSES.has(status)) throw Error("无效状态: " + status);
    if (!TODO_PRIORITIES.has(priority)) throw Error("无效优先级: " + priority);
    const item = {
      id: nextId(store),
      title,
      status,
      priority,
      group: normalizeText(payload.group, 80),
      owner: normalizeText(payload.owner, 80),
      source: normalizeText(payload.source || "cli", 60) || "cli",
      note: normalizeText(payload.note, 2000),
      evidence: Array.isArray(payload.evidence)
        ? payload.evidence.map((e) => normalizeText(e, 500)).filter(Boolean)
        : [],
      nativeRef: payload.nativeRef || null,
      createdAt: now,
      updatedAt: now,
      doneAt: status === "done" ? now : null,
    };
    store.items.push(item);
    return item;
  }

  if (action === "update" || action === "toggle" || action === "done" || action === "archive") {
    const item = store.items.find((x) => x.id === payload.id);
    if (!item) {
      const err = Error("未找到待办: " + payload.id);
      err.status = 404;
      throw err;
    }
    if (action === "toggle") {
      item.status = item.status === "done" ? "todo" : "done";
    } else if (action === "done") {
      item.status = "done";
    } else if (action === "archive") {
      item.status = "archived";
    }
    if (payload.title !== undefined) {
      const t = normalizeText(payload.title, 240);
      if (!t) throw Error("待办标题不能为空");
      item.title = t;
    }
    if (payload.status !== undefined && action === "update") {
      if (!TODO_STATUSES.has(payload.status))
        throw Error("无效状态: " + payload.status);
      item.status = payload.status;
    }
    if (payload.priority !== undefined) {
      if (!TODO_PRIORITIES.has(payload.priority))
        throw Error("无效优先级: " + payload.priority);
      item.priority = payload.priority;
    }
    if (payload.group !== undefined) item.group = normalizeText(payload.group, 80);
    if (payload.owner !== undefined) item.owner = normalizeText(payload.owner, 80);
    if (payload.note !== undefined) item.note = normalizeText(payload.note, 2000);
    if (payload.evidence !== undefined) {
      item.evidence = Array.isArray(payload.evidence)
        ? payload.evidence.map((e) => normalizeText(e, 500)).filter(Boolean)
        : item.evidence;
    }
    if (payload.addEvidence) {
      const ev = normalizeText(payload.addEvidence, 500);
      if (ev && !item.evidence.includes(ev)) item.evidence.push(ev);
    }
    item.updatedAt = now;
    item.doneAt = item.status === "done" ? item.doneAt || now : null;
    return item;
  }

  if (action === "delete") {
    const idx = store.items.findIndex((x) => x.id === payload.id);
    if (idx < 0) {
      const err = Error("未找到待办: " + payload.id);
      err.status = 404;
      throw err;
    }
    const [removed] = store.items.splice(idx, 1);
    return removed;
  }

  if (action === "import_native") {
    const harness = normalizeText(payload.harness, 40);
    const sessionId = normalizeText(payload.sessionId, 200);
    const steps = Array.isArray(payload.steps) ? payload.steps : [];
    if (!harness || !sessionId || !steps.length)
      throw Error("缺少原生会话或步骤数据");
    const created = [];
    const updated = [];
    for (const s of steps) {
      const title = normalizeText(s.title, 240);
      if (!title) continue;
      const stepKey = title.toLowerCase();
      const status = normalizeNativeStatus(s.status || s.rawStatus);
      const existing = store.items.find(
        (x) =>
          (x.nativeRef &&
            x.nativeRef.harness === harness &&
            x.nativeRef.sessionId === sessionId &&
            x.nativeRef.stepKey === stepKey) ||
          (x.title.trim().toLowerCase() === stepKey && x.status !== "archived"),
      );
      if (existing) {
        existing.status = status;
        existing.updatedAt = now;
        existing.doneAt = status === "done" ? existing.doneAt || now : null;
        if (!existing.nativeRef)
          existing.nativeRef = { harness, sessionId, stepKey };
        updated.push(existing);
      } else {
        const added = applyTodoAction(store, "add", {
          title,
          status,
          priority: payload.priority || "P1",
          group: payload.group || "",
          owner: payload.owner || "",
          source: harness,
          note: payload.note || `导入自 ${harness}:${sessionId.slice(0, 8)}`,
          nativeRef: { harness, sessionId, stepKey },
        });
        created.push(added);
      }
    }
    return { created, updated };
  }

  throw Error("不支持的待办操作: " + action);
}

export function exportNativePayload(
  store,
  { harness = "antigravity", owner = "", group = "", includeDone = true, limit = 12 } = {},
) {
  let items = (store.items || []).filter((i) => i.status !== "archived");
  if (!includeDone) items = items.filter((i) => i.status !== "done");
  if (owner) items = items.filter((i) => i.owner === owner);
  if (group) items = items.filter((i) => i.group === group);
  items = [...items]
    .sort(
      (a, b) =>
        (STATUS_ORDER[a.status] ?? 9) - (STATUS_ORDER[b.status] ?? 9) ||
        (PRIORITY_ORDER[a.priority] ?? 1) - (PRIORITY_ORDER[b.priority] ?? 1) ||
        a.id.localeCompare(b.id),
    )
    .slice(0, Math.min(limit, harness === "antigravity" ? 12 : 30));

  const labelTitle = (item) => {
    const prefix = item.group ? `[${item.group}] ` : "";
    const blocked = item.status === "blocked" ? "[受阻] " : "";
    return `${blocked}${prefix}${item.title}`.slice(0, 120);
  };

  if (harness === "antigravity") {
    const mapStatus = {
      todo: "pending",
      doing: "in_progress",
      review: "in_progress",
      blocked: "failed",
      done: "done",
      archived: "skipped",
    };
    return {
      harness: "antigravity",
      tool: "update_steps",
      revision: store.revision,
      payload: {
        steps: items.map((item) => ({
          title: labelTitle(item),
          status: mapStatus[item.status] || "pending",
        })),
      },
    };
  }

  if (harness === "codex") {
    const mapStatus = {
      todo: "pending",
      blocked: "pending",
      doing: "in_progress",
      review: "in_progress",
      done: "completed",
      archived: "completed",
    };
    const blockedCount = items.filter((i) => i.status === "blocked").length;
    return {
      harness: "codex",
      tool: "update_plan",
      revision: store.revision,
      payload: {
        explanation: `同步自项目待办 .byte-os/todos.json (rev ${store.revision}${blockedCount ? `，含 ${blockedCount} 项受阻` : ""})`,
        plan: items.map((item) => ({
          step: `${item.id} ${labelTitle(item)}`,
          status: mapStatus[item.status] || "pending",
        })),
      },
    };
  }

  if (harness === "claude") {
    const mapStatus = {
      todo: "pending",
      blocked: "pending",
      doing: "in_progress",
      review: "in_progress",
      done: "completed",
      archived: "completed",
    };
    return {
      harness: "claude",
      tool: "TodoWrite",
      revision: store.revision,
      payload: {
        todos: items.map((item) => ({
          content: `${item.id} ${labelTitle(item)}`,
          status: mapStatus[item.status] || "pending",
          activeForm: item.title,
        })),
      },
    };
  }

  throw Error("Unsupported harness: " + harness);
}

// --- Read-only native harness checklist readers (Antigravity + Codex) ---

function readTailText(filePath, maxBytes = TAIL_BYTES) {
  const st = statSync(filePath);
  if (!st.isFile() || st.size === 0) return "";
  const start = Math.max(0, st.size - maxBytes);
  const len = st.size - start;
  const buf = Buffer.allocUnsafe(len);
  const fd = openSync(filePath, "r");
  try {
    readSync(fd, buf, 0, len, start);
  } finally {
    closeSync(fd);
  }
  const text = buf.toString("utf8");
  return start > 0 ? text.slice(text.indexOf("\n") + 1) : text;
}

export function parseAntigravityTranscriptSteps(filePath) {
  if (!existsSync(filePath)) return null;
  let tail;
  try {
    tail = readTailText(filePath);
  } catch {
    return null;
  }
  const lines = tail.split("\n");
  for (let i = lines.length - 1; i >= 0; i--) {
    const line = lines[i];
    if (!line || !line.includes('"update_steps"')) continue;
    let obj;
    try {
      obj = JSON.parse(line);
    } catch {
      continue;
    }
    const calls = Array.isArray(obj.tool_calls) ? obj.tool_calls : [];
    for (let j = calls.length - 1; j >= 0; j--) {
      const tc = calls[j];
      if (tc?.name !== "update_steps") continue;
      let rawSteps = tc.args?.steps;
      if (typeof rawSteps === "string") {
        try {
          rawSteps = JSON.parse(rawSteps);
        } catch {
          rawSteps = null;
        }
      }
      if (!Array.isArray(rawSteps) || !rawSteps.length) continue;
      const steps = rawSteps
        .filter((s) => s && typeof s.title === "string" && s.title.trim())
        .map((s) => ({
          title: s.title.trim(),
          rawStatus: String(s.status || "pending"),
          status: normalizeNativeStatus(s.status),
        }));
      if (steps.length) {
        return {
          tool: "update_steps",
          updatedAt: obj.created_at || null,
          steps,
        };
      }
    }
  }
  return null;
}

function extractCodexPlanEntries(obj) {
  const payload =
    obj && typeof obj.payload === "object" && obj.payload !== null
      ? obj.payload
      : null;
  if (!payload) return null;

  const parsePlanArray = (arr, toolName) => {
    if (!Array.isArray(arr) || !arr.length) return null;
    const steps = arr
      .map((entry) => {
        if (typeof entry === "string")
          return { title: entry.trim(), rawStatus: "pending", status: "todo" };
        const title = normalizeText(
          entry?.step || entry?.title || entry?.content || entry?.text || "",
          240,
        );
        if (!title) return null;
        const rawStatus = String(entry?.status || "pending");
        return { title, rawStatus, status: normalizeNativeStatus(rawStatus) };
      })
      .filter(Boolean);
    return steps.length
      ? { tool: toolName, updatedAt: obj.timestamp || null, steps }
      : null;
  };

  if (payload.type === "plan_update" && Array.isArray(payload.plan)) {
    return parsePlanArray(payload.plan, "update_plan");
  }
  if (
    (payload.type === "function_call" || payload.type === "custom_tool_call") &&
    payload.name === "update_plan"
  ) {
    let args = payload.arguments ?? payload.input;
    if (typeof args === "string") {
      try {
        args = JSON.parse(args);
      } catch {
        args = null;
      }
    }
    if (args && Array.isArray(args.plan))
      return parsePlanArray(args.plan, "update_plan");
  }
  if (
    (payload.type === "function_call" || payload.type === "custom_tool_call") &&
    payload.name === "mcp__codex_app__update_up_next"
  ) {
    let args = payload.arguments ?? payload.input;
    if (typeof args === "string") {
      try {
        args = JSON.parse(args);
      } catch {
        args = null;
      }
    }
    const list = args?.items || args?.up_next || args?.tasks;
    if (Array.isArray(list)) return parsePlanArray(list, "update_up_next");
  }
  return null;
}

export function parseCodexRolloutPlan(filePath) {
  if (!filePath || !existsSync(filePath)) return null;
  let tail;
  try {
    tail = readTailText(filePath);
  } catch {
    return null;
  }
  const lines = tail.split("\n");
  for (let i = lines.length - 1; i >= 0; i--) {
    const line = lines[i];
    if (
      !line ||
      (!line.includes("update_plan") &&
        !line.includes("plan_update") &&
        !line.includes("update_up_next"))
    ) {
      continue;
    }
    let obj;
    try {
      obj = JSON.parse(line);
    } catch {
      continue;
    }
    const parsed = extractCodexPlanEntries(obj);
    if (parsed) return parsed;
  }
  return null;
}

function openReadOnlyDb(filePath) {
  if (!existsSync(filePath)) return null;
  const db = new DatabaseSync(filePath, { readOnly: true });
  db.exec("PRAGMA busy_timeout=300; PRAGMA query_only=ON;");
  return db;
}

function discoverProjectNativeSessions(root, home) {
  const realRoot = realpathSync(root);
  const out = [];
  // 1. Antigravity conversations matching this workspace (real schema v3: conversation_summaries)
  let db = null;
  try {
    db = openReadOnlyDb(
      join(home, ".gemini/antigravity/conversation_summaries.db"),
    );
    if (db) {
      const targetReal = pathToFileURL(realRoot).href.replace(/\/$/, "");
      const targetRaw = pathToFileURL(resolve(root)).href.replace(/\/$/, "");
      const rows = db
        .prepare(
          `SELECT conversation_id, title, agent_name, last_modified_time
           FROM conversation_summaries AS c
           WHERE c.killed = 0 AND EXISTS (
             SELECT 1 FROM json_each(CASE WHEN json_valid(c.workspace_uris) THEN c.workspace_uris ELSE '[]' END)
             WHERE type = 'text' AND value IN (?, ?, ?, ?)
           )
           ORDER BY last_modified_time DESC LIMIT 100`,
        )
        .all(targetReal, targetReal + "/", targetRaw, targetRaw + "/");
      for (const r of rows) {
        if (typeof r.conversation_id !== "string" || !r.conversation_id)
          continue;
        out.push({
          harness: "antigravity",
          nativeId: r.conversation_id,
          title: r.title || r.agent_name || r.conversation_id,
        });
      }
    }
  } catch {
  } finally {
    db?.close();
    db = null;
  }

  // 2. Codex threads matching this workspace
  try {
    db = openReadOnlyDb(join(home, ".codex/state_5.sqlite"));
    if (db) {
      const cols = new Set(
        db
          .prepare("PRAGMA table_info(threads)")
          .all()
          .map((c) => c.name),
      );
      if (cols.has("cwd")) {
        const titleExpr = cols.has("name")
          ? "COALESCE(NULLIF(TRIM(name), ''), title) AS title"
          : "title";
        const rolloutExpr = cols.has("rollout_path")
          ? "rollout_path"
          : "NULL AS rollout_path";
        const rawRoot = resolve(root);
        const rows = db
          .prepare(
            `SELECT id, ${titleExpr}, ${rolloutExpr} FROM threads WHERE (cwd=? OR cwd=?) AND archived=0 ORDER BY updated_at DESC LIMIT 60`,
          )
          .all(realRoot, rawRoot);
        for (const r of rows) {
          out.push({
            harness: "codex",
            nativeId: r.id,
            title: r.title || r.id,
            rolloutPath: r.rollout_path || null,
          });
        }
      }
    }
  } catch {
  } finally {
    db?.close();
    db = null;
  }
  return out;
}

function lookupCodexRolloutPaths(home, nativeIds) {
  const map = new Map();
  if (!nativeIds.length) return map;
  let db = null;
  try {
    db = openReadOnlyDb(join(home, ".codex/state_5.sqlite"));
    if (!db) return map;
    const cols = new Set(
      db
        .prepare("PRAGMA table_info(threads)")
        .all()
        .map((c) => c.name),
    );
    if (!cols.has("rollout_path")) return map;
    const stmt = db.prepare("SELECT rollout_path FROM threads WHERE id=?");
    for (const id of nativeIds) {
      const row = stmt.get(id);
      if (row?.rollout_path) map.set(id, row.rollout_path);
    }
  } catch {
  } finally {
    db?.close();
  }
  return map;
}

export function collectNativeTodos(
  root,
  { home = homedir(), sessions = null, maxSessions = 30 } = {},
) {
  const list = Array.isArray(sessions)
    ? sessions
    : discoverProjectNativeSessions(root, home);
  const seen = new Set();
  const deduped = [];
  for (const s of list) {
    if (!s?.harness || !s?.nativeId) continue;
    if (s.harness !== "antigravity" && s.harness !== "codex") continue;
    const key = s.harness + ":" + s.nativeId;
    if (seen.has(key)) continue;
    seen.add(key);
    deduped.push(s);
    if (deduped.length >= maxSessions) break;
  }

  const codexNeedPaths = deduped
    .filter((s) => s.harness === "codex" && !s.rolloutPath)
    .map((s) => s.nativeId);
  const rolloutMap = lookupCodexRolloutPaths(home, codexNeedPaths);

  const collected = [];
  for (const s of deduped) {
    let parsed = null;
    if (s.harness === "antigravity") {
      const p = join(
        home,
        ".gemini/antigravity/brain",
        s.nativeId,
        ".system_generated/logs/transcript.jsonl",
      );
      parsed = parseAntigravityTranscriptSteps(p);
    } else if (s.harness === "codex") {
      const p = s.rolloutPath || rolloutMap.get(s.nativeId);
      parsed = parseCodexRolloutPlan(p);
    }
    if (parsed && parsed.steps.length) {
      collected.push({
        harness: s.harness,
        nativeId: s.nativeId,
        sessionKey: `${s.harness}:${s.nativeId}`,
        sessionTitle: s.title || s.nativeId,
        tool: parsed.tool,
        updatedAt: parsed.updatedAt,
        steps: parsed.steps,
      });
    }
  }
  collected.sort((a, b) =>
    String(b.updatedAt || "").localeCompare(String(a.updatedAt || "")),
  );
  return collected;
}

export function todoCounts(store) {
  const items = store?.items || [];
  return {
    total: items.length,
    active: items.filter((i) => !["done", "archived"].includes(i.status)).length,
    doing: items.filter((i) => i.status === "doing").length,
    blocked: items.filter((i) => i.status === "blocked").length,
    review: items.filter((i) => i.status === "review").length,
    todo: items.filter((i) => i.status === "todo").length,
    done: items.filter((i) => i.status === "done").length,
    archived: items.filter((i) => i.status === "archived").length,
  };
}

// --- CLI Entrypoint ---

function printHelp() {
  console.log(`Byte Project TodoList CLI (cross-chat & cross-harness)

Usage:
  node todo.mjs list   [--project DIR] [--status S] [--owner O] [--group G] [--all] [--json]
  node todo.mjs add    [--project DIR] --title "..." [--priority P0|P1|P2] [--group G] [--owner O] [--source S] [--note N] [--status S]
  node todo.mjs update [--project DIR] --id T-001 [--title ...] [--status ...] [--priority ...] [--group ...] [--owner ...] [--note ...] [--evidence PATH]
  node todo.mjs done   [--project DIR] --id T-001 [--evidence PATH] [--note N]
  node todo.mjs archive [--project DIR] --id T-001
  node todo.mjs delete [--project DIR] --id T-001
  node todo.mjs export [--project DIR] --harness antigravity|codex|claude [--owner O] [--group G] [--active-only]
  node todo.mjs native [--project DIR] [--json]
  node todo.mjs import-native [--project DIR] --session harness:nativeId [--group G] [--owner O]`);
}

function runCli() {
  const { values: v, positionals } = parseArgs({
    allowPositionals: true,
    options: {
      project: { type: "string" },
      id: { type: "string" },
      title: { type: "string" },
      status: { type: "string" },
      priority: { type: "string" },
      group: { type: "string" },
      owner: { type: "string" },
      source: { type: "string" },
      note: { type: "string" },
      evidence: { type: "string" },
      revision: { type: "string" },
      harness: { type: "string" },
      session: { type: "string" },
      all: { type: "boolean" },
      json: { type: "boolean" },
      "active-only": { type: "boolean" },
      help: { type: "boolean", short: "h" },
    },
  });

  const action = positionals[0] || "list";
  if (v.help || action === "help") {
    printHelp();
    return;
  }

  const root = resolve(v.project || process.cwd());
  const expectedRevision =
    v.revision !== undefined ? Number(v.revision) : null;

  if (action === "list") {
    const store = readTodos(root);
    let items = store.items;
    if (!v.all) items = items.filter((i) => i.status !== "archived");
    if (v.status) items = items.filter((i) => i.status === v.status);
    if (v.owner) items = items.filter((i) => i.owner === v.owner);
    if (v.group) items = items.filter((i) => i.group === v.group);
    if (v.json) {
      console.log(
        JSON.stringify(
          {
            revision: store.revision,
            updatedAt: store.updatedAt,
            counts: todoCounts(store),
            items,
          },
          null,
          2,
        ),
      );
      return;
    }
    console.log(renderTodoMarkdown({ ...store, items }));
    return;
  }

  if (action === "add") {
    const { store, result, learning } = writeTodos(root, expectedRevision, (s) =>
      applyTodoAction(s, "add", {
        title: v.title,
        status: v.status,
        priority: v.priority,
        group: v.group,
        owner: v.owner,
        source: v.source || (process.env.CODEX_THREAD_ID ? "codex" : "cli"),
        note: v.note,
        evidence: v.evidence ? [v.evidence] : [],
      }),
    );
    console.log(
      JSON.stringify({ revision: store.revision, item: result, learning }, null, 2),
    );
    return;
  }

  if (action === "update" || action === "done" || action === "archive" || action === "delete") {
    const id = v.id || positionals[1];
    if (!id) throw Error("--id required");
    const { store, result, learning } = writeTodos(root, expectedRevision, (s) =>
      applyTodoAction(s, action, {
        id,
        title: v.title,
        status: v.status,
        priority: v.priority,
        group: v.group,
        owner: v.owner,
        note: v.note,
        addEvidence: v.evidence,
      }),
    );
    console.log(
      JSON.stringify({ revision: store.revision, item: result, learning }, null, 2),
    );
    return;
  }

  if (action === "export") {
    const store = readTodos(root);
    const out = exportNativePayload(store, {
      harness: v.harness || "antigravity",
      owner: v.owner || "",
      group: v.group || "",
      includeDone: !v["active-only"],
    });
    console.log(JSON.stringify(out, null, 2));
    return;
  }

  if (action === "native") {
    const collected = collectNativeTodos(root);
    if (v.json) {
      console.log(JSON.stringify({ nativeTodos: collected }, null, 2));
      return;
    }
    if (!collected.length) {
      console.log("未在当前项目的 Antigravity / Codex 会话中检测到原生待办记录。");
      return;
    }
    for (const s of collected) {
      console.log(
        `### [${s.harness}] ${s.sessionTitle} (${s.nativeId.slice(0, 8)}) · ${s.tool} · ${s.updatedAt || ""}`,
      );
      for (const st of s.steps) {
        const box = st.status === "done" ? "x" : " ";
        console.log(
          `- [${box}] (${STATUS_LABELS[st.status] || st.status}) ${st.title}`,
        );
      }
      console.log("");
    }
    return;
  }

  if (action === "import-native") {
    if (!v.session) throw Error("--session harness:nativeId required");
    const collected = collectNativeTodos(root);
    const target = collected.find(
      (s) =>
        s.sessionKey === v.session ||
        s.nativeId === v.session ||
        s.nativeId.startsWith(v.session),
    );
    if (!target) throw Error("未找到对应的原生待办会话: " + v.session);
    const { store, result, learning } = writeTodos(root, expectedRevision, (s) =>
      applyTodoAction(s, "import_native", {
        harness: target.harness,
        sessionId: target.nativeId,
        steps: target.steps,
        group: v.group || "",
        owner: v.owner || "",
      }),
    );
    console.log(
      JSON.stringify(
        {
          revision: store.revision,
          importedFrom: target.sessionKey,
          created: result.created.length,
          updated: result.updated.length,
          learning,
          items: [...result.created, ...result.updated],
        },
        null,
        2,
      ),
    );
    return;
  }

  throw Error("Unknown action: " + action);
}

if (
  process.argv[1] &&
  resolve(process.argv[1]) === fileURLToPath(import.meta.url)
) {
  try {
    runCli();
  } catch (err) {
    console.error(JSON.stringify({ error: err.message }));
    process.exitCode = 1;
  }
}
