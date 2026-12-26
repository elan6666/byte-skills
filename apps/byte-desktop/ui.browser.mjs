// Headless Chrome CDP smoke & 6-screenshot verification script for Byte Desktop 0.6.
import assert from "node:assert/strict";
import { once } from "node:events";
import { spawn } from "node:child_process";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { randomBytes, randomUUID, createHash } from "node:crypto";
import { DatabaseSync } from "node:sqlite";
import {
  mkdtempSync,
  mkdirSync,
  writeFileSync,
  readFileSync,
  rmSync,
  realpathSync,
} from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";
import { createDesktopServer } from "./server.mjs";
import { hash } from "../byte-workbench/lib/files.mjs";

const CHROME = process.env.CHROME_BIN || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const OUT_DIR = fileURLToPath(new URL("../../.byte-os/handoffs/byte-app-p0-20261225", import.meta.url));
mkdirSync(OUT_DIR, { recursive: true });
const sha = (buf) => createHash("sha256").update(buf).digest("hex");

function writeClaimedHandoff(root, { id, from, to, task, dir }) {
  const briefPath = `${dir}/brief.md`;
  mkdirSync(join(root, dir), { recursive: true });
  const briefBuf = Buffer.from(`# ${task}\n\n隔离界面测试任务单。\n`);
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
  writeFileSync(
    join(hDir, "claimed.json"),
    JSON.stringify({
      version: 1,
      id,
      state: "claimed",
      at: "2026-12-25T10:05:00Z",
      previous: requestSha256,
      actor: to,
    }),
  );
  return requestSha256;
}

function seedFixture(root, nativeHome) {
  const lead = "antigravity:app:ag-lead";
  const req1 = writeClaimedHandoff(root, {
    id: "h-topic1",
    from: lead,
    to: "antigravity:app:ag-topic1",
    task: "课题 1 主攻",
    dir: "lanes/topic1",
  });
  const req2 = writeClaimedHandoff(root, {
    id: "h-editor",
    from: lead,
    to: "codex:app:codex-editor",
    task: "ICML 编辑评分",
    dir: "lanes/editor",
  });

  mkdirSync(join(root, "lanes/topic1/events"), { recursive: true });
  writeFileSync(
    join(root, "lanes/topic1/current.md"),
    "# 课题 1 当前进展\n\n- 完成双留出切分核验，样本数与基线一致\n- 下一阶段比较异质性正则项消融\n\n```text\nsplit=v2 seeds=3 status=ready\n```\n",
  );
  writeFileSync(
    join(root, "lanes/topic1/events/t1-02-ablation.md"),
    "# 消融结果待核\n\n已完成 3 个随机种子的对比运行，请总控核对汇总表。\n",
  );

  mkdirSync(join(root, "lanes/editor/events"), { recursive: true });
  writeFileSync(
    join(root, "lanes/editor/current.md"),
    "# 评审队列状态\n\n- 已按 V6.3 标准复核最近两轮实验报告\n- 建议补充失败条件与反例清单\n",
  );
  for (let i = 1; i <= 6; i++) {
    writeFileSync(
      join(root, `lanes/editor/events/ed-0${i}-decision.md`),
      `# 评审建议 #${i}\n\n请核对第 ${i} 组对照的指标口径。\n`,
    );
  }

  mkdirSync(join(root, "lanes/paused-t2"), { recursive: true });
  writeFileSync(join(root, "lanes/paused-t2/current.md"), "# 课题 2 暂停说明\n\n按指令暂缓执行，保留已有工件。\n");

  mkdirSync(join(root, ".byte-os"), { recursive: true });
  writeFileSync(
    join(root, ".byte-os/program.json"),
    JSON.stringify({
      version: 1,
      status: "active",
      lead,
      leadTitle: "总控兼正式文书",
      computePolicy: "Colab 优先于服务器",
      objective: "推进课题 1（基因扰动）与课题 3（细胞基础模型）双线迭代，保持严格复算与失败反例记录。",
      policy: "lanes/policy.md",
      lanes: [
        {
          id: "topic1",
          owner: "antigravity:app:ag-topic1",
          title: "课题 1 主攻",
          dir: "lanes/topic1",
          handoff: "h-topic1",
          requestSha256: req1,
        },
        {
          id: "editor",
          owner: "codex:app:codex-editor",
          title: "ICML 编辑评分",
          dir: "lanes/editor",
          handoff: "h-editor",
          requestSha256: req2,
        },
      ],
      pausedLanes: [
        {
          id: "topic2",
          owner: "antigravity:app:ag-topic2",
          title: "课题 2（暂缓）",
          dir: "lanes/paused-t2",
          mode: "paused",
        },
      ],
    }),
  );

  // Sample optional compute, evolve-state and research-board for full HUD & 2.5D studio preview
  writeFileSync(
    join(root, ".byte-os/compute-lease.json"),
    JSON.stringify({
      updatedAt: "2026-12-25T22:30:00+08:00",
      priority: "colab_over_gpu0",
      gpu0: { status: "leased", owner: "t3", note: "Stage 1A" },
      gpu1: { status: "reserved_colleague_forbidden", owner: "colleague" },
      colab: {
        balanceCU: 701.9,
        activeAssignments: 1,
        leases: [{ id: "t1-wave2", owner: "ag-topic1", gpuType: "T4", status: "active", budgetCapCU: 15 }],
      },
    }),
  );
  writeFileSync(
    join(root, ".byte-os/evolve-state.json"),
    JSON.stringify({
      lastPulseAt: "2026-12-25T13:30:00Z",
      lastStatus: "healthy",
      pulseCount: 3,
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
          name: "课题 1 · CRISPR 基因扰动",
          owner: "antigravity:app:ag-topic1",
          benchmark_floor: { version: "R6.3f", v63_score: 64.64, target_internal: 76.0, gap_to_target: 11.36 },
        },
        "3": {
          name: "课题 3 · 单细胞基础模型",
          owner: "antigravity:app:ag-topic3",
          benchmark_floor: { version: "v1.5", v63_score: 66.98, target_internal: 76.0, gap_to_target: 9.02 },
        },
      },
    }),
  );
  writeFileSync(
    join(root, ".byte-os/attention.json"),
    JSON.stringify({
      schema: 1,
      updatedAt: "2026-12-25T14:30:00Z",
      pendingCount: 1,
      items: [
        {
          id: "fast:topic1:v160",
          source: "fast_path",
          severity: "P1",
          kind: "milestone_or_blocker",
          title: "课题 1 · v16.0 主检 STOP",
          detail: "signal=STOP · 等待总控/编辑签收换向",
          laneId: "topic1",
          owner: "antigravity:app:ag-topic1",
          sha256: "demo1234",
          acked: false,
          ackedAt: null,
          suggestRoom: {
            title: "课题 1 · v16.0 换向复盘",
            members: ["antigravity:app:ag-lead", "antigravity:app:ag-topic1"],
            template: "路线复盘",
          },
        },
      ],
    }),
  );
  writeFileSync(
    join(root, ".byte-os/quota-guard.json"),
    JSON.stringify({
      schema: 1,
      enabled: true,
      actionOnBreach: "pause_all",
      updatedAt: "2026-12-25T17:05:00Z",
      harnesses: {
        codex: { minRemainingPct: 20, currentRemainingPct: 62, lastCheckedAt: "2026-12-25T17:05:00Z", source: "demo" },
        antigravity: { minRemainingPct: 50, currentRemainingPct: 74, lastCheckedAt: "2026-12-25T17:05:00Z", source: "demo" },
      },
      pauseState: {
        paused: false,
        reason: null,
        breachedHarnesses: [],
        pausedAt: null,
        programPausedByGuard: false,
        programPreviousStatus: null,
      },
    }),
  );

  const codexDir = join(nativeHome, ".codex");
  mkdirSync(codexDir, { recursive: true });
  const cdb = new DatabaseSync(join(codexDir, "state_5.sqlite"));
  cdb.exec("CREATE TABLE threads(id TEXT PRIMARY KEY,title TEXT,name TEXT,cwd TEXT,updated_at INTEGER,model TEXT,archived INTEGER,attached_thread_parent_id TEXT)");
  const now = Math.floor(Date.now() / 1000);
  cdb.prepare("INSERT INTO threads VALUES(?,?,?,?,?,?,?,?)").run("codex-editor", "", "ICML 编辑", root, now - 300, "gpt-5", 0, null);
  cdb.close();

  const agDir = join(nativeHome, ".gemini/antigravity");
  mkdirSync(agDir, { recursive: true });
  const adb = new DatabaseSync(join(agDir, "conversation_summaries.db"));
  adb.exec("PRAGMA user_version=3; CREATE TABLE conversation_summaries(conversation_id TEXT PRIMARY KEY,title TEXT,agent_name TEXT,parent_conversation_id TEXT,last_modified_time INTEGER,killed INTEGER,workspace_uris TEXT)");
  const ws = JSON.stringify([pathToFileURL(root).href.replace(/\/$/, "")]);
  const ia = adb.prepare("INSERT INTO conversation_summaries VALUES(?,?,?,?,?,?,?)");
  ia.run("ag-lead", "总控兼正式文书", "lead", null, now - 60, 0, ws);
  ia.run("ag-topic1", "课题 1 主攻", "t1", null, now - 180, 0, ws);
  adb.close();
}

async function launchChrome(profileDir) {
  const proc = spawn(
    CHROME,
    [
      "--headless=new",
      "--disable-gpu",
      "--no-first-run",
      "--no-default-browser-check",
      "--disable-extensions",
      "--remote-debugging-port=0",
      `--user-data-dir=${profileDir}`,
      "about:blank",
    ],
    { stdio: ["ignore", "ignore", "pipe"] },
  );
  const wsUrl = await new Promise((resolve, reject) => {
    let buf = "";
    const timer = setTimeout(() => reject(Error("Chrome startup timed out")), 15000);
    proc.stderr.on("data", (chunk) => {
      buf += chunk.toString();
      const match = buf.match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (match) {
        clearTimeout(timer);
        resolve(match[1]);
      }
    });
    proc.once("exit", (code) => {
      clearTimeout(timer);
      reject(Error(`Chrome exited early (${code})`));
    });
  });
  return { proc, wsUrl };
}

class CDP {
  constructor(url) {
    this.ws = new WebSocket(url);
    this.seq = 0;
    this.pending = new Map();
    this.errors = [];
    this.ready = new Promise((resolve, reject) => {
      this.ws.addEventListener("open", resolve, { once: true });
      this.ws.addEventListener("error", reject, { once: true });
    });
    this.ws.addEventListener("message", (ev) => {
      const msg = JSON.parse(String(ev.data));
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) reject(Error(msg.error.message || JSON.stringify(msg.error)));
        else resolve(msg.result);
      } else if (msg.method === "Runtime.exceptionThrown") {
        this.errors.push(msg.params?.exceptionDetails?.text || "Runtime exception");
      } else if (msg.method === "Runtime.consoleAPICalled" && msg.params?.type === "error") {
        this.errors.push((msg.params.args || []).map((a) => a.value ?? a.description ?? "").join(" "));
      }
    });
  }
  async send(method, params = {}) {
    await this.ready;
    const id = ++this.seq;
    this.ws.send(JSON.stringify({ id, method, params }));
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
    });
  }
  async eval(expr) {
    const res = await this.send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true });
    if (res.exceptionDetails) throw Error(res.exceptionDetails.exception?.description || res.exceptionDetails.text);
    return res.result?.value;
  }
  async waitFor(fnExpr, timeout = 8000) {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      if (await this.eval(fnExpr)) return;
      await new Promise((r) => setTimeout(r, 80));
    }
    throw Error(`Timeout waiting for: ${fnExpr}`);
  }
  async screenshot(file) {
    const { data } = await this.send("Page.captureScreenshot", { format: "png" });
    writeFileSync(join(OUT_DIR, file), Buffer.from(data, "base64"));
  }
  close() {
    this.ws.close();
  }
}

async function openTab(browserWsUrl) {
  const b = new CDP(browserWsUrl);
  const { targetId } = await b.send("Target.createTarget", { url: "about:blank" });
  b.close();
  const port = new URL(browserWsUrl).port;
  const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const target = targets.find((t) => t.id === targetId);
  assert.ok(target?.webSocketDebuggerUrl);
  const page = new CDP(target.webSocketDebuggerUrl);
  await page.send("Page.enable");
  await page.send("Runtime.enable");
  await page.send("Network.enable");
  return page;
}

async function setViewport(page, width, height) {
  await page.send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 2, mobile: false });
}

async function mcpCall(origin, projectId, token, tool, args, meta = {}) {
  const res = await fetch(`${origin}/mcp/rooms/${projectId}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify({
      jsonrpc: "2.0",
      id: randomUUID(),
      method: "tools/call",
      params: { name: tool, arguments: args, _meta: meta },
    }),
  });
  const json = await res.json();
  if (json.error || json.result?.isError) throw Error(`MCP ${tool} failed: ${JSON.stringify(json)}`);
  return JSON.parse(json.result.content[0].text);
}

const base = realpathSync(mkdtempSync(join(tmpdir(), "byte-ui-06-")));
const profileDir = join(base, "chrome");
const dataHome = join(base, "data");
const nativeHome = join(base, "native");
const root = join(base, "research-demo");
mkdirSync(profileDir, { recursive: true });
mkdirSync(dataHome, { recursive: true, mode: 0o700 });
mkdirSync(nativeHome, { recursive: true, mode: 0o700 });
mkdirSync(root, { recursive: true });
seedFixture(root, nativeHome);

const welcomeSecret = randomBytes(32).toString("hex");
const projectSecret = randomBytes(32).toString("hex");
const welcomeServer = createDesktopServer({ root: null, nativeHome, dataHome, secret: welcomeSecret });
const projectServer = createDesktopServer({ root, nativeHome, dataHome, secret: projectSecret });
let chromeProc = null;
let page = null;

try {
  welcomeServer.listen(0, "127.0.0.1");
  projectServer.listen(0, "127.0.0.1");
  await Promise.all([once(welcomeServer, "listening"), once(projectServer, "listening")]);

  const welcomeOrigin = `http://127.0.0.1:${welcomeServer.address().port}`;
  const projectOrigin = `http://127.0.0.1:${projectServer.address().port}`;
  const projectId = hash(root).slice(0, 24);
  const configDir = join(dataHome, ".config/byte-workbench/rooms", projectId);
  const keys = JSON.parse(readFileSync(join(configDir, "keys.json"), "utf8"));

  const { proc, wsUrl } = await launchChrome(profileDir);
  chromeProc = proc;
  page = await openTab(wsUrl);
  await setViewport(page, 1440, 900);
  await page.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "light" }] });

  // 1. Welcome (light)
  await page.send("Network.setCookie", { name: "byteDesktop", value: welcomeSecret, url: welcomeOrigin, httpOnly: true });
  await page.send("Page.navigate", { url: welcomeOrigin + "/" });
  await page.waitFor("document.querySelector('.welcome-title')?.textContent === 'Byte'");
  assert.equal(await page.eval("document.documentElement.scrollWidth <= window.innerWidth"), true);
  await page.screenshot("v06-welcome.png");

  // 2. Overview (light): expand topic1 lane and verify current.md text renders
  await page.send("Network.setCookie", { name: "byteDesktop", value: projectSecret, url: projectOrigin, httpOnly: true });
  await page.send("Page.navigate", { url: projectOrigin + "/" });
  await page.waitFor("document.querySelector('#status-text')?.textContent === '运行中'");
  await page.eval("document.querySelectorAll('button.lane-trigger')[0].click()");
  await page.waitFor("document.querySelector('.doc-box')?.textContent.includes('完成双留出切分核验')");
  assert.equal(await page.eval("document.documentElement.scrollWidth <= window.innerWidth"), true);
  await page.screenshot("v06-overview.png");

  // 3. Overview (dark)
  await page.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "dark" }] });
  await new Promise((r) => setTimeout(r, 120));
  await page.screenshot("v06-overview-dark.png");
  await page.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "light" }] });

  // 4. Rooms flow: switch -> create (all members) -> @codex-editor wake -> MCP read/ack/post -> review -> promote todo
  await page.eval("window.byte.tab('rooms')");
  await page.waitFor("!!document.querySelector('.rooms-side-head .text-btn')");
  await page.eval("document.querySelector('.rooms-side-head .text-btn').click()");
  await page.waitFor("!!document.querySelector('.inline-form input.input')");
  await page.eval(`(() => {
    const inp = document.querySelector('.inline-form input.input');
    inp.value = '复核双留出消融口径';
    inp.dispatchEvent(new Event('input', { bubbles: true }));
    for (const cb of document.querySelectorAll('.member-checks input[type="checkbox"]')) {
      if (!cb.checked && !cb.disabled) cb.click();
    }
    document.querySelector('.inline-form button[type="submit"]').click();
  })()`);
  await page.waitFor("document.querySelector('.room-title')?.textContent === '复核双留出消融口径'");

  const roomId = await page.eval(`fetch('/api/rooms',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op:'list'})}).then(r=>r.json()).then(d=>d.rooms[0].id)`);

  await page.eval(`(() => {
    const sel = document.querySelector('.composer .select');
    sel.value = 'codex:app:codex-editor';
    sel.dispatchEvent(new Event('change', { bubbles: true }));
    const wake = document.querySelector('.wake-check input');
    wake.checked = true;
    wake.dispatchEvent(new Event('change', { bubbles: true }));
    const ta = document.querySelector('.composer textarea');
    ta.value = '请按 V6.3 口径复核这组消融是否具备可推翻反例。';
    ta.dispatchEvent(new Event('input', { bubbles: true }));
    document.querySelector('.composer .primary-btn').click();
  })()`);
  await page.waitFor("document.querySelectorAll('.msg').length === 1");

  await mcpCall(projectOrigin, projectId, keys.codex, "room_read", { roomId, after: 0 }, { threadId: "codex-editor" });
  await mcpCall(projectOrigin, projectId, keys.codex, "room_ack", { roomId, seq: 1, requestId: randomUUID() }, { threadId: "codex-editor" });
  await mcpCall(
    projectOrigin,
    projectId,
    keys.codex,
    "room_post",
    {
      roomId,
      requestId: randomUUID(),
      text: "已核对：反例条件齐备，建议把失败样本编号写入项目待办。",
      replyTo: 1,
    },
    { threadId: "codex-editor" },
  );

  await page.waitFor("document.querySelectorAll('.msg').length === 2");
  await page.waitFor("[...document.querySelectorAll('.receipt-line .text-btn')].some(b => b.textContent === '核对')");
  await page.eval("[...document.querySelectorAll('.receipt-line .text-btn')].find(b => b.textContent === '核对').click()");
  await page.waitFor("[...document.querySelectorAll('.receipt-line .text-btn')].some(b => b.textContent === '转待办')");
  await page.eval("[...document.querySelectorAll('.receipt-line .text-btn')].find(b => b.textContent === '转待办').click()");
  await page.waitFor("[...document.querySelectorAll('.receipt-line .text-btn')].some(b => b.textContent === '已转待办')");
  await new Promise((r) => setTimeout(r, 200));
  assert.equal(await page.eval("document.documentElement.scrollWidth <= window.innerWidth"), true);
  await page.screenshot("v06-rooms.png");

  // 5. Todos tab: verify promoted todo + add one via Enter
  await page.eval("window.byte.tab('todos')");
  await page.waitFor("document.querySelectorAll('.todo-row').length === 1");
  await page.eval(`(() => {
    const inp = document.querySelector('.todo-add input');
    inp.value = '补齐反例样本清单';
    inp.dispatchEvent(new Event('input', { bubbles: true }));
    document.querySelector('.todo-add').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
  })()`);
  await page.waitFor("document.querySelectorAll('.todo-row').length === 2");
  assert.equal(await page.eval("document.documentElement.scrollWidth <= window.innerWidth"), true);
  await page.screenshot("v06-todos.png");

  // 6. Narrow 800x760 (overview)
  await page.eval("window.byte.tab('overview')");
  await setViewport(page, 800, 760);
  await new Promise((r) => setTimeout(r, 150));
  assert.equal(await page.eval("document.documentElement.scrollWidth <= window.innerWidth"), true);
  await page.screenshot("v06-narrow.png");

  assert.deepEqual(page.errors, [], `Browser errors: ${page.errors.join("; ")}`);
  console.log("ui.browser.mjs passed: 6 screenshots saved, 0 JS errors.");
} catch (err) {
  if (page) {
    console.error("Browser errors:", page.errors);
    try {
      console.error("Body text:", await page.eval("document.body?.innerText?.slice(0, 400)"));
    } catch {}
  }
  throw err;
} finally {
  page?.close();
  if (chromeProc && chromeProc.exitCode === null) {
    chromeProc.kill("SIGTERM");
    await Promise.race([once(chromeProc, "exit"), new Promise((r) => setTimeout(r, 3000))]);
    if (chromeProc.exitCode === null) {
      chromeProc.kill("SIGKILL");
      await Promise.race([once(chromeProc, "exit"), new Promise((r) => setTimeout(r, 1000))]);
    }
  }
  await Promise.all([welcomeServer.closeDesktop(), projectServer.closeDesktop()]);
  rmSync(base, { recursive: true, force: true, maxRetries: 10, retryDelay: 150 });
}
