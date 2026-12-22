#!/usr/bin/env node
// Cooperative document exchange. Records are references, never execution authority.
import { createHash, randomUUID } from 'node:crypto';
import {
  closeSync, constants, fstatSync, linkSync, lstatSync, mkdirSync, openSync,
  readFileSync, readdirSync, realpathSync, unlinkSync, watch, writeFileSync,
} from 'node:fs';
import { join } from 'node:path';
import { parseArgs } from 'node:util';
import { setTimeout as sleep } from 'node:timers/promises';

const sha = value => createHash('sha256').update(value).digest('hex');
const digest = /^[a-f0-9]{64}$/;
const safeId = /^[a-z0-9][a-z0-9_-]{0,95}$/;
const endpoint = /^[a-z][a-z0-9_-]{0,39}:(app|cli):[A-Za-z0-9._-]{1,180}$/;
const steps = ['prepared', 'claimed', 'returned', 'reviewed'];
const base = '.byte-os/handoffs';
function check(ok, message) { if (!ok) throw Error(message); }
function validPath(path) {
  check(typeof path === 'string' && path.length <= 600 && !/[\\:\x00-\x1f]/.test(path)
    && path.split('/').every(p => p && p !== '.' && p !== '..' && p !== '.git' && !p.startsWith('.env')),
    'Expected a project-relative document path');
}
function folder(root, name, create = false) {
  let dir = realpathSync(root);
  for (const part of name.split('/').filter(Boolean)) {
    dir = join(dir, part);
    if (create) {
      try { mkdirSync(dir, { mode: 0o700 }); } catch (e) { if (e.code !== 'EEXIST') throw e; }
    }
    check(lstatSync(dir).isDirectory(), 'Linked or invalid handoff directory');
  }
  return dir;
}
function bytes(root, path, max = 262144) {
  validPath(path);
  const parts = path.split('/'), name = parts.pop();
  const file = join(folder(root, parts.join('/')), name);
  check(lstatSync(file).isFile(), 'Expected a regular unlinked document');
  const fd = openSync(file, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const stat = fstatSync(fd);
    check(stat.isFile() && stat.size > 0 && stat.size <= max, 'Empty or oversized document');
    const data = readFileSync(fd);
    check(data.length === stat.size && !data.includes(0), 'Document changed or is binary');
    return data;
  } finally { closeSync(fd); }
}
function reference(root, path) {
  check(/\.(md|txt|json|csv|mdx|jsonl)$/i.test(path), 'Use a small text document or manifest');
  const data = bytes(root,path);
  new TextDecoder('utf-8',{fatal:true}).decode(data);
  return {path, sha256:sha(data)};
}
function verified(root, ref) {
  const data = bytes(root, ref.path);
  check(sha(data) === ref.sha256, 'Document changed: ' + ref.path);
  return new TextDecoder('utf-8', {fatal:true}).decode(data);
}
// Publish complete files without replacing another writer’s claim, even on a retry.
function publish(dir, name, content) {
  const tmp = join(dir, '.' + randomUUID());
  writeFileSync(tmp, content, {flag:'wx', mode:0o600});
  try { linkSync(tmp, join(dir, name)); return true; }
  catch (e) { if (e.code !== 'EEXIST') throw e; return false; }
  finally { unlinkSync(tmp); }
}
function validateRef(ref) {
  validPath(ref?.path);
  check(typeof ref.sha256==='string' && digest.test(ref.sha256) && /\.(md|txt|json|csv|mdx|jsonl)$/i.test(ref.path), 'Invalid document reference');
}
function readRecord(root, id) {
  check(safeId.test(id) && typeof id === 'string', 'Invalid delivery ID');
  const dir = base + '/' + id;
  const events = [];
  for (const state of steps) {
    let data;
    try { data = bytes(root, dir + '/' + state + '.json', 8192); }
    catch (e) {
      if (e.code !== 'ENOENT' || !events.length) throw e;
      // Reject a missing predecessor rather than displaying a later state as work to repeat.
      const later = steps.slice(events.length+1);
      if (later.length && readdirSync(folder(root,dir)).some(n=>later.some(k=>n===k+'.json'))) {
        // A concurrent publisher may have just filled the gap.
        try { data = bytes(root,dir+'/'+state+'.json',8192); }
        catch { throw Error('Incomplete handoff chain'); }
      } else break;
    }
    const event = JSON.parse(data);
    check(event.id === id && event.state === state && event.version === 1 && Number.isFinite(Date.parse(event.at)),
      'Invalid handoff event');
    if (!events.length) {
      check(endpoint.test(event.from) && endpoint.test(event.to) && event.from !== event.to
        && typeof event.task === 'string' && event.task.trim() && event.task.length <= 100, 'Invalid participants or task');
      validateRef(event.brief);
    } else {
      check(event.previous === events.at(-1).hash && event.actor === (state === 'reviewed' ? events[0].from : events[0].to),
        'Handoff chain or actor mismatch');
      if (state === 'returned') validateRef(event.result);
      if (state === 'reviewed') check(['accept','revise'].includes(event.decision), 'Invalid decision');
    }
    events.push({...event, hash:sha(data)});
  }
  const [start, claimed, returned, reviewed] = events;
  return {id, task:start.task, from:start.from, to:start.to, brief:start.brief,
    requestSha256:start.hash, state:events.at(-1).state, result:returned?.result, decision:reviewed?.decision,
    createdAt:start.at, claimedAt:claimed?.at, returnedAt:returned?.at, reviewedAt:reviewed?.at,
    updatedAt:events.at(-1).at, head:events.at(-1).hash, evidence:'cooperative'};
}
// List metadata only. Neither the dashboard nor registration opens the referenced documents.
export function handoffs(root) {
  let dir;
  try { dir = folder(root, base); } catch (e) { if (e.code === 'ENOENT') return []; throw e; }
  return readdirSync(dir).filter(id=>safeId.test(id)).map(id => {
    try { return readRecord(root, id); }
    catch { return {id, state:'invalid'}; }
  }).sort((a,b)=>(b.updatedAt || '').localeCompare(a.updatedAt || ''));
}
export function readHandoffDocument(root, id, kind, hash) {
  check(['brief','result'].includes(kind), 'Invalid document type');
  const ref = readRecord(root, id)[kind];
  check(ref && ref.sha256 === hash, 'Stale document reference');
  return verified(root, ref);
}
// Bounded routing hints at project entry. Never attach document text implicitly.
export function handoffHints(root, endpointId) {
  check(endpoint.test(endpointId),'Invalid endpoint');
  const pending = handoffs(root).filter(r=>
    (r.to===endpointId && ['prepared','claimed'].includes(r.state)) ||
    (r.from===endpointId && r.state==='returned'));
  return {count:pending.length, recent:pending.slice(0,5).map(({id,task,state,requestSha256})=>
    ({id,task,state,requestSha256}))};
}
function sameActor(record, session) {
  check([record.from, record.to].includes(session), 'Not a participant in this handoff');
}
// A copyable locator only. Never spawn a peer or execute document content.
export function pickupCommand(root, r) {
  check(r.state === 'prepared' && endpoint.test(r.to) && safeId.test(r.id)
    && digest.test(r.requestSha256), 'Expected a prepared reference');
  const path = realpathSync(root);
  check(!/[\x00-\x1f]/.test(path), 'Control character in project path');
  const quoted = "'" + path.replaceAll("'", `'"'"'`) + "'";
  return 'node "$HOME/.agents/skills/byte-do/scripts/handoff.mjs" take --project ' + quoted
    + ' --session ' + r.to + ' --id ' + r.id + ' --sha ' + r.requestSha256;
}
// Plain text for a peer already in the verified shared checkout. Include no
// shell syntax, local path, task prose or native identifier in a chat locator.
export function pickupNote(r) {
  check(r.state==='prepared' && safeId.test(r.id) && digest.test(r.requestSha256), 'Expected a prepared reference');
  return 'Byte Do handoff '+r.id+' sha256 '+r.requestSha256+
    '. Verify project and original peers. Use handoff.mjs take with your own session. Follow the brief only on a new claim. Return via the same ID.';
}
function notice(root,r) {
  return {id:r.id, task:r.task, to:r.to, requestSha256:r.requestSha256, state:r.state, brief:r.brief.path,
    pickupNote: r.state==='prepared' ? pickupNote(r) : undefined,
    pickup: r.state==='prepared' ? pickupCommand(root,r) : undefined};
}
export function exchange(root, action, opts) {
  const {session, id} = opts;
  check(!opts.only || action==='inspect','--only is for inspect');
  check(typeof session==='string' && endpoint.test(session), 'Specify the observed harness:app|cli:native-id');
  if (action === 'list') return handoffs(root).filter(r=>r.from===session || r.to===session);
  check(typeof id === 'string' && safeId.test(id), 'Use a stable lowercase delivery ID');
  const name = base + '/' + id;
  const stamp = {id, version:1, at:new Date().toISOString()};
  if (action === 'prepare') {
    const {to, task = id} = opts;
    check(endpoint.test(to) && session !== to && task.trim() && task.length <= 100, 'Invalid recipient or task');
    const brief = reference(root, opts.brief);
    const dir = folder(root, name, true);
    publish(dir, 'prepared.json', JSON.stringify({...stamp,state:'prepared',task,from:session,to,brief}));
    const r = readRecord(root, id);
    check(r.from===session && r.to===to && r.task===task && r.brief.path===brief.path
      && r.brief.sha256===brief.sha256, 'Delivery ID already bound to another request');
    return notice(root,r);
  }
  const r = readRecord(root, id);
  sameActor(r, session);
  if (action === 'status' || action === 'wait') return r;
  if (action === 'inspect') {
    check(!opts.only || ['brief','result'].includes(opts.only),'Use --only brief or result');
    check(opts.only!=='result' || r.result,'Result not returned');
    return {...r, briefText:opts.only!=='result' ? verified(root,r.brief) : undefined,
      resultText:opts.only!=='brief' && r.result ? verified(root,r.result) : undefined};
  }
  const next = {take:'claimed',return:'returned',review:'reviewed'}[action];
  check(steps.includes(next), 'Unknown action');
  check(session === (next==='reviewed' ? r.from : r.to), 'Wrong handoff actor');
  if (action === 'take') check(opts.sha === r.requestSha256, 'Request hash mismatch');
  const briefText = verified(root, r.brief);
  if (r.result) verified(root, r.result);
  const event = {...stamp, state:next, actor:session, previous:r.head};
  if (action === 'return') {
    check(opts.result !== r.brief.path, 'Keep result separate from brief');
    event.result = reference(root, opts.result);
  }
  if (action === 'review') {
    check(r.result && opts.sha === r.result.sha256, 'Check the exact returned result hash before review');
    check(['accept','revise'].includes(opts.decision), 'Choose accept or revise');
    event.decision = opts.decision;
  }
  check(steps.indexOf(r.state) >= steps.indexOf(next)-1, 'Missing previous handoff event');
  const created = publish(folder(root,name), next+'.json', JSON.stringify(event));
  const current = readRecord(root,id);
  check(current.requestSha256===r.requestSha256 && (!event.result || (current.result.path===event.result.path &&
    current.result.sha256===event.result.sha256)) && (!event.decision || current.decision===event.decision),
    'Conflicting immutable event');
  return {...current, created, ...(created && action==='take' ? {briefText} : {})};
}
// Watch only this delivery. Recheck after subscribing to close the read/watch race.
// Poll sparingly on filesystems without events. The CLI always exits on its deadline.
async function waitForChange(root,id,record,end) {
  const left=()=>Math.max(0,end-Date.now());
  let dir;
  try { dir=folder(root,base+'/'+id); }
  catch (e) {
    if(e.code!=='ENOENT') throw e;
    await sleep(Math.min(250,left()));
    return;
  }
  await new Promise((resolve,reject)=>{
    let watcher,timer;
    const finish=()=>{clearTimeout(timer);watcher?.close();resolve();};
    try { watcher=watch(dir,finish); }
    catch { timer=setTimeout(finish,Math.min(500,left()));return; }
    timer=setTimeout(finish,Math.min(3000,left()));
    watcher.on('error',()=>{watcher.close();clearTimeout(timer);timer=setTimeout(finish,Math.min(500,left()));});
    try { if(readRecord(root,id).head!==record.head) finish(); }
    catch(e) {
      if(e.code!=='ENOENT'){clearTimeout(timer);watcher.close();reject(e);}
    }
  });
}
async function cli() {
  const args = Object.fromEntries(['project','session','id','task','to','brief','sha','result','decision','seconds','until','only'].map(k=>[k,{type:'string'}]));
  if (process.argv.includes('--help')) {
    console.log(`handoff <action> --session harness:app|cli:native-id [--project shared-root]
  prepare --id delivery --to peer --brief relative.md [--task task]
  take --id delivery --sha requestSha256
  return --id delivery --result relative.md
  review --id delivery --sha resultSha256 --decision accept|revise
  list | status --id delivery | inspect --id delivery [--only brief|result]
  wait --id delivery [--until prepared|claimed|returned|reviewed] [--seconds 0..600]
Only share the pickup command with the exact authorized peer. No notification is sent.`);
    return;
  }
  const {values:o,positionals} = parseArgs({options:args,allowPositionals:true});
  const [action] = positionals;
  check(positionals.length===1 && ['list','prepare','take','inspect','return','review','status','wait'].includes(action),
    'Use list|prepare|take|inspect|return|review|status|wait with --session harness:app|cli:id. See references/document-handoff.md');
  const root = realpathSync(o.project || process.cwd());
  if (process.env.CODEX_THREAD_ID)
    check(['app','cli'].some(kind=>o.session==='codex:'+kind+':'+process.env.CODEX_THREAD_ID), 'Different native Codex session');
  const seconds=Number(o.seconds ?? 60);
  check(Number.isInteger(seconds) && seconds>=0 && seconds<=600, 'Wait must be 0..600 seconds');
  const end = Date.now() + 1000*seconds;
  const target = o.until ?? 'returned';
  check(steps.includes(target), 'Invalid wait target');
  for (;;) {
    let r;
    try { r = exchange(root,action,o); }
    catch (err) {
      if (action!=='wait' || err.code!=='ENOENT' || !safeId.test(o.id) || !o.id) throw err;
      r = {id:o.id,state:'absent'};
    }
    if (action!=='wait' || steps.indexOf(r.state)>=steps.indexOf(target)) {
      console.log(JSON.stringify(r)); return;
    }
    if (Date.now()>=end) { console.log(JSON.stringify({...r,timeout:true}));process.exitCode=3;return; }
    await waitForChange(root,o.id,r,end);
  }
}
if (import.meta.main)
  cli().catch(e=>{console.error(e.message);process.exitCode=1;});

// Reuse the same path, byte and receipt checks for a project program.
export { validPath, folder, bytes, readRecord, publish };
