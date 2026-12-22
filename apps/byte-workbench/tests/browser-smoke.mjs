// Optional real Chromium test. CHROME_BIN must point to an installed browser.
// Uses Node's CDP/WebSocket support; no Playwright/Puppeteer dependency.
import { createHash } from "node:crypto";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from "node:fs";
import { join, resolve } from "node:path";
import { tmpdir } from "node:os";
import assert from "node:assert/strict";
import { exchange } from "../../../skills/byte-do/scripts/handoff.mjs";
import { createWorkbench } from "../server.mjs";
import { fixture, nativeFixture } from "./fixtures.mjs";
import { bindAgent, createAgent } from "../../../skills/byte-plan/scripts/agents.mjs";
import { changeBoard, readBoard, writeBoard } from "../../../skills/byte-plan/scripts/workboard.mjs";
const chrome = process.env.CHROME_BIN;
if (!chrome) throw Error("Set CHROME_BIN to an installed Chromium executable.");
const args = process.argv.slice(2),
  out = resolve(args[args.indexOf("--output") + 1] || "browser-results");
mkdirSync(out, { recursive: true });
const profile = mkdtempSync(join(tmpdir(), "byte-office-browser-"));
const f = fixture();
nativeFixture(f);
f.task("earlier-task", "verified", 3);
const image = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jBesAAAAASUVORK5CYII=', 'base64');
writeFileSync(join(f.root, 'reports/check.png'), image);
f.artifacts([{project_id:f.projectId, relative_path:'reports/check.png', sha256:createHash('sha256').update(image).digest('hex')}]);
const server = createWorkbench({
  home: f.home,
  roots: [f.root, f.other],
  config: join(f.base, "config.json"),
  interval: 100,
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const base = "http://127.0.0.1:" + server.address().port;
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
const errors = [],
  checks = [];
try {
  const debug = await new Promise((res, rej) => {
    let text = "";
    const timeout = setTimeout(
      () => rej(Error("Chromium did not start")),
      15000,
    );
    child.stderr.on("data", (data) => {
      text += data;
      const m = text.match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (m) {
        clearTimeout(timeout);
        res(m[1]);
      }
    });
    child.on("error", rej);
    child.on("exit", (code) => {
      clearTimeout(timeout);
      rej(Error("Chromium exited " + code));
    });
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
      msg.error
        ? p.reject(Error(JSON.stringify(msg.error)))
        : p.resolve(msg.result);
    } else if (msg.method === "Runtime.exceptionThrown")
      errors.push(
        msg.params.exceptionDetails.exception?.description ||
          msg.params.exceptionDetails.text,
      );
  });
  const send = (method, params = {}, sessionId) =>
    new Promise((resolve, reject) => {
      const id = ++seq;
      pending.set(id, { resolve, reject });
      ws.send(
        JSON.stringify({
          id,
          method,
          params,
          ...(sessionId ? { sessionId } : {}),
        }),
      );
    });
  const target = await send("Target.createTarget", { url: "about:blank" }),
    { sessionId } = await send("Target.attachToTarget", {
      targetId: target.targetId,
      flatten: true,
    });
  const call = (method, params = {}) => send(method, params, sessionId);
  await call("Runtime.enable");
  await call("Page.enable");
  const evaluate = async (expression) => {
    const r = await call("Runtime.evaluate", {
      expression,
      awaitPromise: true,
      returnByValue: true,
      userGesture: true,
    });
    if (r.exceptionDetails)
      throw Error(
        r.exceptionDetails.exception?.description || r.exceptionDetails.text,
      );
    return r.result.value;
  };
  const until = async (expression, label, limit = 10000) => {
    const start = Date.now();
    while (Date.now() - start < limit) {
      if (await evaluate(expression)) return;
      await new Promise((r) => setTimeout(r, 70));
    }
    const uiError = await evaluate("document.querySelector('#toast')?.textContent || ''");
    throw Error("Timed out: " + label + " " + uiError + " " + errors.join(" "));
  };
  const go = async (url) => {
    await call("Page.navigate", { url });
    await until(
      "location.href===" +
        JSON.stringify(new URL(url).href) +
        " && document.readyState==='complete' && !!document.querySelector('#projects .project')",
      "app loaded",
    );
  };
  const shot = async (name) => {
    const result = await call("Page.captureScreenshot", {
      format: "png",
      captureBeyondViewport: false,
    });
    writeFileSync(join(out, name + ".png"), Buffer.from(result.data, "base64"));
  };
  await call("Emulation.setDeviceMetricsOverride", {
    width: 1536,
    height: 1024,
    deviceScaleFactor: 1,
    mobile: false,
  });
  await go(base);
  assert.equal(
    await evaluate("document.querySelector('#office').hidden"),
    true,
  );
  checks.push("Explicit project selection; no implicit first project");
  const uniqueFloor="!document.querySelector('.wb-tabs,#wb-office,#wb-overview,#wb-graph,#demo') && document.querySelectorAll('#wb-studio:not([hidden])').length===1";
  const desktop=()=>call("Emulation.setDeviceMetricsOverride",{width:1520,height:1060,deviceScaleFactor:1,mobile:false});
  const mobile=()=>call("Emulation.setDeviceMetricsOverride",{width:390,height:844,deviceScaleFactor:1,mobile:true});
  const fits="document.documentElement.scrollWidth<=window.innerWidth && document.querySelector('.px-main').getBoundingClientRect().right<=window.innerWidth+1";
  await go(base+'/?project=demo-office');
  await until("!!document.querySelector('.px-room')","single demo floor");
  assert(await evaluate(uniqueFloor));
  assert(await evaluate("document.querySelector('.px-power').hidden"));
  await evaluate("document.querySelector('#sound').click()");
  assert(await evaluate("document.body.classList.contains('reduced')"));
  await evaluate("document.querySelector('#sound').click()");
  await evaluate("document.querySelector('.px-room').click()");
  await until("!document.querySelector('#inspector').classList.contains('closed')","member details");
  checks.push("One floor, reduced motion, no real telemetry in demo and clickable desk details");
  const projects = await (await fetch(base + "/api/projects")).json(),
    id = projects.projects.find((p) => p.root === f.root).id;
  await go(base + "/?project=" + id);
  await until("!document.querySelector('#office').hidden", "native project snapshot");
  assert.equal(await evaluate("document.querySelector('#people-total').textContent"), "0");
  await evaluate(`(()=>{document.querySelector('.wb-register').click();
    const picker=document.querySelector('.mission-picker');
    picker.querySelectorAll('input[type=checkbox]').forEach(input=>input.checked=true);
    picker.querySelector('button').click();})()`);
  await until(
    "document.querySelector('#people-total').textContent==='3'",
    "native fixture",
  );
  assert.equal(
    await evaluate("document.querySelector('#demo-banner').hidden"),
    true,
  );
  checks.push("Catalog/Bridge sessions appear after explicit display registration");
  // Cooperative documents surface through SSE independently of the Bridge plan.
  const source = "alpha:app:controller", dest = "beta:cli:reviewer";
  const doc = {id:"copy-01",session:source};
  writeFileSync(join(f.root,"request.md"),"Review the attached excerpt");
  const notice = exchange(f.root,"prepare",{...doc,task:"copy review",to:dest,brief:"request.md"});
  await until("!!document.querySelector('#docs-detail > summary')","handoff arrives");
  await evaluate("document.querySelector('#docs-detail > summary').click()");
  await until("!!document.querySelector('.ho-card[data-state=prepared] .wb-action')","copyable reference");
  assert.deepEqual(await evaluate("Array.from(document.querySelectorAll('.ho-card[data-state=prepared] .wb-action'), b=>b.textContent)"),["复制短交接","复制接手命令"]);
  checks.push("Text-only and command pickup options coexist without sending messages");
  const worker={id:doc.id,session:dest};
  exchange(f.root,"take",{...worker,sha:notice.requestSha256});
  writeFileSync(join(f.root,"notes.md"),"<b>looks good</b>");
  const delivery=exchange(f.root,"return",{...worker,result:"notes.md"});
  await until("!!document.querySelector('.ho-card[data-state=returned]')","pending result");
  await evaluate("document.querySelector('.ho-card .ho-file:last-child').click()");
  await until("document.querySelector('.ho-preview pre')?.textContent === '<b>looks good</b>'","hash checked plaintext preview");
  assert.equal(await evaluate("!!document.querySelector('.ho-preview b')"),false);
  writeFileSync(join(f.root,"notes.md"),"changed");
  await evaluate("document.querySelector('.ho-card .ho-file:last-child').click();document.querySelector('.ho-card .ho-file:last-child').click()");
  await until("document.querySelector('.ho-preview pre')?.textContent.includes('引用无效')","stale document blocked");
  writeFileSync(join(f.root,"notes.md"),"<b>looks good</b>");
  exchange(f.root,"review",{...doc,decision:"accept",sha:delivery.result.sha256});
  await until("!!document.querySelector('.ho-card[data-state=accept]')","decision recorded");
  await evaluate("document.querySelector('.ho-filters button:nth-child(3)').click()");
  assert.equal(await evaluate("document.querySelectorAll('.ho-card').length"),0);
  await evaluate("document.querySelector('.ho-filters button:first-child').click()");
  checks.push("Document events arrive over SSE, stale previews fail, filters and decisions stay distinct");
  const taskRow = "document.querySelector('.wb-lane[data-state=attention] .wb-record')";
  await evaluate("document.querySelector('#tasks-detail > summary').click()");
  await until("document.querySelectorAll('.wb-lane[data-state=active] .wb-record').length===1","inline task details");
  await evaluate("document.querySelector('.wb-lane[data-state=active] .wb-record').click()");
  await until("document.querySelector('.task-history')?.childElementCount > 0", "exact SQLite task history");
  assert.match(await evaluate("document.querySelector('.task-deliveries').textContent"), /message-1/);
  await evaluate("document.querySelector('.task-preview').open=true");
  await until("document.querySelector('.task-preview img')?.naturalWidth === 1", "verified screenshot renders");
  const imageUrl = await evaluate("document.querySelector('.task-preview img').src");
  const staleImage = new URL(imageUrl);
  staleImage.searchParams.set("preview", "stale");
  assert.equal((await fetch(staleImage)).status, 400);
  await shot("execution-record");
  await evaluate("document.querySelector('#tasks-panel').open=false");
  await evaluate(`(()=>{const button=[...document.querySelectorAll('.mission-actions button')].find(b=>b.textContent.includes('新建任务方案'));button.click();
    document.querySelector('[aria-label="任务名称"]').value='受控验证方案';
    document.querySelector('[aria-label="目标与方案"]').value='验证原位保存';
    document.querySelector('[aria-label="执行步骤（每行一步）"]').value='保存证据';
    document.querySelectorAll('.mission-related input').forEach(input => input.click());
    document.querySelector('.mission-editor button').click();})()`);
  await until("document.querySelector('.wb-lane[data-state=todo] .wb-record strong')?.textContent==='受控验证方案'", "saved plan on board");
  await evaluate("document.querySelector('.wb-lane[data-state=todo] .wb-record').click()");
  await until("!!document.querySelector('.mission-step')", "board opens exact plan details");
  assert.equal(await evaluate("document.querySelectorAll('[data-execution-id]').length"), 2);
  await evaluate("document.querySelector('[data-execution-id=earlier-task]').click()");
  await until("document.querySelector('.task-history')?.textContent.includes('earlier-task')", "first linked execution shows its own history");
  assert.equal(await evaluate("!!document.querySelector('.task-preview')"), false);
  await evaluate("document.querySelector('[data-execution-id=task-1]').click()");
  await until("document.querySelector('#tasks-panel').open && document.querySelector('.task-history')?.textContent.includes('task-1')", "linked execution opens from plan");
  await evaluate(`(()=>{const row=document.querySelector('.mission-step');row.querySelector('select').value='done';
    row.querySelector('textarea').value=['reports/result.json','reports/check.md'].join(String.fromCharCode(10));
    row.querySelector('button').click();})()`);
  await until("[...document.querySelectorAll('.wb-lane[data-state=done] .wb-record strong')].some(title => title.textContent === '受控验证方案')", "evidence-backed plan status");
  await until("document.querySelector('.mission-step textarea')?.value.split(String.fromCharCode(10)).length===2", "multiple saved evidence references");
  await evaluate("window.scrollTo(0,0)");
  checks.push("Board opens exact Bridge history and saves plan status with multiple evidence references");
  await evaluate(`(()=>{document.querySelector('.mission-actions button:last-child').click();
    const editor=document.querySelector('.mission-editor');
    editor.querySelector('[aria-label="合作名称"]').value='验证小组';
    const rows=[...editor.querySelectorAll('.mission-session')].filter(row=>['main-session','worker-session'].includes(row.querySelector('[type=checkbox]').dataset.nativeId));
    rows.forEach(row=>{row.querySelector('[type=checkbox]').checked=true;row.querySelector('[aria-label]').value='验证';});
    [...editor.querySelectorAll('.mission-checks')].at(-1).querySelector('input').checked=true;
    editor.querySelector('button').click();})()`);
  await until("document.querySelector('.mission-editor').hidden", "collaboration saved");
  await evaluate("document.querySelector('#people-detail summary').click()");
  await until("document.querySelector('.px-coop')?.textContent.includes('验证小组')","collaboration record in roster");
  assert(await evaluate(uniqueFloor));
  checks.push("Planned groups and execution evidence on one page");
  await mobile();
  await until(fits,"mobile fixture fits");
  await evaluate("document.querySelector('#projects-toggle').click()");
  assert.equal(await evaluate("getComputedStyle(document.querySelector('#project-sidebar')).display"),"flex");
  await evaluate("document.querySelector('#add-project').click()");
  assert.equal(await evaluate("document.querySelector('#project-dialog').open"),true);
  await evaluate("document.querySelector('#cancel-dialog').click()");
  checks.push("Mobile project picker and registration dialog");
  const liveAt=args.indexOf("--live");
  if(liveAt>=0){
    await desktop();
    const live=new URL(args[liveAt+1]);
    const projects=(await (await fetch(new URL("/api/projects",live))).json()).projects;
    const id=live.searchParams.get("project") || (projects.length===1 && projects[0].id);
    assert(id,"Select the live project explicitly when more than one project is listed");
    const expected=await (await fetch(new URL("/api/snapshot?project="+id,live))).json();
    const power=await (await fetch(new URL("/api/compute?project="+id,live))).json();
    const legacy=new URL(live);
    legacy.searchParams.set('project',id); legacy.searchParams.set('view','graph');
    await call("Page.navigate",{url:legacy.href});
    await until("document.querySelector('#office-name')?.textContent==="+JSON.stringify(expected.project.name)+" && !location.search.includes('view=') && "+uniqueFloor,"legacy link on single floor");
    if(power.enabled){
      await until("document.querySelector('.power-source')","read-only telemetry",18000);
      assert.equal(await evaluate("document.querySelectorAll('.power-gpu').length"),power.gpu?.value?.length||0);
      if(power.colab?.state==='ok')assert(await evaluate("document.querySelector('.power-colab').textContent.includes('CU')"));
      if(power.jobs?.rows?.length){
        await evaluate("document.querySelector('.power-jobs summary').click()");
        assert(await evaluate("document.querySelectorAll('.power-job').length>0"));
        assert(!await evaluate("document.querySelector('.power-jobs').textContent.includes('ssh -')"));
        await shot("live-receipts");
        await evaluate("document.querySelector('.power-jobs summary').click()");
        checks.push("Remote run receipts expand inline without sensitive commands");
      }
      checks.push("Live server and account counts, no compute commands in the browser");
    }
    assert.equal(await evaluate("Number(document.querySelector('#docs-total').textContent)"),expected.handoffs.length);
    assert.equal(await evaluate("Number(document.querySelector('#people-total').textContent)"),expected.sessions.length);
    if(expected.program?.lanes.length){
      assert.equal(await evaluate("document.querySelectorAll('.px-lane').length"),expected.program.lanes.length);
      assert.equal(await evaluate("document.querySelector('.px-program-title strong').textContent"),expected.program.objective);
      assert.equal(await evaluate("document.querySelector('.px-program').textContent.includes('current.md')"),false);
      if(expected.program.lanes.some(l=>l.current)){
        await evaluate("document.querySelector('.px-lane[aria-expanded]').click()");
        await until("document.querySelector('.px-progress pre')?.textContent.length>25","inline project progress");
        await evaluate("document.querySelector('.px-progress .px-link').click()");
        assert(await evaluate("document.querySelector('.px-progress').hidden"));
      }
      checks.push("Project goal, on-demand progress and delivery status are distinct");
    }
    const displayed = await evaluate("Array.from(document.querySelectorAll('.px-item .px-summary'), n=>n.textContent)");
    for (const text of displayed) assert(expected.board.items.some(t=>t.outcome?.text===text));
    if (displayed.length) {
      await evaluate("document.querySelector('.px-item .px-summary').closest('button').click()");
      await until("document.querySelector('.px-outcome')?.textContent.includes("+JSON.stringify(displayed[0])+")","inspected summary belongs to reviewed document");
      await evaluate("document.querySelector('.px-item').click();window.scrollTo(0,0)");
      checks.push("Reviewed outcomes and individual delivery statuses are distinct");
    }
    await shot("live-studio");
    if(await evaluate("!!document.querySelector('.px-detail .ho-file')")){
      await evaluate("document.querySelector('.px-detail .ho-file').click()");
      await until("document.querySelector('.px-detail pre')?.textContent.length>12","inline content");
      await shot("live-evidence");
      await evaluate("document.querySelector('.px-detail .ho-file').click()");
    }
    await mobile();
    await until(fits,"mobile actual project fits");
    await shot("live-studio-mobile");
    await evaluate("document.querySelector('#tasks-detail > summary').click()");
    await until("document.querySelectorAll('.wb-lane .wb-record').length==="+(expected.tasks.length+expected.board.items.length),"all records in place");
    assert(await evaluate(uniqueFloor));
    checks.push("Old link, live project, inline evidence, complete task counts and mobile layout");
  }
  assert.equal(errors.length, 0, errors.join("\n"));
  writeFileSync(
    join(out, "browser-results.json"),
    JSON.stringify({ passed: checks, errors }, null, 2),
  );
  console.log(JSON.stringify({ checks, errors, output: out }, null, 2));
} finally {
  ws?.close();
  child.kill("SIGTERM");
  await server.closeWorkbench();
  f.cleanup();
  await new Promise((r) => setTimeout(r, 250));
  rmSync(profile, { recursive: true, force: true });
}
