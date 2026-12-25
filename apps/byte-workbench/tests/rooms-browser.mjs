// Headless Chromium verification for Byte Rooms P0 + minimalist Antigravity-inspired desktop shell.
// Zero foreground windows; uses Node built-in WebSocket CDP against an isolated temp project.
import { spawn } from "node:child_process";
import { once } from "node:events";
import { randomBytes, randomUUID } from "node:crypto";
import {
  cpSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  realpathSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
import { createWorkbench } from "../server.mjs";
import { hash } from "../lib/files.mjs";

const chrome = process.env.CHROME_BIN;
if (!chrome) throw Error("Set CHROME_BIN to an installed Chromium executable.");

const out = resolve(process.argv[2] || "browser-results");
mkdirSync(out, { recursive: true });
const home = realpathSync(mkdtempSync(join(tmpdir(), "byte-room-ui-")));
const root = join(home, "reading-club");
const profile = mkdtempSync(join(tmpdir(), "byte-room-chrome-"));
const desktopDir = fileURLToPath(new URL("../../byte-desktop/", import.meta.url));
const publicDir = fileURLToPath(new URL("../public/", import.meta.url));

const codexLead = "codex:app:designer-a";
const agLead = "antigravity:app:lead-c";
const agPeer = "antigravity:app:observer-c";
const codexPeer = "codex:app:reviewer-b";
mkdirSync(join(root, ".byte-os"), { recursive: true });
writeFileSync(
  join(root, ".byte-os/program.json"),
  JSON.stringify({
    version: 1,
    status: "active",
    objective: "雨天读书会研讨室与极简工作台双视图验收",
    policy: "policy.md",
    lead: agLead,
    leadTitle: "主思考 C",
    lanes: [
      {
        id: "observer",
        dir: "work/observer",
        handoff: "observer",
        requestSha256: "0".repeat(64),
        owner: agPeer,
        title: "观察员 C2",
      },
      {
        id: "designer",
        dir: "work/designer",
        handoff: "designer",
        requestSha256: "0".repeat(64),
        owner: codexLead,
        title: "设计师 A",
      },
      {
        id: "reviewer",
        dir: "work/reviewer",
        handoff: "reviewer",
        requestSha256: "0".repeat(64),
        owner: codexPeer,
        title: "复核员 B",
      },
    ],
  }),
);

// Build a clean temp public overlay with desktop.js/desk.js/desktop.css without touching source public/.
const stageHtml = readFileSync(join(publicDir, "index.html"), "utf8")
  .replace("</head>", '<link rel="stylesheet" href="desktop.css" /></head>')
  .replace(
    '<script type="module" src="app.js">',
    '<script type="module" src="desktop.js"></script><script type="module" src="app.js">',
  );

// Inject desktop overlay directly at HTTP layer via wrapper server? Simpler: temporarily write no files to repo;
// use a tiny reverse-handler around createWorkbench that serves desktop assets and patched index.html.
import http from "node:http";
const secret = randomBytes(32).toString("hex");
const wbServer = createWorkbench({
  home,
  roots: [root],
  discover: false,
  rooms: true,
  config: join(home, "catalog.json"),
  desktop: { secret, dataHome: home },
});
await once(wbServer.listen(0, "127.0.0.1"), "listening");
const wbPort = wbServer.address().port;
const projId = hash(root).slice(0, 24);
const keys = JSON.parse(
  readFileSync(join(home, ".config/byte-workbench/rooms", projId, "keys.json"), "utf8"),
);

// Serve desktop assets from the exact same origin by proxying everything else to wbServer.
const desktopAssets = {
  "/desktop.css": ["text/css; charset=utf-8", readFileSync(join(desktopDir, "desktop.css"))],
  "/desk.js": ["text/javascript; charset=utf-8", readFileSync(join(desktopDir, "desk.js"))],
  "/actions.js": ["text/javascript; charset=utf-8", readFileSync(join(desktopDir, "actions.mjs"))],
  "/desktop.js": [
    "text/javascript; charset=utf-8",
    Buffer.from(
      readFileSync(join(desktopDir, "desktop.js"), "utf8").replace("actions.mjs", "actions.js"),
    ),
  ],
};
const proxy = http.createServer((req, res) => {
  const url = new URL(req.url, `http://${req.headers.host}`);
  if (desktopAssets[url.pathname]) {
    const [type, body] = desktopAssets[url.pathname];
    res.writeHead(200, { "Content-Type": type, "Cache-Control": "no-store" });
    return res.end(body);
  }
  if (url.pathname === "/") {
    res.writeHead(200, {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "Set-Cookie": `byteDesktop=${secret}; Path=/; HttpOnly`,
    });
    return res.end(stageHtml);
  }
  const upstream = http.request(
    {
      hostname: "127.0.0.1",
      port: wbPort,
      path: req.url,
      method: req.method,
      headers: {
        ...req.headers,
        host: `127.0.0.1:${wbPort}`,
        ...(req.headers.origin ? { origin: `http://127.0.0.1:${wbPort}` } : {}),
        cookie: `byteDesktop=${secret}`,
      },
    },
    (up) => {
      res.writeHead(up.statusCode, up.headers);
      up.pipe(res);
    },
  );
  req.pipe(upstream);
  upstream.on("error", (e) => {
    res.writeHead(502);
    res.end(e.message);
  });
});
await once(proxy.listen(0, "127.0.0.1"), "listening");
const base = "http://127.0.0.1:" + proxy.address().port;

const opCall = async (op, args = {}) => {
  const res = await fetch(`http://127.0.0.1:${wbPort}/api/rooms?project=${projId}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Origin: `http://127.0.0.1:${wbPort}`,
      Cookie: `byteDesktop=${secret}`,
      Authorization: "Bearer " + keys.operator,
    },
    body: JSON.stringify({ op, ...args }),
  });
  const data = await res.json();
  if (!res.ok) throw Error(data.error || String(res.status));
  return data;
};
const mcpCall = async (client, threadId, name, args) => {
  const res = await fetch(`http://127.0.0.1:${wbPort}/mcp/rooms/${projId}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: "Bearer " + keys[client],
    },
    body: JSON.stringify({
      jsonrpc: "2.0",
      id: 1,
      method: "tools/call",
      params: { name, _meta: { threadId }, arguments: args },
    }),
  });
  const data = await res.json();
  if (data.result?.isError) throw Error(data.result.content[0].text);
  return JSON.parse(data.result.content[0].text);
};

const { roomId } = await opCall("create", {
  requestId: randomUUID(),
  title: "雨檐绘换 · P0 回执与极简布局验收",
  members: [agLead, agPeer, codexLead, codexPeer],
});
// Seed an introductory message + a passive mention + a coordinator wake message in full 5-stage ready-to-review state.
await opCall("post", {
  roomId,
  requestId: randomUUID(),
  text: "今天只核对两件事：各原会话的唤醒边界状态，以及极简桌面版的回执可读性。",
});
const mPassive = await opCall("post", {
  roomId,
  requestId: randomUUID(),
  text: "C2，先留一条普通点名记录，确认默认不触发唤醒。",
  mention: agPeer,
});
const mWake = await opCall("post", {
  roomId,
  requestId: randomUUID(),
  text: "B，请你核对雨天换书区的三段时长，并给出四字验收标记。",
  mention: codexPeer,
  wake: true,
});
const claimed = await opCall("dispatch", { roomId, target: codexPeer });
await opCall("dispatch", {
  roomId,
  target: codexPeer,
  ticket: claimed.event.ticket,
  result: "sent",
});
await mcpCall("codex", "reviewer-b", "room_read", { roomId, after: mWake.seq - 1 });
await mcpCall("codex", "reviewer-b", "room_ack", { roomId, seq: mWake.seq, requestId: randomUUID() });
await mcpCall("codex", "reviewer-b", "room_post", {
  roomId,
  requestId: randomUUID(),
  replyTo: mWake.seq,
  text: "已核对：收伞擦手 5 分钟 + 画卡选书 10 分钟 + 窗边试读 15 分钟 = 30 分钟，验收标记「雨绘可换」。",
});

// Start a real bounded waiting reader for reviewer-b so UI shows live 等待中 status.
const acWait = new AbortController();
const waitPromise = fetch(`http://127.0.0.1:${wbPort}/mcp/rooms/${projId}`, {
  method: "POST",
  signal: acWait.signal,
  headers: { "Content-Type": "application/json", Authorization: "Bearer " + keys.codex },
  body: JSON.stringify({
    jsonrpc: "2.0",
    id: 2,
    method: "tools/call",
    params: {
      name: "room_read",
      _meta: { threadId: "reviewer-b" },
      arguments: { roomId, after: 4, waitSeconds: 20 },
    },
  }),
}).catch(() => null);

// Start headless Chrome
const child = spawn(
  chrome,
  [
    "--headless",
    "--disable-gpu",
    "--no-sandbox",
    "--no-first-run",
    "--remote-debugging-port=0",
    "--user-data-dir=" + profile,
    "about:blank",
  ],
  { stdio: ["ignore", "ignore", "pipe"] },
);
let ws;
const errors = [];
try {
  const debug = await new Promise((res, rej) => {
    let text = "";
    const t = setTimeout(() => rej(Error("Chromium did not start")), 15000);
    child.stderr.on("data", (d) => {
      text += d;
      const m = text.match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (m) { clearTimeout(t); res(m[1]); }
    });
    child.on("error", rej);
    child.on("exit", (c) => { clearTimeout(t); rej(Error("Chromium exited " + c)); });
  });
  ws = new WebSocket(debug);
  await once(ws, "open");
  let seq = 0;
  const pending = new Map();
  ws.addEventListener("message", (e) => {
    const msg = JSON.parse(e.data);
    if (msg.id) {
      const p = pending.get(msg.id);
      if (!p) return;
      pending.delete(msg.id);
      msg.error ? p.reject(Error(JSON.stringify(msg.error))) : p.resolve(msg.result);
    } else if (msg.method === "Runtime.exceptionThrown") {
      errors.push(msg.params.exceptionDetails.exception?.description || msg.params.exceptionDetails.text);
    }
  });
  const send = (method, params = {}, sessionId) =>
    new Promise((res, rej) => {
      const id = ++seq;
      pending.set(id, { resolve: res, reject: rej });
      ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
    });
  const target = await send("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await send("Target.attachToTarget", { targetId: target.targetId, flatten: true });
  const call = (m, p = {}) => send(m, p, sessionId);
  await call("Runtime.enable");
  await call("Page.enable");
  const evalJs = async (expr) => {
    const r = await call("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true, userGesture: true });
    if (r.exceptionDetails) throw Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
    return r.result.value;
  };
  const until = async (expr, label, limit = 10000) => {
    const start = Date.now();
    while (Date.now() - start < limit) {
      if (await evalJs(expr)) return;
      await new Promise((r) => setTimeout(r, 80));
    }
    throw Error("Timed out waiting for: " + label + " | errors: " + errors.join("; "));
  };
  const shot = async (name) => {
    const r = await call("Page.captureScreenshot", { format: "png", captureBeyondViewport: false });
    writeFileSync(join(out, name), Buffer.from(r.data, "base64"));
  };

  await call("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 2, mobile: false });
  await call("Page.navigate", { url: `${base}/?project=${projId}#rooms=${keys.operator}` });
  await until("!!document.querySelector('.dr-receipt') && document.querySelectorAll('.dr-log article').length === 4", "room rendered");

  // 1) Minimal shell check: rail has exactly 3 icon buttons + brand mark, no visible workflow button in sidebar.
  assert.equal(await evalJs("document.querySelectorAll('.bd-rail .bd-icon').length"), 3);
  assert.equal(await evalJs("document.querySelector('#byte-library').hidden"), true);
  assert.equal(await evalJs("document.querySelectorAll('.bd-face').length >= 3"), true);
  assert(await evalJs("document.querySelector('.dr-seats').textContent.includes('等待中')"), "waiting seat visible");
  assert(await evalJs("document.querySelector('.bd-info').textContent.includes('独立冷唤醒')"), "wake boundary card visible");

  // 2) Passive mention receipt + coordinator 5-stage receipt before review.
  const passiveBadge = await evalJs(`document.querySelector('[data-seq="${mPassive.seq}"] .dr-route')?.textContent`);
  assert.equal(passiveBadge, "点名 · 待接手");
  const wakeBadge = await evalJs(`document.querySelector('[data-seq="${mWake.seq}"] .dr-route')?.textContent`);
  assert.equal(wakeBadge, "协调转发 · 已发");
  assert(await evalJs(`document.querySelector('[data-seq="${mWake.seq}"] .dr-receipt')?.textContent.includes('仅讨论 · 非任务验收')`));

  // 3) Composer default unchecked & dynamic wake hints for all 3 reachable modes.
  assert.equal(await evalJs("document.querySelector('#dr-wake-opt').hidden"), true);
  await evalJs(`(()=>{const s=document.querySelector('#dr-mention');s.value=${JSON.stringify(codexPeer)};s.dispatchEvent(new Event('change'));})()`);
  assert.equal(await evalJs("document.querySelector('#dr-wake-opt').hidden"), false);
  assert.equal(await evalJs("document.querySelector('#dr-wake').checked"), false);
  await evalJs(`(()=>{const w=document.querySelector('#dr-wake');w.checked=true;w.dispatchEvent(new Event('change'));})()`);
  assert.equal(await evalJs("document.querySelector('#dr-wake-hint').textContent"), "对方已在等待，将即时取回（非冷唤醒）");

  await evalJs(`(()=>{const s=document.querySelector('#dr-mention');s.value=${JSON.stringify(codexLead)};s.dispatchEvent(new Event('change'));})()`);
  assert(await evalJs("document.querySelector('#dr-wake-hint').textContent.includes('Codex 协调会话转发')"));

  await evalJs(`(()=>{const s=document.querySelector('#dr-mention');s.value=${JSON.stringify(agPeer)};s.dispatchEvent(new Event('change'));})()`);
  assert(await evalJs("document.querySelector('#dr-wake-hint').textContent.includes('send_message')"));

  // Put a draft in composer, then click 核对回复 -> must keep draft AND light up all 5 stages + bridge buttons!
  await evalJs(`document.querySelector('#dr-message').value = '草稿保留核验';`);
  await evalJs(`document.querySelector('[data-seq="${mWake.seq}"] .dr-review-btn').click();`);
  await until(`document.querySelector('[data-seq="${mWake.seq}"] .dr-stage:last-child')?.dataset.done === 'true'`, "review completed");
  assert.equal(await evalJs("document.querySelector('#dr-message').value"), "草稿保留核验");
  assert.equal(await evalJs("document.documentElement.scrollWidth <= window.innerWidth"), true);

  // Promote reviewed reply into project Todos via light bridge button.
  await evalJs(`document.querySelector('[data-seq="${mWake.seq}"] .dr-bridge-btn').click();`);
  await until(`document.querySelector('[data-seq="${mWake.seq}"] .dr-bridge-btn')?.textContent === '已转待办'`, "promoted to todo");

  // Add a same-project Antigravity coordinator wake post so screenshot shows passive + codex + AG coordinator!
  await opCall("post", {
    roomId,
    requestId: randomUUID(),
    text: "C2，已通过同项目 Antigravity 协调转发队列等待原生 send_message 唤醒。",
    mention: agPeer,
    wake: true,
  });
  await until("document.querySelectorAll('.dr-log article').length === 5", "AG coord message rendered");
  // Reset mention dropdown to clean default state for desktop screenshot.
  await evalJs(`(()=>{const m=document.querySelector('#dr-message');m.value='';const s=document.querySelector('#dr-mention');s.value='';s.dispatchEvent(new Event('change'));})()`);
  await evalJs(`(()=>{const l=document.querySelector('.dr-log');l.scrollTop=l.scrollHeight;})()`);
  await new Promise((r) => setTimeout(r, 150));
  await shot("p0-room-desktop.png");

  // Switch to Workbench tab (1440x900) and verify minimalist Antigravity aesthetic + promoted todo!
  await evalJs(`document.querySelectorAll('.bd-seg-btn')[1].click();`);
  await until("!!document.querySelector('.clean-hero') && document.querySelector('#wb-todos')?.textContent.includes('雨天换书区')", "workbench rendered with promoted todo");
  assert.equal(await evalJs("getComputedStyle(document.querySelector('.app .topbar')).display"), "none");
  assert.equal(await evalJs("getComputedStyle(document.querySelector('#rooms-open')).display"), "none");
  assert.equal(await evalJs("document.documentElement.scrollWidth <= window.innerWidth"), true);
  await new Promise((r) => setTimeout(r, 150));
  await shot("p0-workbench-desktop.png");

  // Switch back to room for narrow viewport check (680x840).
  await evalJs(`document.querySelectorAll('.bd-seg-btn')[0].click();`);
  await until("document.querySelectorAll('.dr-log article').length === 5", "back to room");
  await call("Emulation.setDeviceMetricsOverride", { width: 680, height: 840, deviceScaleFactor: 2, mobile: false });
  await evalJs(`(()=>{const l=document.querySelector('.dr-log');l.scrollTop=l.scrollHeight;})()`);
  await new Promise((r) => setTimeout(r, 150));
  assert.equal(await evalJs("document.documentElement.scrollWidth <= window.innerWidth"), true);
  await shot("p0-room-narrow.png");

  assert.equal(errors.length, 0, errors.join("\n"));
  console.log(JSON.stringify({ ok: true, out, errors }));
} finally {
  acWait.abort();
  await waitPromise;
  ws?.close();
  child.kill("SIGTERM");
  proxy.close();
  await wbServer.closeWorkbench();
  await new Promise((r) => setTimeout(r, 200));
  rmSync(profile, { recursive: true, force: true });
  rmSync(home, { recursive: true, force: true });
}
