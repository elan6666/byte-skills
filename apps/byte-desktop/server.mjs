// Minimal local HTTP/SSE/MCP server for Byte Desktop 0.5.
// Reuses byte-workbench/lib modules without mounting the legacy workbench UI.
import http from "node:http";
import { execFile } from "node:child_process";
import { readFileSync, existsSync, lstatSync, realpathSync, writeFileSync, renameSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { basename, join } from "node:path";
import { homedir } from "node:os";
import { fileURLToPath } from "node:url";
import { hash, inside, json as readJsonFile, rootPath } from "../byte-workbench/lib/files.mjs";
import { NativeCatalog } from "../byte-workbench/lib/native.mjs";
import { createRooms } from "../byte-workbench/lib/rooms/service.mjs";
import { roomRoster } from "../byte-workbench/lib/rooms/roster.mjs";
import { readProgramConfig, readProgram } from "../../skills/byte-do/scripts/program.mjs";
import {
  readTodos,
  writeTodos,
  applyTodoAction,
  todoCounts,
} from "../../skills/byte-do/scripts/todo.mjs";

const UI_DIR = fileURLToPath(new URL("./ui", import.meta.url));
const SELF_EVOLVE_SCRIPT = fileURLToPath(
  new URL("../../skills/byte-evolve/scripts/self_evolve.py", import.meta.url),
);
const QUOTA_GUARD_SCRIPT = fileURLToPath(
  new URL("../../skills/byte-evolve/scripts/quota_guard.py", import.meta.url),
);
const STATIC_FILES = new Map([
  ["/", { file: "index.html", type: "text/html; charset=utf-8" }],
  ["/index.html", { file: "index.html", type: "text/html; charset=utf-8" }],
  ["/app.css", { file: "app.css", type: "text/css; charset=utf-8" }],
  ["/app.js", { file: "app.js", type: "text/javascript; charset=utf-8" }],
  ["/studio2d.js", { file: "studio2d.js", type: "text/javascript; charset=utf-8" }],
]);

const ALLOWED_HARNESSES = new Set(["codex", "antigravity"]);
const ALLOWED_TODO_ACTIONS = new Set(["add", "update", "toggle", "done", "delete"]);
const MAX_BODY_BYTES = 64 * 1024;
const MAX_DOC_BYTES = 512 * 1024;
const POLL_MS = 5000;

const CSP =
  "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'";

function setSecurityHeaders(res) {
  res.setHeader("Content-Security-Policy", CSP);
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Referrer-Policy", "no-referrer");
  res.setHeader("Cache-Control", "no-store");
}

function sendJson(res, status, data) {
  setSecurityHeaders(res);
  const body = JSON.stringify(data);
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": Buffer.byteLength(body),
  });
  res.end(body);
}

function parseCookies(header) {
  const map = new Map();
  if (typeof header !== "string" || !header) return map;
  for (const part of header.split(";")) {
    const idx = part.indexOf("=");
    if (idx <= 0) continue;
    const key = part.slice(0, idx).trim();
    const val = part.slice(idx + 1).trim();
    if (key) map.set(key, val);
  }
  return map;
}

async function readJsonBody(req, maxBytes = MAX_BODY_BYTES) {
  const contentType = String(req.headers["content-type"] || "")
    .split(";")[0]
    .trim()
    .toLowerCase();
  if (contentType !== "application/json") {
    const err = Error("需要 JSON 请求");
    err.status = 415;
    throw err;
  }
  const chunks = [];
  let total = 0;
  for await (const chunk of req) {
    total += chunk.length;
    if (total > maxBytes) {
      const err = Error("请求体过大");
      err.status = 413;
      throw err;
    }
    chunks.push(chunk);
  }
  let parsed;
  try {
    parsed = JSON.parse(Buffer.concat(chunks).toString("utf8"));
  } catch {
    const err = Error("JSON 格式无效");
    err.status = 400;
    throw err;
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    const err = Error("请求体必须是 JSON 对象");
    err.status = 400;
    throw err;
  }
  return parsed;
}

function readProgramState(root) {
  let config;
  try {
    config = readProgramConfig(root);
  } catch {
    return {
      status: "invalid",
      locked: true,
      lead: null,
      roster: [],
      warning: "program.json 格式无效，研讨室已锁定",
    };
  }
  if (!config) {
    return {
      status: "none",
      locked: true,
      lead: null,
      roster: [],
      warning: null,
    };
  }
  let roster;
  try {
    roster = roomRoster(root);
  } catch {
    return {
      status: "invalid",
      locked: true,
      lead: null,
      roster: [],
      warning: "成员登记信息无效，研讨室已锁定",
    };
  }
  const people = roster.people.map((p) => ({
    id: p.id,
    harness: p.harness,
    label: p.label,
    paused: !!p.paused,
    isLead: p.id === roster.lead,
  }));
  return {
    status: config.status,
    locked: !!roster.locked,
    lead: roster.lead || null,
    roster: people,
    warning: null,
  };
}

function readLanes(root) {
  let p;
  try {
    p = readProgram(root);
  } catch {
    return null;
  }
  if (!p) return null;
  return {
    objective: p.objective || "",
    leadTitle: p.leadTitle || null,
    collaborationMode: p.collaborationMode || null,
    computePolicy: p.computePolicy || null,
    lead: p.lead || null,
    lanes: (p.lanes || []).map((l) => ({
      id: l.id,
      title: l.title,
      owner: l.owner,
      claim: l.claim,
      current: l.current || null,
      events: (l.events || []).map((e) => ({
        id: e.id,
        path: e.path,
        state: e.state,
        sha256: e.sha256 || null,
      })),
    })),
    pausedLanes: (p.pausedLanes || []).map((l) => ({
      id: l.id,
      title: l.title,
      owner: l.owner,
      mode: l.mode,
      current: l.current || null,
    })),
    unhandled: (p.unhandled || []).length,
  };
}

function buildMembers(root, nativeHome, roster) {
  const catalog = new NativeCatalog({ home: nativeHome, enabled: true });
  const { sessions: rawSessions, warnings } = catalog.sessions(root);
  const updatedById = new Map();
  for (const s of rawSessions) {
    if (!ALLOWED_HARNESSES.has(s.harness)) continue;
    if (s.parentNativeId) continue;
    const id = `${s.harness}:app:${s.nativeId}`;
    if (!updatedById.has(id)) updatedById.set(id, s.updatedAt || null);
  }
  const members = roster.map((p) => ({
    id: p.id,
    harness: p.harness,
    label: p.label,
    isLead: !!p.isLead,
    paused: !!p.paused,
    updatedAt: updatedById.get(p.id) || null,
  }));
  return { members, warnings };
}

function allowedDocPaths(root) {
  const p = readProgram(root);
  if (!p) return new Set();
  const allowed = new Set();
  for (const l of p.lanes || []) {
    if (l.current?.path) allowed.add(l.current.path);
    for (const e of l.events || []) {
      if (e.path) allowed.add(e.path);
    }
  }
  for (const l of p.pausedLanes || []) {
    if (l.current?.path) allowed.add(l.current.path);
  }
  return allowed;
}

function readAllowedDoc(root, relPath, expectedSha) {
  if (typeof relPath !== "string" || !relPath || !relPath.endsWith(".md")) {
    const err = Error("仅允许读取已登记的 Markdown 文档");
    err.status = 403;
    throw err;
  }
  let allowed;
  try {
    allowed = allowedDocPaths(root);
  } catch {
    const err = Error("无法核对项目登记文档");
    err.status = 403;
    throw err;
  }
  if (!allowed.has(relPath)) {
    const err = Error("无权读取未登记路径");
    err.status = 403;
    throw err;
  }
  const joined = join(root, relPath);
  let linkStat;
  try {
    linkStat = lstatSync(joined);
  } catch {
    const err = Error("文档不存在");
    err.status = 404;
    throw err;
  }
  if (linkStat.isSymbolicLink() || !linkStat.isFile()) {
    const err = Error("不允许读取符号链接或非常规文件");
    err.status = 403;
    throw err;
  }
  if (linkStat.size > MAX_DOC_BYTES) {
    const err = Error("文档超过 512KB 读取上限");
    err.status = 413;
    throw err;
  }
  const realRoot = realpathSync(root);
  const realFile = realpathSync(joined);
  if (!inside(realRoot, realFile)) {
    const err = Error("文档路径超出项目范围");
    err.status = 403;
    throw err;
  }
  const buf = readFileSync(realFile);
  if (buf.length > MAX_DOC_BYTES) {
    const err = Error("文档超过 512KB 读取上限");
    err.status = 413;
    throw err;
  }
  const sha256 = hash(buf);
  if (expectedSha && sha256 !== expectedSha) {
    const err = Error("文档已更新");
    err.status = 409;
    throw err;
  }
  return {
    path: relPath,
    sha256,
    text: buf.toString("utf8"),
  };
}

function readOptionalJson(filePath, maxBytes = 64 * 1024) {
  try {
    const st = lstatSync(filePath);
    if (st.isSymbolicLink() || !st.isFile() || st.size > maxBytes) return null;
    const raw = JSON.parse(readFileSync(filePath, "utf8"));
    return raw && typeof raw === "object" && !Array.isArray(raw) ? raw : null;
  } catch {
    return null;
  }
}

function readComputeState(root) {
  const data = readOptionalJson(join(root, ".byte-os/compute-lease.json"), 64 * 1024);
  if (!data) return null;
  const g0 = data.gpu0 && typeof data.gpu0 === "object" ? data.gpu0 : null;
  const g1 = data.gpu1 && typeof data.gpu1 === "object" ? data.gpu1 : null;
  const cb = data.colab && typeof data.colab === "object" ? data.colab : null;
  const allLeases = Array.isArray(cb?.leases) ? cb.leases : [];
  const activeLeases = allLeases
    .filter((l) => l && typeof l === "object" && l.status === "active")
    .slice(0, 12)
    .map((l) => ({
      id: String(l.id || ""),
      owner: l.owner ? String(l.owner) : null,
      topic: l.topic ? String(l.topic) : null,
      taskId: l.taskId ? String(l.taskId) : null,
      gpuType: l.gpuType ? String(l.gpuType) : null,
      budgetCapCU: Number.isFinite(Number(l.budgetCapCU)) ? Number(l.budgetCapCU) : null,
      note: l.note ? String(l.note) : null,
      startedAt: l.startedAt ? String(l.startedAt) : null,
    }));
  return {
    updatedAt: data.updatedAt ? String(data.updatedAt) : null,
    priority: data.priority ? String(data.priority) : null,
    gpu0: g0
      ? {
          status: g0.status ? String(g0.status) : "unknown",
          owner: g0.owner ? String(g0.owner) : null,
          topic: g0.topic ? String(g0.topic) : null,
          taskId: g0.taskId ? String(g0.taskId) : null,
          note: g0.note ? String(g0.note) : null,
          startedAt: g0.startedAt ? String(g0.startedAt) : null,
        }
      : null,
    gpu1: g1
      ? {
          status: g1.status ? String(g1.status) : "unknown",
          owner: g1.owner ? String(g1.owner) : null,
          note: g1.note ? String(g1.note) : null,
        }
      : null,
    colab: cb
      ? {
          balanceCU: Number.isFinite(Number(cb.balanceCU)) ? Number(cb.balanceCU) : null,
          usageRatePerHr: Number.isFinite(Number(cb.usageRatePerHr)) ? Number(cb.usageRatePerHr) : null,
          activeAssignments: Number.isFinite(Number(cb.activeAssignments))
            ? Number(cb.activeAssignments)
            : activeLeases.length,
          lastCheckedAt: cb.lastCheckedAt ? String(cb.lastCheckedAt) : null,
          activeLeases,
          totalLeases: allLeases.length,
        }
      : null,
  };
}

function readHealthState(root) {
  const ev = readOptionalJson(join(root, ".byte-os/evolve-state.json"), 32 * 1024);
  const bd = readOptionalJson(join(root, ".byte-os/research-board.json"), 64 * 1024);
  if (!ev && !bd) return null;
  const evolve = ev
    ? {
        lastPulseAt: ev.lastPulseAt ? String(ev.lastPulseAt) : null,
        lastStatus: ev.lastStatus ? String(ev.lastStatus) : null,
        pulseCount: Number.isFinite(Number(ev.pulseCount)) ? Number(ev.pulseCount) : 0,
        encodedRulesCount: Number.isFinite(Number(ev.encodedRulesCount))
          ? Number(ev.encodedRulesCount)
          : 0,
        gateLocksCount: Number.isFinite(Number(ev.gateLocksCount)) ? Number(ev.gateLocksCount) : 0,
        lessonSignalsCount: Number.isFinite(Number(ev.lessonSignalsCount))
          ? Number(ev.lessonSignalsCount)
          : 0,
        cadenceDays: Number.isFinite(Number(ev.cadenceDays)) ? Number(ev.cadenceDays) : null,
      }
    : null;
  const topics = [];
  if (bd?.topics && typeof bd.topics === "object" && !Array.isArray(bd.topics)) {
    for (const [id, t] of Object.entries(bd.topics)) {
      if (!t || typeof t !== "object") continue;
      const floor = t.benchmark_floor && typeof t.benchmark_floor === "object" ? t.benchmark_floor : {};
      const ruling =
        t.editor_latest_ruling && typeof t.editor_latest_ruling === "object"
          ? t.editor_latest_ruling
          : {};
      topics.push({
        id: String(id),
        name: t.name ? String(t.name) : `课题 ${id}`,
        owner: t.owner ? String(t.owner) : null,
        version: floor.version ? String(floor.version) : null,
        score: Number.isFinite(Number(floor.v63_score)) ? Number(floor.v63_score) : null,
        target: Number.isFinite(Number(floor.target_internal))
          ? Number(floor.target_internal)
          : null,
        gap: Number.isFinite(Number(floor.gap_to_target)) ? Number(floor.gap_to_target) : null,
        latestVerdict: ruling.verdict ? String(ruling.verdict) : null,
        latestCandidate: ruling.candidate ? String(ruling.candidate) : null,
        latestQ: Number.isFinite(Number(ruling.Q)) ? Number(ruling.Q) : null,
      });
    }
  }
  return { evolve, topics };
}

function readAppUpdateState(nativeHome) {
  const home = nativeHome || homedir();
  const buildInfo = readOptionalJson(
    join(home, "Applications/Byte.app/Contents/Resources/.byte-app-build.json"),
    16 * 1024,
  );
  const cacheInfo = readOptionalJson(
    join(home, ".cache/byte-skills/update-check.json"),
    32 * 1024,
  );
  const appCheck = cacheInfo?.app && typeof cacheInfo.app === "object" ? cacheInfo.app : null;
  const skillsCheck =
    cacheInfo?.skills && typeof cacheInfo.skills === "object" ? cacheInfo.skills : null;
  return {
    version: buildInfo?.version ? String(buildInfo.version) : appCheck?.version ? String(appCheck.version) : "0.6.0",
    appStatus: appCheck?.status ? String(appCheck.status) : null,
    skillsStatus: skillsCheck?.status ? String(skillsCheck.status) : null,
    checkedAt: cacheInfo?.checkedAt ? String(cacheInfo.checkedAt) : null,
  };
}

function readAttentionState(root) {
  const data = readOptionalJson(join(root, ".byte-os/attention.json"), 64 * 1024);
  if (!data || !Array.isArray(data.items)) return null;
  const items = data.items
    .filter((it) => it && typeof it === "object" && typeof it.id === "string" && it.id)
    .slice(0, 30)
    .map((it) => ({
      id: String(it.id),
      source: it.source ? String(it.source) : "system",
      severity: it.severity ? String(it.severity) : "info",
      kind: it.kind ? String(it.kind) : "notice",
      title: it.title ? String(it.title) : String(it.id),
      detail: it.detail ? String(it.detail) : "",
      laneId: it.laneId ? String(it.laneId) : null,
      owner: it.owner ? String(it.owner) : null,
      sha256: it.sha256 ? String(it.sha256) : null,
      acked: !!it.acked,
      ackedAt: it.ackedAt ? String(it.ackedAt) : null,
      suggestRoom:
        it.suggestRoom && typeof it.suggestRoom === "object"
          ? {
              title: it.suggestRoom.title ? String(it.suggestRoom.title) : "专题复盘研讨",
              members: Array.isArray(it.suggestRoom.members)
                ? it.suggestRoom.members.map(String)
                : [],
              template: it.suggestRoom.template ? String(it.suggestRoom.template) : "",
            }
          : null,
    }));
  const pendingCount = items.filter((it) => !it.acked).length;
  return {
    updatedAt: data.updatedAt ? String(data.updatedAt) : null,
    pendingCount,
    items,
  };
}

function ackAttentionItem(root, itemId) {
  const filePath = join(root, ".byte-os/attention.json");
  const data = readOptionalJson(filePath, 64 * 1024);
  if (!data || !Array.isArray(data.items)) {
    const err = Error("未找到异常收件箱文件");
    err.status = 404;
    throw err;
  }
  const nowIso = new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
  let found = false;
  for (const it of data.items) {
    if (it && typeof it === "object" && String(it.id) === itemId) {
      it.acked = true;
      it.ackedAt = nowIso;
      found = true;
      break;
    }
  }
  if (!found) {
    const err = Error("未找到对应的待拍板项");
    err.status = 404;
    throw err;
  }
  data.updatedAt = nowIso;
  data.pendingCount = data.items.filter((it) => it && typeof it === "object" && !it.acked).length;
  const tmpPath = `${filePath}.tmp-${process.pid}-${Date.now()}`;
  writeFileSync(tmpPath, JSON.stringify(data, null, 2) + "\n", { mode: 0o644 });
  renameSync(tmpPath, filePath);
  return { ok: true, id: itemId, pendingCount: data.pendingCount };
}

function readQuotaState(root) {
  const data = readOptionalJson(join(root, ".byte-os/quota-guard.json"), 32 * 1024);
  if (!data || data.schema !== 1 || typeof data.harnesses !== "object" || !data.harnesses) {
    return null;
  }
  const harnesses = {};
  const activeFallbacks = [];
  for (const [k, v] of Object.entries(data.harnesses)) {
    if (!v || typeof v !== "object") continue;
    let fallback = null;
    if (v.fallback && typeof v.fallback === "object" && typeof v.fallback.targetSession === "string" && v.fallback.targetSession.trim()) {
      fallback = {
        triggerPct: Number.isFinite(Number(v.fallback.triggerPct)) ? Number(v.fallback.triggerPct) : 5,
        targetSession: String(v.fallback.targetSession).trim(),
        targetLabel: v.fallback.targetLabel ? String(v.fallback.targetLabel) : null,
        handoffDoc: v.fallback.handoffDoc ? String(v.fallback.handoffDoc) : null,
        activated: !!v.fallback.activated,
        activatedAt: v.fallback.activatedAt ? String(v.fallback.activatedAt) : null,
        reason: v.fallback.reason ? String(v.fallback.reason) : null,
      };
      if (data.enabled && fallback.activated) {
        activeFallbacks.push({ harness: String(k), ...fallback });
      }
    }
    harnesses[String(k)] = {
      minRemainingPct: Number.isFinite(Number(v.minRemainingPct)) ? Number(v.minRemainingPct) : 20,
      currentRemainingPct:
        v.currentRemainingPct !== null && v.currentRemainingPct !== undefined && Number.isFinite(Number(v.currentRemainingPct))
          ? Number(v.currentRemainingPct)
          : null,
      lastCheckedAt: v.lastCheckedAt ? String(v.lastCheckedAt) : null,
      source: v.source ? String(v.source) : null,
      fallback,
    };
  }
  const ps = data.pauseState && typeof data.pauseState === "object" ? data.pauseState : {};
  return {
    enabled: !!data.enabled,
    actionOnBreach: data.actionOnBreach ? String(data.actionOnBreach) : "pause_all",
    updatedAt: data.updatedAt ? String(data.updatedAt) : null,
    harnesses,
    activeFallbacks,
    pauseState: {
      paused: !!ps.paused,
      reason: ps.reason ? String(ps.reason) : null,
      breachedHarnesses: Array.isArray(ps.breachedHarnesses) ? ps.breachedHarnesses.map(String) : [],
      pausedAt: ps.pausedAt ? String(ps.pausedAt) : null,
      programPausedByGuard: !!ps.programPausedByGuard,
    },
  };
}

function runQuotaGuard(args) {
  return new Promise((resolve) => {
    if (!existsSync(QUOTA_GUARD_SCRIPT)) {
      resolve({ ok: false, error: "未找到 quota_guard.py 脚本" });
      return;
    }
    execFile(
      "python3",
      ["-B", QUOTA_GUARD_SCRIPT, ...args],
      { timeout: 10000, maxBuffer: 256 * 1024 },
      (err, stdout, stderr) => {
        if (err) {
          let detail = (stderr || stdout || err.message || "额度操作失败").trim();
          try {
            const parsedErr = JSON.parse(detail);
            if (parsedErr?.error) detail = parsedErr.error;
          } catch {}
          resolve({ ok: false, error: detail.slice(0, 200) });
          return;
        }
        try {
          resolve(JSON.parse(String(stdout || "").trim() || "{}"));
        } catch {
          resolve({ ok: false, error: "额度脚本返回无效 JSON" });
        }
      },
    );
  });
}

function runHygienePulse(root) {
  return new Promise((resolve) => {
    if (!existsSync(SELF_EVOLVE_SCRIPT)) {
      resolve({ ok: false, error: "未找到 self_evolve.py 脚本" });
      return;
    }
    execFile(
      "python3",
      ["-B", SELF_EVOLVE_SCRIPT, "pulse", "--project", root, "--force", "--json"],
      { timeout: 15000, maxBuffer: 512 * 1024 },
      (err, stdout, stderr) => {
        if (err) {
          resolve({
            ok: false,
            error: (stderr || err.message || "体检执行失败").trim().slice(0, 240),
          });
          return;
        }
        try {
          const parsed = JSON.parse(String(stdout || "").trim() || "{}");
          resolve({ ok: true, pulse: parsed });
        } catch {
          resolve({ ok: false, error: "体检输出不是有效 JSON" });
        }
      },
    );
  });
}

function todoPayload(root) {
  const store = readTodos(root);
  return {
    revision: store.revision,
    updatedAt: store.updatedAt,
    counts: todoCounts(store),
    items: store.items,
  };
}

export function createDesktopServer({ root = null, nativeHome, dataHome, secret } = {}) {
  if (!secret || typeof secret !== "string") throw Error("缺少桌面会话密钥");
  const resolvedRoot = root ? rootPath(root) : null;
  const projectId = resolvedRoot ? hash(resolvedRoot).slice(0, 24) : null;
  const configDir =
    projectId && dataHome ? join(dataHome, ".config/byte-workbench/rooms", projectId) : null;
  const sseClients = new Set();
  let closing = false;
  let lastStateSig = "";
  let lastRoomsSig = "";
  let pollTimer = null;
  let roomsPublished = false;

  const readRoomsSig = () => {
    if (!configDir) return "";
    const dbFile = join(configDir, "rooms.sqlite");
    if (!existsSync(dbFile)) return "";
    let db = null;
    try {
      db = new DatabaseSync(dbFile, { readOnly: true });
      const r = db.prepare("SELECT count(*) AS n, coalesce(sum(closed IS NOT NULL), 0) AS c, coalesce(max(created), 0) AS mc FROM rooms").get();
      const p = db.prepare("SELECT count(*) AS n, coalesce(max(at), 0) AS ma FROM posts").get();
      return `${r?.n ?? 0}:${r?.c ?? 0}:${r?.mc ?? 0}:${p?.n ?? 0}:${p?.ma ?? 0}`;
    } catch {
      return "";
    } finally {
      try { db?.close(); } catch {}
    }
  };

  const broadcast = (event, data) => {
    const payload = `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
    for (const res of sseClients) {
      if (res.destroyed || res.writableEnded) {
        sseClients.delete(res);
        continue;
      }
      try {
        res.write(payload);
      } catch {
        sseClients.delete(res);
      }
    }
  };

  const rooms = resolvedRoot
    ? createRooms({
        root: resolvedRoot,
        home: dataHome,
        send: sendJson,
        notify: (proj) => broadcast("rooms", { project: proj, at: Date.now() }),
        desktop: true,
      })
    : null;

  function buildState() {
    const appUpdate = readAppUpdateState(nativeHome);
    if (!resolvedRoot) {
      return {
        project: null,
        program: { status: "none", locked: true, lead: null, roster: [], overview: null, warning: null },
        members: [],
        warnings: [],
        mcp: { ready: false, configPath: null },
        compute: null,
        health: null,
        attention: null,
        quota: null,
        appUpdate,
      };
    }
    const programState = readProgramState(resolvedRoot);
    const overview =
      programState.status !== "none" && programState.status !== "invalid"
        ? readLanes(resolvedRoot)
        : null;
    const { members, warnings } = buildMembers(resolvedRoot, nativeHome, programState.roster);
    const allWarnings = programState.warning ? [programState.warning, ...warnings] : warnings;
    return {
      project: {
        id: projectId,
        name: basename(resolvedRoot),
        root: resolvedRoot,
      },
      program: {
        ...programState,
        overview,
      },
      members,
      warnings: allWarnings,
      mcp: {
        ready: roomsPublished && programState.status !== "invalid" && programState.status !== "none",
        configPath: configDir,
      },
      compute: readComputeState(resolvedRoot),
      health: readHealthState(resolvedRoot),
      attention: readAttentionState(resolvedRoot),
      quota: readQuotaState(resolvedRoot),
      appUpdate,
    };
  }

  function stateSignature(state) {
    const ov = state.program?.overview;
    return hash({
      status: state.program?.status,
      locked: state.program?.locked,
      lead: state.program?.lead,
      overview: ov
        ? {
            objective: ov.objective,
            unhandled: ov.unhandled,
            lanes: ov.lanes.map((l) => [
              l.id,
              l.claim,
              l.current?.sha256 || null,
              l.events.map((e) => [e.id, e.state, e.sha256]),
            ]),
            pausedLanes: ov.pausedLanes.map((l) => [l.id, l.mode, l.current?.sha256 || null]),
          }
        : null,
      members: state.members.map((m) => [m.id, m.label, m.paused, m.isLead, m.updatedAt]),
      warnings: state.warnings,
      mcp: state.mcp,
      compute: state.compute
        ? {
            updatedAt: state.compute.updatedAt,
            gpu0: state.compute.gpu0?.status,
            gpu0Owner: state.compute.gpu0?.owner,
            gpu1: state.compute.gpu1?.status,
            balanceCU: state.compute.colab?.balanceCU,
            activeAssignments: state.compute.colab?.activeAssignments,
            activeLeaseIds: (state.compute.colab?.activeLeases || []).map((l) => l.id),
          }
        : null,
      health: state.health
        ? {
            lastPulseAt: state.health.evolve?.lastPulseAt,
            lastStatus: state.health.evolve?.lastStatus,
            rules: state.health.evolve?.encodedRulesCount,
            locks: state.health.evolve?.gateLocksCount,
            topics: (state.health.topics || []).map((t) => [t.id, t.score, t.latestVerdict]),
          }
        : null,
      attention: state.attention
        ? {
            updatedAt: state.attention.updatedAt,
            pendingCount: state.attention.pendingCount,
            ids: state.attention.items.map((it) => [it.id, it.acked, it.sha256]),
          }
        : null,
      quota: state.quota
        ? {
            enabled: state.quota.enabled,
            paused: state.quota.pauseState?.paused,
            reason: state.quota.pauseState?.reason,
            updatedAt: state.quota.updatedAt,
            harnesses: Object.entries(state.quota.harnesses || {}).map(([k, v]) => [
              k,
              v.minRemainingPct,
              v.currentRemainingPct,
            ]),
          }
        : null,
      appUpdate: state.appUpdate,
    });
  }

  function readOperatorKey() {
    if (!configDir) return null;
    const file = join(configDir, "keys.json");
    if (!existsSync(file)) return null;
    const keys = readJsonFile(file, 32768);
    return typeof keys?.operator === "string" ? keys.operator : null;
  }

  function checkHost(req) {
    const port = server.address()?.port;
    const host = String(req.headers.host || "").toLowerCase();
    if (!port) return false;
    return host === `127.0.0.1:${port}` || host === `localhost:${port}`;
  }

  function checkOrigin(req) {
    const origin = req.headers.origin;
    if (!origin) return true;
    return origin.toLowerCase() === `http://${String(req.headers.host || "").toLowerCase()}`;
  }

  function checkAuthCookie(req) {
    const cookies = parseCookies(req.headers.cookie);
    return cookies.get("byteDesktop") === secret;
  }

  const server = http.createServer(async (req, res) => {
    try {
      if (!checkHost(req)) return sendJson(res, 403, { error: "仅允许本机地址访问" });
      if (String(req.headers["sec-fetch-site"] || "").toLowerCase() === "cross-site") {
        return sendJson(res, 403, { error: "禁止跨站请求" });
      }
      if (!checkOrigin(req)) return sendJson(res, 403, { error: "来源校验未通过" });

      const url = new URL(req.url || "/", `http://${req.headers.host}`);

      // MCP endpoint uses its own Bearer token verification (no browser cookie).
      if (rooms && url.pathname === `/mcp/rooms/${rooms.project}`) {
        return await rooms.handle(url, req, res);
      }

      if (!checkAuthCookie(req)) {
        return sendJson(res, 403, { error: "缺少本机桌面会话凭据" });
      }

      // Static UI assets.
      if (req.method === "GET" && STATIC_FILES.has(url.pathname)) {
        const entry = STATIC_FILES.get(url.pathname);
        const content = readFileSync(join(UI_DIR, entry.file));
        setSecurityHeaders(res);
        res.writeHead(200, {
          "Content-Type": entry.type,
          "Content-Length": content.length,
        });
        res.end(content);
        return;
      }

      if (req.method === "GET" && url.pathname === "/api/state") {
        return sendJson(res, 200, buildState());
      }

      if (req.method === "GET" && url.pathname === "/api/doc") {
        if (!resolvedRoot) {
          return sendJson(res, 404, { error: "未打开项目" });
        }
        const relPath = url.searchParams.get("path") || "";
        const sha = url.searchParams.get("sha") || "";
        return sendJson(res, 200, readAllowedDoc(resolvedRoot, relPath, sha));
      }

      if (url.pathname === "/api/rooms") {
        if (!rooms || !resolvedRoot) {
          return sendJson(res, 404, { error: "未打开项目" });
        }
        if (req.method !== "POST") {
          return sendJson(res, 405, { error: "仅支持 POST" });
        }
        if (!req.headers.origin) {
          req.headers.origin = `http://${req.headers.host}`;
        }
        const operatorKey = readOperatorKey();
        if (!operatorKey) {
          return sendJson(res, 500, { error: "本机研讨室密钥未就绪" });
        }
        req.headers.authorization = `Bearer ${operatorKey}`;
        const forwardUrl = new URL(`http://${req.headers.host}/api/rooms?project=${encodeURIComponent(rooms.project)}`);
        return await rooms.handle(forwardUrl, req, res);
      }

      if (url.pathname === "/api/todos") {
        if (!resolvedRoot) {
          return sendJson(res, 404, { error: "未打开项目" });
        }
        if (req.method === "GET") {
          return sendJson(res, 200, todoPayload(resolvedRoot));
        }
        if (req.method === "POST") {
          const body = await readJsonBody(req);
          const { action, revision = null, value = {} } = body;
          if (!ALLOWED_TODO_ACTIONS.has(action)) {
            return sendJson(res, 400, { error: "不支持的待办操作" });
          }
          if (!value || typeof value !== "object" || Array.isArray(value)) {
            return sendJson(res, 400, { error: "待办参数格式无效" });
          }
          const payload = action === "add" ? { ...value, source: "byte" } : value;
          const { store, result } = writeTodos(resolvedRoot, revision, (s) =>
            applyTodoAction(s, action, payload),
          );
          const data = {
            revision: store.revision,
            updatedAt: store.updatedAt,
            counts: todoCounts(store),
            items: store.items,
            result,
          };
          broadcast("todos", { revision: store.revision, at: Date.now() });
          return sendJson(res, 200, data);
        }
        return sendJson(res, 405, { error: "方法不支持" });
      }

      if (url.pathname === "/api/attention/ack") {
        if (!resolvedRoot) {
          return sendJson(res, 404, { error: "未打开项目" });
        }
        if (req.method !== "POST") {
          return sendJson(res, 405, { error: "仅支持 POST" });
        }
        const body = await readJsonBody(req);
        const itemId = typeof body.id === "string" ? body.id.trim() : "";
        if (!itemId) {
          return sendJson(res, 400, { error: "缺少待拍板项 ID" });
        }
        ackAttentionItem(resolvedRoot, itemId);
        const next = buildState();
        lastStateSig = stateSignature(next);
        broadcast("state", next);
        return sendJson(res, 200, { ok: true, attention: next.attention });
      }

      if (url.pathname === "/api/quota") {
        if (!resolvedRoot) {
          return sendJson(res, 404, { error: "未打开项目" });
        }
        if (req.method !== "POST") {
          return sendJson(res, 405, { error: "仅支持 POST" });
        }
        const body = await readJsonBody(req);
        const op = String(body.op || "");
        let args = null;
        if (op === "configure") {
          args = ["configure", "--project", resolvedRoot, "--json"];
          if (body.enabled === true) args.push("--enable");
          else if (body.enabled === false) args.push("--disable");
          if (Array.isArray(body.sets)) {
            for (const item of body.sets.slice(0, 16)) {
              const s = String(item || "").trim();
              if (!/^[a-z][a-z0-9_-]{0,31}=\d{1,3}(\.\d{1,2})?$/.test(s)) {
                return sendJson(res, 400, { error: `阈值格式无效: ${s}` });
              }
              args.push("--set", s);
            }
          }
        } else if (op === "report") {
          const harness = String(body.harness || "").trim().toLowerCase();
          const remaining = Number(body.remaining);
          if (!/^[a-z][a-z0-9_-]{0,31}$/.test(harness) || !Number.isFinite(remaining) || remaining < 0 || remaining > 100) {
            return sendJson(res, 400, { error: "harness 或剩余百分比无效 (0..100)" });
          }
          args = [
            "report",
            "--project",
            resolvedRoot,
            "--harness",
            harness,
            "--remaining",
            String(remaining),
            "--source",
            "desktop",
            "--json",
          ];
        } else if (op === "resume") {
          args = ["resume", "--project", resolvedRoot, "--json"];
        } else if (op === "fallback") {
          const harness = String(body.harness || "").trim().toLowerCase();
          if (!/^[a-z][a-z0-9_-]{0,31}$/.test(harness)) {
            return sendJson(res, 400, { error: "harness 名称无效" });
          }
          const activate = body.activate !== false;
          args = [
            "fallback",
            "--project",
            resolvedRoot,
            "--harness",
            harness,
            ...(activate ? [] : ["--deactivate"]),
            "--json",
          ];
        } else {
          return sendJson(res, 400, { error: "不支持的额度操作" });
        }
        const out = await runQuotaGuard(args);
        if (!out?.ok) {
          return sendJson(res, 400, { ok: false, error: out?.error || "额度操作失败" });
        }
        const next = buildState();
        lastStateSig = stateSignature(next);
        broadcast("state", next);
        return sendJson(res, 200, { ok: true, quota: next.quota, programStatus: next.program?.status });
      }

      if (url.pathname === "/api/hygiene") {
        if (!resolvedRoot) {
          return sendJson(res, 404, { error: "未打开项目" });
        }
        if (req.method !== "POST") {
          return sendJson(res, 405, { error: "仅支持 POST" });
        }
        const out = await runHygienePulse(resolvedRoot);
        if (!out.ok) {
          return sendJson(res, 500, { ok: false, error: out.error });
        }
        const next = buildState();
        lastStateSig = stateSignature(next);
        broadcast("state", next);
        return sendJson(res, 200, { ok: true, pulse: out.pulse, health: next.health });
      }

      if (req.method === "GET" && url.pathname === "/api/events") {
        setSecurityHeaders(res);
        res.writeHead(200, {
          "Content-Type": "text/event-stream; charset=utf-8",
          "Cache-Control": "no-store",
          Connection: "keep-alive",
        });
        sseClients.add(res);
        const initial = buildState();
        lastStateSig = stateSignature(initial);
        res.write(`event: state\ndata: ${JSON.stringify(initial)}\n\n`);
        req.on("close", () => sseClients.delete(res));
        return;
      }

      return sendJson(res, 404, { error: "未找到接口" });
    } catch (err) {
      if (res.headersSent) {
        if (!res.destroyed) res.end();
        return;
      }
      const status = Number.isInteger(err?.status) ? err.status : 400;
      sendJson(res, status, { error: err?.message || "请求失败" });
    }
  });

  server.on("listening", () => {
    const addr = server.address();
    if (rooms && addr && typeof addr === "object") {
      try {
        rooms.publish(addr.port);
        roomsPublished = true;
      } catch {
        roomsPublished = false;
      }
    }
    if (resolvedRoot && !pollTimer) {
      pollTimer = setInterval(() => {
        if (closing || !sseClients.size) return;
        try {
          let emitted = false;
          const next = buildState();
          const sig = stateSignature(next);
          if (sig !== lastStateSig) {
            lastStateSig = sig;
            broadcast("state", next);
            emitted = true;
          }
          const rsig = readRoomsSig();
          if (rsig && rsig !== lastRoomsSig) {
            lastRoomsSig = rsig;
            if (rooms?.project) {
              broadcast("rooms", { project: rooms.project, at: Date.now() });
              emitted = true;
            }
          }
          if (!emitted) {
            for (const res of sseClients) {
              if (!res.destroyed && !res.writableEnded) res.write(": hb\n\n");
            }
          }
        } catch {
          // Keep SSE alive on transient read errors.
        }
      }, POLL_MS);
      pollTimer.unref?.();
    }
  });

  server.closeDesktop = async () => {
    if (closing) return;
    closing = true;
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
    rooms?.shutdown();
    for (const res of sseClients) {
      try {
        res.end();
      } catch {}
    }
    sseClients.clear();
    server.closeAllConnections?.();
    await new Promise((resolve) => {
      if (!server.listening) return resolve();
      server.close(() => resolve());
    });
    rooms?.close();
  };

  return server;
}
