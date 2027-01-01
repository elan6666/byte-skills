import {readBoard,sessionKey,planProgress} from '../../../skills/byte-do/scripts/workboard.mjs';
import {existsSync,readFileSync,statSync} from 'node:fs';
import {join} from 'node:path';
import {hash} from './files.mjs';
import {projectTeamQueue} from '../../../skills/byte-do/scripts/collaboration.mjs';
import {readProgram} from '../../../skills/byte-do/scripts/program.mjs';
import {handoffs,pickupCommand,pickupNote} from '../../../skills/byte-do/scripts/handoff.mjs';
import {readTodos,todoCounts,collectNativeTodos} from '../../../skills/byte-do/scripts/todo.mjs';

const endpointRef = (value) => typeof value === 'string' ? value.replace(/^([^:]+):(app|cli):/, '$1:') : '';
const endpointHarness = (value) => typeof value === 'string' ? (value.split(':')[0] || '') : '';
const stripStaleState = (name) => String(name || '').replace(/[（(]\s*(已?暂停|停用|暂休)\s*[）)]/g, '').trim();

function splitRoleTitle(title, fallbackName) {
  const text = String(title || '').trim();
  if (!text) return { name: stripStaleState(fallbackName) || '未命名成员', desc: '' };
  const sep = text.indexOf(' · ');
  if (sep > 0) {
    return { name: stripStaleState(text.slice(0, sep)), desc: text.slice(sep + 3).trim() };
  }
  const paren = text.match(/^([^（(]+)[（(](.+)[）)]$/);
  if (paren) {
    return { name: stripStaleState(paren[1]), desc: paren[2].trim() };
  }
  return { name: stripStaleState(text), desc: '' };
}

function ownerTokens(member) {
  // Match explicit names, never words in a role description or project-specific titles.
  return new Set([member.id, member.laneId, member.ref, member.name,
    member.profile?.owner, ...(member.profile?.aliases ?? [])].filter(Boolean)
    .map(s => s.toLowerCase().replace(/\s+/g, '')));
}

function matchTodosForMember(member, todoItems) {
  const tokens = ownerTokens(member);
  const matched = todoItems.filter((item) => {
    if (item.status === 'done' || item.status === 'archived') return false;
    const owner = String(item.owner || '').trim().toLowerCase();
    if (!owner) return false;
    const compact = owner.replace(/\s+/g, '');
    return tokens.has(owner) || tokens.has(compact);
  });
  return {
    doing: matched.filter((item) => item.status === 'doing').map((item) => ({
      id: item.id, title: item.title, priority: item.priority || 'P1', group: item.group || '',
    })),
    pendingCount: matched.filter((item) => item.status !== 'doing').length,
  };
}

function readLeadProgress(root, program) {
  if (!program?.policy) return null;
  const dir = program.policy.includes('/') ? program.policy.slice(0, program.policy.lastIndexOf('/')) : '';
  const rel = dir ? `${dir}/lead-current.md` : 'lead-current.md';
  const full = join(root, rel);
  if (!existsSync(full)) return null;
  try {
    const st = statSync(full);
    if (!st.isFile()) return null;
    return { path: rel, updatedAt: st.mtime.toISOString(), sha256: hash(readFileSync(full)) };
  } catch { return null; }
}

function deriveLiveTeam(root, { program, board, todos, sessions, rawSessions }) {
  const todoItems = todos?.items ?? [];
  const sessionByRef = new Map();
  for (const s of [...(rawSessions ?? []), ...(sessions ?? [])]) {
    sessionByRef.set(sessionKey(s), s);
  }
  const agentByRef = new Map(
    (board?.agents ?? []).filter((a) => a.session).map((a) => [sessionKey(a.session), a]),
  );
  const members = [];
  const profiles = new Map((program?.sessionProfiles ?? []).filter(p=>p.owner).map(p=>[p.owner,p]));
  const seen = new Set();
  const addMember = (entry) => {
    if (!entry.ref || seen.has(entry.ref)) return;
    seen.add(entry.ref);
    const { doing, pendingCount } = matchTodosForMember(entry, todoItems);
    members.push({ ...entry, doingTodos: doing, pendingTodoCount: pendingCount });
  };
  const projectPaused = program?.status === 'paused' || existsSync(join(root, '.byte-os/coordination/paused.flag'));

  if (program && program.status !== 'invalid') {
    const leadRef = endpointRef(program.lead);
    const leadAgent = agentByRef.get(leadRef);
    const leadSession = sessionByRef.get(leadRef);
    const leadParsed = splitRoleTitle(
      program.leadTitle || leadAgent?.displayName || leadSession?.title || '总控',
      '总控',
    );
    addMember({
      id: leadSession?.id || leadRef,
      ref: leadRef,
      laneId: 'lead',
      name: leadParsed.name,
      roleDesc: leadParsed.desc || '项目协调',
      profile: profiles.get(program.lead),
      harness: leadSession?.harness || endpointHarness(program.lead) || 'unknown',
      isLead: true,
      state: projectPaused ? 'paused' : 'active',
      stateLabel: projectPaused ? '已暂停' : '在岗',
      current: readLeadProgress(root, program),
      pendingEvents: (program.unhandled ?? []).length,
      claim: 'claimed',
    });

    for (const lane of program.lanes ?? []) {
      const ref = endpointRef(lane.owner);
      const agent = agentByRef.get(ref);
      const session = sessionByRef.get(ref);
      const parsed = splitRoleTitle(lane.title, agent?.displayName || session?.title || lane.id);
      const openEvents = (lane.events ?? []).filter((e) => e.state !== 'handled').length;
      const isPaused = projectPaused || lane.claim === 'invalid';
      const waiting = lane.claim === 'prepared';
      addMember({
        id: session?.id || ref,
        ref,
        laneId: lane.id,
        profile: profiles.get(lane.owner),
        name: parsed.name,
        roleDesc: parsed.desc || lane.title,
        harness: session?.harness || endpointHarness(lane.owner) || 'unknown',
        isLead: false,
        state: isPaused ? 'paused' : waiting ? 'prepared' : 'active',
        stateLabel: lane.claim === 'invalid' ? '绑定异常' : isPaused ? '已暂停' : waiting ? '待领取' : '已接手',
        current: lane.current || null,
        pendingEvents: openEvents,
        claim: lane.claim || 'claimed',
      });
    }

    for (const lane of program.pausedLanes ?? []) {
      const ref = endpointRef(lane.owner);
      const agent = agentByRef.get(ref);
      const session = sessionByRef.get(ref);
      const parsed = splitRoleTitle(lane.title, agent?.displayName || session?.title || lane.id);
      const state = lane.mode === 'on_demand' && !projectPaused ? 'on_demand' : 'paused';
      addMember({
        profile: profiles.get(lane.owner),
        id: session?.id || ref,
        ref,
        laneId: lane.id,
        name: parsed.name,
        roleDesc: parsed.desc || lane.title,
        harness: session?.harness || endpointHarness(lane.owner) || 'unknown',
        isLead: false,
        state,
        stateLabel: state === 'on_demand' ? '按需待命' : '已暂停',
        current: lane.current || null,
        pendingEvents: 0,
        claim: state,
      });
    }
  }

  for (const s of sessions ?? []) {
    const ref = sessionKey(s);
    if (seen.has(ref)) continue;
    const agent = agentByRef.get(ref);
    const isLead = Boolean(agent && board?.teamLead === agent.id);
    const rawName = agent?.displayName || s.title || agent?.id || s.nativeId;
    const looksPaused = /暂停|停用/.test(rawName);
    const parsed = splitRoleTitle(rawName, s.nativeId);
    addMember({
      id: s.id,
      ref,
      laneId: null,
      name: parsed.name,
      roleDesc: parsed.desc,
      harness: s.harness,
      isLead,
      state: projectPaused || looksPaused || program ? 'paused' : 'active',
      stateLabel: projectPaused || looksPaused ? '已暂停' : program ? '未分配' : '已登记',
      current: null,
      pendingEvents: 0,
      claim: 'registered',
    });
  }

  return {
    source: program && program.status !== 'invalid' ? 'program.json + todos.json' : 'workboard.json',
    status: projectPaused ? 'paused' : (program?.status || 'active'),
    objective: program?.objective || '',
    collaborationMode: program?.collaborationMode || null,
    writingMode: program?.writingMode || null,
    computePolicy: program?.computePolicy || null,
    slots: (program?.sessionProfiles ?? []).filter(p=>!p.owner),
    quotaBalancing: program?.quotaBalancing || { enabled: false, reserveFloorPct: null, strategy: null, heavyOwner: null, note: null },
    counts: {
      active: members.filter((m) => m.state === 'active').length,
      prepared: members.filter((m) => m.state === 'prepared').length,
      onDemand: members.filter((m) => m.state === 'on_demand').length,
      paused: members.filter((m) => m.state === 'paused').length,
      total: members.length,
    },
    members,
  };
}

export function displaySnapshot(raw, options = {}){
  let board,warnings=[...raw.warnings];
  try{board=readBoard(raw.project.root);}catch(e){warnings.push('展示登记不可读：'+e.message);board={displaySessions:[],items:[],collaborations:[],revision:0};}
  const keys = new Set(board.displaySessions.map(sessionKey));
  const candidates = raw.sessions.filter((session) => keys.has(sessionKey(session)));
  const ids = new Set(candidates.map((session) => session.id));
  const tasks = raw.tasks.filter((task) => ids.has(task.source) && ids.has(task.target));
  const taskParticipants = new Set(tasks.flatMap((task) => [task.source, task.target, task.returnTo]));
  const nativeKeys = new Set(candidates.filter((session) => session.source?.endsWith("-catalog")).map(sessionKey));
  // A native chat is one display registration. Preserve older generations when
  // they identify a visible task participant, but avoid extra inactive desks.
  const sessions = candidates.filter((session) =>
    session.source !== "bridge" || session.connection === "registered" ||
    !nativeKeys.has(sessionKey(session)) || taskParticipants.has(session.id)
  );
  const taskIds=new Set(tasks.map(t=>t.id));
  let teamQueue=[];
  if(board.items.some(item=>item.team)){
    try{teamQueue=projectTeamQueue(raw.project.root,board);}catch(e){warnings.push('团队队列不可用：'+e.message);}
  }
  let documents=[];
  try {
    documents=handoffs(raw.project.root).map(r=>r.state==='prepared'
      ? {...r, pickup:pickupCommand(raw.project.root,r), pickupNote:pickupNote(r)} : r);
    if(documents.some(r=>r.state==='invalid')) warnings.push('有交接记录损坏，请核对原始事件。');
  } catch { warnings.push('无法读取项目交接目录'); }
  let program=null;
  try {
    program=readProgram(raw.project.root);
    const review = program?.learning?.counts?.review;
    if (review) warnings.push(`有 ${review} 项方法改进在后续任务中出现回退，请复查原假设及验证方式。`);
    if(program?.invalid.length||program?.unhandled.some(e=>e.state==='conflict'))warnings.push('持续项目有待核对的接手或事件凭据。');
  } catch { warnings.push('持续项目记录无效，请检查项目文件。');program={status:'invalid',lanes:[],pausedLanes:[],unhandled:[],invalid:[]}; }
  let todos = {schema:1,revision:0,nextSeq:1,updatedAt:null,items:[]};
  let nativeTodos = [];
  try {
    todos = readTodos(raw.project.root);
  } catch (e) {
    warnings.push('项目待办不可读：' + e.message);
  }
  try {
    const todoSessions = sessions.length
      ? sessions
      : raw.sessions.filter(s => s.harness === 'antigravity' || s.harness === 'codex');
    nativeTodos = collectNativeTodos(raw.project.root, { home: options.home, sessions: todoSessions });
  } catch {}
  const tCounts = todoCounts(todos);
  const liveTeam = deriveLiveTeam(raw.project.root, { program, board, todos, sessions, rawSessions: raw.sessions });
  const out={...raw,program,liveTeam,handoffs:documents,sessions,tasks,deliveries:raw.deliveries.filter(d=>taskIds.has(d.taskId)),runs:raw.runs.filter(r=>taskIds.has(r.taskId)),warnings,
    sessionCatalog:raw.sessions.map(s=>({id:s.id,harness:s.harness,nativeId:s.nativeId,title:s.title,parentNativeId:s.parentNativeId})),
    board,todos,nativeTodos,teamQueue,planProgress:planProgress(board.items),counts:{...raw.counts,sessions:sessions.length,discovered:raw.sessions.length,
      connected:sessions.filter(s=>s.connection==='registered').length,needsAttention:tasks.filter(t=>['failed','needs_input','result_reported','cancel_requested'].includes(t.state)).length,
      running:tasks.filter(t=>t.state==='running').length,verified:tasks.filter(t=>['verified','main_continued'].includes(t.state)).length,
      todosActive:tCounts.active,todosTotal:tCounts.total}};
  if(existsSync(join(raw.project.root,'.byte-os/coordination/paused.flag')))
    out.workflow={acceptance:[],evidence:[],...out.workflow,status:'paused',goal:out.workflow?.goal||'已暂停'};
  out.revision=hash({...out,observedAt:undefined});return out;
}
