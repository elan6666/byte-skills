#!/usr/bin/env node
// A program belongs to the checkout. It never starts a model or sends a message.
import { learningStatus } from './learning.mjs';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, readdirSync, lstatSync, readFileSync, watch } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { validPath, folder, bytes, readRecord, publish } from './handoff.mjs';

const sha = b => createHash('sha256').update(b).digest('hex');
const key = /^[a-z0-9][a-z0-9-]{0,95}$/;
const endpoint = /^[a-z][a-z0-9_-]{0,39}:(app|cli):[A-Za-z0-9._-]{1,180}$/;
const required = ok => { if (!ok) throw Error('Invalid project program'); };
function optional(fn, fallback=null) {
  try { return fn(); } catch(e) { if (e.code==='ENOENT') return fallback; throw e; }
}
function names(root,dir) {
  return optional(()=>readdirSync(folder(root,dir)).filter(n=>!n.startsWith('.')&&n.endsWith('.md')).sort(),[]);
}
function progress(root,lane) {
  const path=lane.dir+'/current.md';
  const doc=optional(()=>bytes(root,path));
  return doc && {path, sha256:sha(doc), updatedAt:lstatSync(join(root,path)).mtime.toISOString()};
}
function scanLane(root,lead,lane) {
  const {id,owner,title,handoff,dir}=lane;
  const base={id,owner,title,handoff,dir};
  // Pointers aid handoff, but cannot grant a claim, spend or event authority.
  if (lane.task && typeof lane.task === 'object' && !Array.isArray(lane.task)) {
    const {id,topic,decision,plan,summary,state,report}=lane.task;
    base.task={id,topic,decision,plan,summary,state,report};
  }
  try {
    const h=readRecord(root,handoff);
    // A lead change does not rewrite the issuer of an immutable request.
    const issuer=lane.handoffFrom===undefined ? lead : lane.handoffFrom;
    required(typeof issuer==='string' && endpoint.test(issuer) && issuer!==owner
      && h.from===issuer && h.to===owner && h.requestSha256===lane.requestSha256);
    required(sha(bytes(root,h.brief.path))===h.brief.sha256);
    if (h.result) required(sha(bytes(root,h.result.path))===h.result.sha256);
    const eventsDir=dir+'/events', receiptsDir=dir+'/receipts';
    const files=names(root,eventsDir), responses=new Set(names(root,receiptsDir));
    const events=[];
    // Preserve exact event names across harnesses, including on case-insensitive disks.
    const all=new Set([...files,...responses]), folded=new Map();
    for (const name of all) {
      const k=name.toLowerCase();
      folded.set(k,(folded.get(k)??0)+1);
    }
    for (const name of all) {
      const path=eventsDir+'/'+name;
      const event={id:name.slice(0,-3),path,state:'conflict'};
      events.push(event);
      if (!/^[a-zA-Z0-9][a-zA-Z0-9-]{0,95}$/.test(event.id) || folded.get(name.toLowerCase())!==1) continue;
      try {
        const raw=bytes(root,path);
        if(!raw.toString().trim())continue;
        event.sha256=sha(raw);
        if (!responses.has(name)) event.state='pending';
        else {
          const [hash,...body]=bytes(root,receiptsDir+'/'+name).toString().split(/\r?\n/);
          if (hash===event.sha256 && body.join('').trim()) event.state='handled';
        }
      } catch { /* missing event, malformed document or symlink: keep conflict visible */ }
    }
    const current=progress(root,lane);
    if (h.state==='prepared' && (current||events.length)) throw Error('Unclaimed lane');
    return {...base, claim:h.state, decision:h.decision, current, events};
  } catch { return {...base, claim:'invalid', events:[]}; }
}
function scanPausedLane(root,lane) {
  const id=typeof lane?.id==='string'?lane.id:'';
  const owner=typeof lane?.owner==='string'?lane.owner:'';
  const title=typeof lane?.title==='string'?lane.title.trim():id;
  const dir=typeof lane?.dir==='string'?lane.dir:'';
  const explicitMode=lane?.mode==='on_demand'||lane?.mode==='paused'?lane.mode:null;
  const mode=explicitMode||(/按需|方向|拍板|红队/.test(title)&&!/暂停静默|暂时停用/.test(title)?'on_demand':'paused');
  let current=null;
  if (dir && !dir.split('/').some(s=>s.startsWith('.'))) {
    try { validPath(dir); current=progress(root,{dir}); } catch { current=null; }
  }
  return {id,owner,title,dir,handoff:lane?.handoff||null,mode,current,events:[]};
}
function parseQuotaBalancing(raw) {
  const off = { enabled: false, reserveFloorPct: null, strategy: null, heavyOwner: null, note: null };
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return off;
  const enabled = raw.enabled === true;
  const floor = typeof raw.reserveFloorPct === 'number' && Number.isFinite(raw.reserveFloorPct)
    && raw.reserveFloorPct >= 0 && raw.reserveFloorPct <= 95 ? raw.reserveFloorPct : null;
  const strategy = typeof raw.strategy === 'string' && raw.strategy.trim() ? raw.strategy.trim().slice(0, 120) : null;
  const heavyOwner = typeof raw.heavyOwner === 'string' && endpoint.test(raw.heavyOwner) ? raw.heavyOwner : null;
  const note = typeof raw.note === 'string' && raw.note.trim() ? raw.note.trim().slice(0, 240) : null;
  return enabled ? { enabled: true, reserveFloorPct: floor, strategy, heavyOwner, note } : off;
}
// A preference is scoped to one native endpoint. An unbound slot never becomes a lane.
function profiles(raw, owners) {
  if (raw.sessionProfiles === undefined) return [];
  const entries = raw.sessionProfiles;
  const label = s => typeof s === 'string' && s.trim() === s && s.length > 0 && s.length <= 100 && !/[\u0000-\u001f]/.test(s);
  required(Array.isArray(entries) && entries.length <= 128);
  const seen = new Set();
  return entries.map(p => {
    const tiers = ['light', 'standard', 'hard'];
    required(p && label(p.model));
    // Model-only profiles leave reasoning to the session. Observations never become defaults.
    if (p.levels !== undefined) {
      required(p.levels && Object.keys(p.levels).length === tiers.length &&
        tiers.every(k => label(p.levels[k])));
    }
    const {owner, model, levels} = p;
    if (owner === undefined) {
      required(label(p.name) && ['planned','on_demand'].includes(p.mode) && !seen.has(p.name));
      seen.add(p.name);
      return {name:p.name, mode:p.mode, model, levels};
    }
    required(owners.has(owner) && !seen.has(owner));
    seen.add(owner);
    const aliases = p.aliases ?? [];
    required(Array.isArray(aliases) && aliases.length <= 12 && aliases.every(label));
    const obs = raw.sessionReadbacks?.[owner];
    const observed = obs && label(obs.model) && label(obs.effort) && label(obs.at) &&
      Number.isFinite(Date.parse(obs.at)) && Date.parse(obs.at) <= Date.now()
      ? {model:obs.model, effort:obs.effort, at:obs.at} : null;
    const check = !observed ? 'unverified' :
      observed.model !== model ? 'mismatch' : !levels ? 'model_matched' :
      Object.values(levels).includes(observed.effort) ? 'in_range' : 'mismatch';
    return {owner, model, levels, aliases, observed, check};
  });
}

// Lightweight project identity and pause checks. No event directories, claims or receipts.
export function readProgramConfig(root) {
  const data=optional(()=>bytes(root,'.byte-os/program.json',65536));
  if (!data) return null;
  const raw=JSON.parse(data);
  const {version,status,objective,lead,policy,lanes}=raw;
  required(version===1&&['active','paused','complete'].includes(status)&&endpoint.test(lead)
    &&typeof objective==='string'&&objective.trim()&&objective.length<=600
    &&Array.isArray(lanes)&&lanes.length>0&&lanes.length<=64);
  validPath(policy);
  // An advisory participant has no handoff or event directory. It can join a
  // seminar without becoming a worker or invalidating unrelated worker claims.
  const advisors=lanes.filter(l=>l?.mode==='active_proposal_and_writing'
    && ['dir','handoff','handoffFrom','requestSha256'].every(k=>!(k in l)));
  for (const a of advisors) {
    required(typeof a.id==='string'&&key.test(a.id)&&endpoint.test(a.owner)&&a.owner!==lead
      &&typeof a.title==='string'&&a.title.trim()&&a.title.length<=180);
  }
  const workers=lanes.filter(l=>!advisors.includes(l));
  required(workers.length>0 && new Set(lanes.map(l=>l.id)).size===lanes.length);
  for(const l of workers) {
    validPath(l.dir);
    required(key.test(l.id)&&typeof l.id==='string'&&endpoint.test(l.owner)&&l.owner!==lead
      &&typeof l.title==='string'&&l.title.trim()&&l.title.length<=180&&typeof l.handoff==='string'
      &&/^[a-f0-9]{64}$/.test(l.requestSha256) && !l.dir.split('/').some(s=>s.startsWith('.')));
  }
  for (const k of ['handoff','dir'])required(new Set(workers.map(l=>l[k])).size===workers.length);
  const paused=optional(()=>lstatSync(join(folder(root,'.byte-os/coordination'),'paused.flag')));
  return {raw,workers,advisors,revision:sha(data),status:paused?'paused':status};
}

const DEFAULT_SKILL_HOOKS = {
  team_compose: ['byte-reframe:adaptive', 'byte-bridge:team'],
  pre_analysis: ['byte-reframe:adaptive'],
  seminar_open: ['byte-reframe:adaptive'],
  pre_handoff: ['byte-reframe:adaptive'],
  pre_review: [],
  post_decision: ['decision-log', 'self-evolve'],
  post_task: ['byte-evolve:learn'],
};

function scanFrontmatterHooks(root) {
  const discovered = {};
  try {
    const localDir = join(root, '.agents', 'skills');
    if (!existsSync(localDir)) return discovered;
    for (const ent of readdirSync(localDir, { withFileTypes: true })) {
      if (!ent.isDirectory() || ent.name.startsWith('.')) continue;
      const sm = join(localDir, ent.name, 'SKILL.md');
      if (!existsSync(sm)) continue;
      const lines = readFileSync(sm, 'utf8').split(/\r?\n/).slice(0, 40);
      if (!lines.length || lines[0].trim() !== '---') continue;
      const fm = [];
      let closed = false;
      for (const ln of lines.slice(1)) {
        if (ln.trim() === '---') { closed = true; break; }
        fm.push(ln);
      }
      if (!closed) continue;
      const slots = [];
      let collecting = false;
      for (const ln of fm) {
        const s = ln.trim();
        if (collecting) {
          if (s.startsWith('- ')) {
            const v = s.slice(2).trim().replace(/^['"]|['"]$/g, '');
            if (v) slots.push(v);
            continue;
          } else if (s === '' || s.startsWith('#')) {
            continue;
          } else {
            collecting = false;
          }
        }
        const m = s.match(/^hooks\s*:\s*(.*)$/);
        if (m) {
          const rest = m[1].trim();
          if (!rest) {
            collecting = true;
          } else {
            const inner = rest.startsWith('[') && rest.endsWith(']') ? rest.slice(1, -1) : rest;
            for (const part of inner.split(',')) {
              const tok = part.trim().replace(/^['"]|['"]$/g, '');
              if (tok) slots.push(tok);
            }
          }
        }
      }
      for (const slot of slots) {
        if (!discovered[slot]) discovered[slot] = [];
        if (!discovered[slot].includes(ent.name)) discovered[slot].push(ent.name);
      }
    }
  } catch {
    // ignore malformed frontmatter or unreadable dir
  }
  return discovered;
}

function resolveSkillHooks(root, raw) {
  const src = raw?.skillHooks && typeof raw.skillHooks === 'object' && !Array.isArray(raw.skillHooks)
    ? raw.skillHooks
    : {};
  const disableDefault = Boolean(src.disableDefault);
  const disabledSet = new Set(
    Array.isArray(src.disabled)
      ? src.disabled.filter(x => typeof x === 'string' && x.trim()).map(x => x.trim())
      : [],
  );
  if (raw?.reframePolicy?.enabled === false) {
    for (const name of ['adaptive','full','light']) disabledSet.add('byte-reframe:' + name);
  }
  const autoDiscovered = scanFrontmatterHooks(root);
  const overlaySlots = Object.keys(src).filter(k => k && k !== 'disableDefault' && k !== 'disabled');
  const allSlots = [...new Set([...Object.keys(DEFAULT_SKILL_HOOKS), ...Object.keys(autoDiscovered), ...overlaySlots])];
  const resolved = {};
  for (const slot of allSlots) {
    const base = !disableDefault && Array.isArray(DEFAULT_SKILL_HOOKS[slot]) ? [...DEFAULT_SKILL_HOOKS[slot]] : [];
    const autoItems = Array.isArray(autoDiscovered[slot]) ? autoDiscovered[slot] : [];
    const extra = Array.isArray(src[slot])
      ? src[slot].filter(x => typeof x === 'string' && x.trim()).map(x => x.trim())
      : (typeof src[slot] === 'string' && src[slot].trim() ? [src[slot].trim()] : []);
    const legacy = slot === 'seminar_open' ? 'full' : 'light';
    const override = disabledSet.has('byte-reframe:' + legacy) ||
      extra.some(t => t.startsWith('byte-reframe:') && !disabledSet.has(t));
    const defaults = override ? base.filter(t => t !== 'byte-reframe:adaptive') : base;
    const seen = new Set();
    resolved[slot] = [...defaults, ...autoItems, ...extra].filter(x => {
      if (disabledSet.has(x) || seen.has(x)) return false;
      seen.add(x);
      return true;
    });
  }
  return resolved;
}

export function readProgram(root) {
  const config=readProgramConfig(root);
  if (!config) return null;
  const {raw,workers,advisors,revision,status}=config;
  const {version,objective,lead,policy}=raw;
  const rows=workers.map(l=>scanLane(root,lead,l));
  const pausedLanes=Array.isArray(raw.pausedLanes)
    ? raw.pausedLanes.filter(l=>l&&typeof l==='object'&&typeof l.id==='string'&&endpoint.test(l.owner||''))
        .map(l=>scanPausedLane(root,l))
    : [];
  const unhandled=rows.flatMap(l=>l.events.filter(e=>e.state!=='handled').map(e=>({...e,lane:l.id})));
  const invalid=rows.filter(l=>l.claim==='invalid').map(l=>l.id);
  const meta={
    leadTitle:typeof raw.leadTitle==='string'&&raw.leadTitle.trim()?raw.leadTitle.trim():null,
    collaborationMode:typeof raw.collaborationMode==='string'&&raw.collaborationMode.trim()?raw.collaborationMode.trim():null,
    writingMode:typeof raw.writingMode==='string'&&raw.writingMode.trim()?raw.writingMode.trim():null,
    computePolicy:typeof raw.computePolicy==='string'&&raw.computePolicy.trim()?raw.computePolicy.trim():null,
    quotaBalancing:parseQuotaBalancing(raw.quotaBalancing),
    sessionProfiles:profiles(raw,new Set([lead,...rows.map(l=>l.owner),...pausedLanes.map(l=>l.owner)])),
  };
  const resolvedSkillHooks = resolveSkillHooks(root,raw);
  return {version,revision,status,objective,lead,policy,
    ...meta,lanes:rows,pausedLanes,unhandled,invalid,
    resolvedSkillHooks, learning: learningStatus(root,resolvedSkillHooks),
    ...(raw.reframePolicy && typeof raw.reframePolicy === 'object' ? {reframePolicy: raw.reframePolicy} : {}),
    ...(raw.autonomousDecisionPolicy && typeof raw.autonomousDecisionPolicy === 'object' ? {autonomousDecisionPolicy: raw.autonomousDecisionPolicy} : {}),
    ...(typeof raw.taskPolicy==='string' && raw.taskPolicy.trim()?{taskPolicy:raw.taskPolicy.trim()}:{}),
    ...(advisors.length ? {advisoryLanes:advisors.map(({id,owner,title,mode})=>({id,owner,title,mode}))} : {})};
}

// One-shot, level-triggered observation. Subscribe, then rescan before sleeping.
// A return is independent of its event. Consuming either never clears the other.
export function waitProgram(root,{signal}={}) {
  return new Promise((resolve,reject)=>{
    const active=new Map();
    let revision,done=false;
    const finish=(err,p)=>{
      if(done)return;
      done=true;
      for(const w of active.values())w.close();
      signal?.removeEventListener('abort',abort);
      if(err)reject(err);else resolve(p);
    };
    const abort=()=>finish(signal.reason||Error('aborted'));
    function poll() {
      if(done)return;
      try {
        for (;;) {
          const p=readProgram(root);
          if(!p||p.status!=='active'||p.invalid.length||p.unhandled.length||
            p.lanes.some(l=>l.claim==='returned')||(revision&&p.revision!==revision))return finish(null,p);
          revision=p.revision;
          const dirs=['.byte-os','.byte-os/coordination'];
          for(const l of p.lanes)dirs.push('.byte-os/handoffs/'+l.handoff,l.dir,l.dir+'/events',l.dir+'/receipts');
          let added=false;
          for(const s of dirs) {
            let at=s,dir;
            while(!(dir=optional(()=>folder(root,at)))) at=dirname(at);
            // A fresh checkout can lack empty lane directories. Watch their parent.

            if(active.has(dir))continue;
            const w=watch(dir,(_,file)=>{
              if(done)return;
              if(file&&file.startsWith('.')&&file!=='.byte-os')return;
              poll();
            });
            active.set(dir,w);w.on('error',finish);added=true;
          }
          if(!added)break;
        }
      } catch(e){finish(e);}
    }
    if(signal?.aborted)return abort();
    signal?.addEventListener('abort',abort,{once:true});
    poll();
    // macOS starts directory notifications on the next event-loop turn.
    // A same-turn publish can otherwise occur before native subscription.
    if(!done)setImmediate(poll);
  });
}

// A draft can take several writes. Only its hash-checked snapshot is visible to waiters.
export function emitEvent(root,{session,lane,id,hash}) {
  const p=readProgram(root),l=p?.lanes.find(a=>a.id===lane);
  required(p?.status==='active' && l?.claim==='claimed' && l.owner===session);
  required(typeof id==='string' && /^[a-zA-Z0-9][a-zA-Z0-9-]{0,95}$/.test(id));
  required(!l.events.some(e=>e.id.toLowerCase()===id.toLowerCase()));
  const dir=l.dir+'/events', name=id+'.md';
  const raw=bytes(root,dir+'/.draft-'+name);
  required(sha(raw)===hash && new TextDecoder('utf-8',{fatal:true}).decode(raw).trim());
  required(publish(folder(root,dir),name,raw));
  const after=readProgram(root)?.lanes.find(a=>a.id===lane)?.events.find(e=>e.id===id);
  required(after?.state==='pending' && after.sha256===hash);
  return after;
}

// The caller has reviewed the event. Refuse changed evidence and competing decisions.
export function acknowledge(root,{session,lane,id,hash,decision}) {
  const p=readProgram(root),l=p?.lanes.find(a=>a.id===lane);
  const event=l?.events.find(e=>e.id===id);
  required(p&&session===p.lead&&event?.state==='pending'&&hash===event.sha256
    &&typeof decision==='string'&&decision.trim()&&Buffer.byteLength(decision)<8192&&!decision.includes('\0'));
  const dest=folder(root,l.dir+'/receipts',true);
  required(publish(dest,id+'.md',hash+'\n'+decision.trim()+'\n'));
  const after=readProgram(root)?.lanes.find(a=>a.id===lane)?.events.find(e=>e.id===id);
  required(after?.state==='handled'&&after.sha256===hash);
  return after;
}

// A preview can resolve only a registered lane and its exact current revision.
export function readProgress(root,laneId,hash) {
  const prog=readProgram(root);
  const lane=prog?.lanes.find(l=>l.id===laneId)||prog?.pausedLanes?.find(l=>l.id===laneId);
  required(lane?.current && hash===lane.current.sha256);
  const data=bytes(root,lane.current.path);
  required(sha(data)===hash);
  return new TextDecoder('utf-8',{fatal:true}).decode(data);
}

// A pure preview, without a prompt, transport, change of host settings or new work.
export function resolveProfile(root, session, difficulty='standard') {
  const p = readProgram(root);
  required(endpoint.test(session) && ['light','standard','hard'].includes(difficulty));
  const profile = p?.sessionProfiles.find(x=>x.owner===session);
  if (!profile) throw Error('No bound profile for this session');
  const lane = [...p.lanes,...p.pausedLanes].find(l=>l.owner===session);
  const claim = session === p.lead ? 'lead' : lane?.mode || lane?.claim;
  const {model,levels,observed} = profile;
  const effort = levels?.[difficulty];
  const check = !observed ? 'unverified' : observed.model !== model ? 'model_mismatch'
    : !levels ? 'model_matched' : observed.effort === effort ? 'matched' : 'effort_change';
  const result = {session,status:p.status,claim,difficulty,model,effort,observed,check};
  if (p.status === 'active' && !p.invalid.length && ['lead','claimed','prepared','on_demand'].includes(claim)
      && session.startsWith('codex:app:') && ['none','minimal','low','medium','high','xhigh','max','ultra'].includes(effort)) {
    result.codexOptions = {threadId:session.slice('codex:app:'.length),model,thinking:effort};
  }
  return result;
}

export function programHints(root,session) {
  const p=readProgram(root);
  if(!p)return;
  const own=p.lanes.filter(l=>l.owner===session||p.lead===session);
  const profile=p.sessionProfiles.find(x=>x.owner===session);
  const context = p.taskPolicy ? {taskPolicy:p.taskPolicy} : {};
  if(!own.length && !profile && !p.advisoryLanes?.some(a=>a.owner===session))return;
  if(!own.length)return {status:p.status,policy:p.policy,...context,profile,lanes:[]};
  return {status:p.status,policy:p.policy,...context,objective:p.objective,lead:p.lead,
    profile,
    quotaBalancing:p.quotaBalancing,
    lanes:own.map(({id,claim,dir,current,handoff,events,task})=>({id,claim,dir,handoff,current,task,
      pending:events.filter(e=>e.state!=='handled').map(e=>({path:e.path,state:e.state}))}))};
}
function maybeRunSelfEvolveAutoTick(root, reframeEnabled) {
  try {
    const stateFile = join(root, '.byte-os', 'evolve-state.json');
    let prev = null;
    let lastMs = 0;
    if (existsSync(stateFile)) {
      prev = JSON.parse(readFileSync(stateFile, 'utf8'));
      const t = Date.parse(prev?.lastPulseAt || '');
      if (Number.isFinite(t)) lastMs = t;
    }
    const ageHours = lastMs ? (Date.now() - lastMs) / 3600000 : Infinity;
    const here = dirname(fileURLToPath(import.meta.url));
    const script = resolve(here, '..', '..', 'byte-evolve', 'scripts', 'self_evolve.py');
    if (!existsSync(script)) return null;
    if (ageHours >= 6) {
      const out = execFileSync('python3', ['-B', script, 'auto-tick', '--project', root, '--event-threshold', '2', '--cadence-hours', '6'], {
        encoding: 'utf8',
        timeout: 15000,
        stdio: ['ignore', 'pipe', 'ignore'],
      });
      const parsed = JSON.parse(out);
      const cached = existsSync(stateFile) ? JSON.parse(readFileSync(stateFile, 'utf8')) : prev;
      const util = parsed?.featureUtilization || cached?.featureUtilization || null;
      return {
        due: Boolean(parsed?.due),
        status: parsed?.status || 'ok',
        proposalsCount: parsed?.encodingHealth?.proposalsCount ?? cached?.proposalsCount ?? 0,
        gapCount: parsed?.expectationAudit?.gapCount ?? 0,
        reframeRecommended: reframeEnabled ? 'adaptive' : 'skip',
        unusedCapabilitiesCount: util?.unusedCount ?? 0,
        seminarTriggersCount: cached?.seminarTriggersCount ?? 0,
      };
    }
    const util = prev?.featureUtilization || null;
    return {
      due: false,
      status: 'cached_fresh',
      ageHours: Number(ageHours.toFixed(2)),
      proposalsCount: prev?.proposalsCount ?? 0,
      reframeRecommended: reframeEnabled ? 'adaptive' : 'skip',
      unusedCapabilitiesCount: util?.unusedCount ?? 0,
      seminarTriggersCount: prev?.seminarTriggersCount ?? 0,
    };
  } catch {
    return null;
  }
}

if(import.meta.main){
  const {values:v,positionals:[action='status']}=parseArgs({allowPositionals:true,options:
    Object.fromEntries(['lane','id','hash','decision','session','difficulty'].map(k=>[k,{type:'string'}]))});
  try {
    const root=process.cwd();
    required(['status','wait','emit','ack','profile'].includes(action));
    if((action==='ack'||action==='emit')&&process.env.CODEX_THREAD_ID)required(v.session==='codex:app:'+process.env.CODEX_THREAD_ID||
      v.session==='codex:cli:'+process.env.CODEX_THREAD_ID);
    const result=action==='profile'?resolveProfile(root,v.session,v.difficulty):
      action==='emit'?emitEvent(root,v):
      action==='wait'?await waitProgram(root):action==='ack'?acknowledge(root,v):readProgram(root);
    if (action === 'status' && result && typeof result === 'object') {
      const se = maybeRunSelfEvolveAutoTick(root, result.reframePolicy?.enabled !== false);
      if (se) result.selfEvolve = se;
    }
    console.log(JSON.stringify(result));
    if(result?.invalid?.length||result?.unhandled?.some(e=>e.state==='conflict'))process.exitCode=2;
  }catch(e){console.error(e.message);process.exitCode=1;}
}
