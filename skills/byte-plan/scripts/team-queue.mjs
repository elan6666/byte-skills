// Reservations are part of the workboard transaction, shared by every team workflow.
const workflowId = /^[\p{L}\p{N}][\p{L}\p{N}_.:-]{0,99}$/u;
const resourceId = /^[a-z][a-z0-9_-]*:[\p{L}\p{N}][\p{L}\p{N}_.:/-]{0,199}$/u;
const skillId = /^[a-z][a-z0-9-]{0,63}$/;
const sessionFields = ['harness', 'nativeId', 'hostId', 'profileId'];
const exactSession = session => session && sessionFields.every(key =>
  typeof session[key] === 'string' && session[key].length > 0 && session[key].length <= 200
);
const sameWorker = (a, b) => a && b && sessionFields.every(key => !a[key] || !b[key] || a[key] === b[key]);

function canonicalPath(path) {
  if (path.startsWith('/') || path.includes('\\') || path.split('/').includes('..'))
    throw Error('Team write scopes must be project-relative paths');
  return path.split('/').filter(part => part && part !== '.').join('/').normalize('NFC').toLowerCase() || '.';
}

function conflicts(first, second) {
  if ((first.team.resources ?? []).some(key => (second.team.resources ?? []).includes(key))) return true;
  const left = (first.writePaths ?? []).map(canonicalPath);
  const right = (second.writePaths ?? []).map(canonicalPath);
  return left.some(a => right.some(b => a === '.' || b === '.' || a === b || a.startsWith(b + '/') || b.startsWith(a + '/')));
}

export function validateTeamQueue(board) {
  const claims = [];
  for (const task of board.items) {
    const {team, teamClaim} = task;
    if (team === undefined && teamClaim === undefined) continue;
    if (!team || !task.agentId || !Array.isArray(team.workflowIds) || !team.workflowIds.length ||
        team.workflowIds.length > 30 || !team.workflowIds.every(id => typeof id === 'string' && workflowId.test(id)) ||
        new Set(team.workflowIds).size !== team.workflowIds.length) throw Error('Team tasks require an agent and unique workflow IDs');
    if (team.priority !== undefined && (!Number.isSafeInteger(team.priority) || team.priority < 0 || team.priority > 100))
      throw Error('Team priority must be an integer from 0 to 100');
    if (team.resources !== undefined && (!Array.isArray(team.resources) || team.resources.length > 30 ||
        !team.resources.every(key => typeof key === 'string' && key === key.normalize('NFC').toLowerCase() && resourceId.test(key)) ||
        new Set(team.resources).size !== team.resources.length)) throw Error('Use unique canonical team resource keys such as listing:shop/item');
    if (team.skills !== undefined) {
      if (!Array.isArray(team.skills) || team.skills.length > 30 || new Set(team.skills).size !== team.skills.length ||
          !team.skills.every(item => typeof item === 'string' && item.length <= 500 &&
            (skillId.test(item) || item.endsWith('/SKILL.md') && canonicalPath(item) !== '.')))
        throw Error('Use unique skill names or project-relative paths ending in /SKILL.md');
    }
    for (const path of task.writePaths ?? []) canonicalPath(path);
    if (teamClaim === undefined) {
      if (task.handoff || task.bridgeTaskId || task.status === 'done')
        throw Error('Team completion requires a closed claim; reconcile existing Bridge work before adopting the queue');
      continue;
    }
    if (!teamClaim || !exactSession(teamClaim.worker) || !exactSession(teamClaim.coordinator) ||
        typeof teamClaim.id !== 'string' || !/^[\da-f-]{36}$/i.test(teamClaim.id) ||
        !Number.isFinite(Date.parse(teamClaim.startedAt)) || !task.handoff ||
        !sameWorker(teamClaim.worker, task.handoff.target) || !sameWorker(teamClaim.coordinator, task.handoff.source) ||
        sameWorker(teamClaim.worker, teamClaim.coordinator)) throw Error('Invalid team claim');
    if (teamClaim.closed) {
      const closed = teamClaim.closed;
      if (!Number.isFinite(Date.parse(closed.at)) || !['done', 'blocked'].includes(closed.status) ||
          task.status !== closed.status || !task.bridgeTaskId)
        throw Error('Invalid closed team claim');
      continue;
    }
    if (task.status === 'todo' || task.status === 'done') throw Error('Close the active team claim before changing to a terminal state');
    if (claims.some(prior => sameWorker(prior.teamClaim.worker, teamClaim.worker) || conflicts(prior, task)))
      throw Error('Concurrent team claims conflict');
    claims.push(task);
  }
}

const priority = task => task.team.priority ?? 0;
const deadline = task => task.deadlineAt ? Date.parse(task.deadlineAt) : Infinity;

export function teamQueue(board, now = Date.now()) {
  const active = board.items.filter(task => task.teamClaim && !task.teamClaim.closed);
  const byId = new Map(board.items.map(task => [task.id, task]));
  const bindings = new Map((board.agents ?? []).map(agent => [agent.id, agent.session]));
  const ordered = board.items.filter(task => task.team).sort((a, b) => priority(b) - priority(a) || deadline(a) - deadline(b));
  const lead = bindings.get(board.teamLead);
  const ready = [];
  return ordered.map(task => {
    const worker = task.teamClaim?.worker ?? bindings.get(task.agentId);
    const row = {taskId:task.id, title:task.title, agentId:task.agentId, workflowIds:task.team.workflowIds, priority:priority(task)};
    if (task.teamClaim) {
      return {...row, state:task.teamClaim.closed ? task.status : 'claimed', workflowState:task.status,
        worker, claimId:task.teamClaim.id};
    }
    if (task.status !== 'todo') return {...row, state:task.status};
    const dependency = (task.dependsOn ?? []).find(id => byId.get(id)?.status !== 'done');
    if (dependency) return {...row, state:'waiting_dependency', waitingOn:dependency};
    if (deadline(task) <= now) return {...row, state:'expired'};
    if (!lead) return {...row, state:'no_lead'};
    if (!worker) return {...row, state:'unbound'};
    if (sameWorker(lead, worker)) return {...row, state:'needs_worker'};
    if (!task.acceptance.length) return {...row, state:'needs_acceptance'};
    const busy = active.find(other => sameWorker(worker, other.teamClaim.worker));
    if (busy) return {...row, state:'waiting_session', waitingOn:busy.id};
    const resource = active.find(other => conflicts(task, other));
    if (resource) return {...row, state:'waiting_resource', waitingOn:resource.id};
    const earlier = ready.find(candidate => sameWorker(worker, candidate.worker) || conflicts(task, candidate.task));
    if (earlier) return {...row, state:'queued', waitingOn:earlier.task.id};
    ready.push({task, worker});
    return {...row, state:'ready'};
  });
}
