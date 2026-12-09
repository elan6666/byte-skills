import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {agentContext,createAgent,bindAgent,hash,listAgents,useAgentDocument} from '../../../skills/byte-plan/scripts/agents.mjs';
import {readBoard, writeBoard, changeBoard} from '../../../skills/byte-plan/scripts/workboard.mjs';
import {readyTasks, prepareTask, reconcileTask, resumeTask, closeTeamTask} from '../../../skills/byte-plan/scripts/collaboration.mjs';

const identity = (id, harness = 'codex') => ({
  harness, native_session_id:id, host_id:'host', profile_id:'profile',
  project_id:'company', runtime_generation:'generation',
});
const deadlineAt = '2098-01-01T00:00:00Z';

function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), 'byte-team-'));
  t.after(() => rmSync(root, {recursive:true, force:true}));
  const lead = identity('lead');
  const content = identity('content', 'dsh');
  const ops = identity('ops', 'zcode');
  const agents = {lead, content, ops, editor:content};
  for (const [name, native] of Object.entries(agents)) {
    createAgent(root, name);
    bindAgent(root, name, native);
  }
  const save = (action, value) => writeBoard(root, readBoard(root).revision, board => changeBoard(board, action, value));
  save('team-lead', {agentId:'lead'});
  const sessions = Object.entries({content, ops}).map(([binding_id, native]) =>
    ({binding_id, identity:native, active:true, expires_at:deadlineAt}));
  const context = id => ({identity:lead, request_id:`request-${id}`});
  const prepare = (id, workerContext=context(id), options={}) => prepareTask(root,id,workerContext,sessions,options);
  const task = (id, agentId, {priority=0, resources=[], workflowIds=['listing'], writePaths=[], dependsOn=[], skills=[]}={}) =>
    save('task', {id, title:id, objective:id, agentId,status:'todo',participants:[],acceptance:['Compare the output'],
      team:{priority,resources,workflowIds,skills},writePaths,dependsOn,deadlineAt,
      steps:[{id:'output',title:'Deliver the output',status:'todo',evidence:[]}]});
  const observation = (p, target, state='verified') => {
    const {target:selector, request_id, operation, ...scope} = p.request;
    return {task_id:`bridge-${p.taskId}`,state,input:{...scope,source:lead,target,return_to:lead}};
  };
  const receipt = p => ({request_id:p.request.request_id,task_id:`bridge-${p.taskId}`});
  const steps = [{id:'output',title:'Deliver the output',status:'done',evidence:['out/result.json']}];
  const close = (prepared,target,status='done',state='verified') =>
    closeTeamTask(root,prepared.taskId,context(prepared.taskId),{claimId:prepared.claimId,status,
      steps:status==='done'?steps:undefined,evidence:['observed stop and resource readback'],
      record:observation(prepared,target,state),receipt:receipt(prepared)});
  const entry = id => readyTasks(root).teamQueue.find(row => row.taskId === id);
  return {root,lead,content,ops,save,sessions,prepare,task,context,observation,receipt,steps,close,entry};
}

test('two runs share one task, prioritize it, and release dependent work only after acceptance',t=>{
  const f=fixture(t);
  f.task('draft-background','content');
  f.task('photo','editor',{priority:80,workflowIds:['listing','campaign']});
  f.task('prepare-listing','ops',{dependsOn:['photo']});
  f.task('prepare-campaign','content',{workflowIds:['campaign'],dependsOn:['photo']});
  assert.deepEqual(readyTasks(f.root).ready.map(task=>task.id),['photo']);
  const unclaimed=readBoard(f.root).items.find(task=>task.id==='photo');
  assert.throws(()=>f.save('task',{...unclaimed,status:'done',steps:f.steps}),/closed claim/);
  assert.throws(()=>f.prepare('draft-background'),/queued.*photo/);
  assert.throws(()=>f.prepare('photo',{identity:f.content,request_id:'self'}),/bound lead/);
  f.task('lead-is-not-worker','lead');
  assert.equal(f.entry('lead-is-not-worker').state,'needs_worker');
  assert.throws(()=>f.prepare('lead-is-not-worker'),/dedicated worker/);
  const first=f.prepare('photo');
  const briefPath=first.request.read_paths.find(path=>path.startsWith('.byte-os/handoffs/'));
  const brief=readFileSync(join(f.root,briefPath),'utf8');
  assert.ok(briefPath.endsWith(hash(brief)+'.md'));
  assert.match(brief,/Workflow runs: listing, campaign/);
  assert.equal(f.prepare('photo').route,'recover');
  assert.equal(f.entry('draft-background').state,'waiting_session');
  const reported=f.observation(first,f.content,'result_reported');
  reconcileTask(f.root,'photo',reported,{review:true,receipt:f.receipt(first)});
  const plan=readBoard(f.root).items.find(task=>task.id==='photo');
  f.save('task',{...plan,status:'done',steps:f.steps});
  assert.equal(f.entry('photo').workflowState,'review');
  assert.equal(f.entry('prepare-listing').state,'waiting_dependency');
  assert.throws(()=>f.close(first,f.content,'done','result_reported'),/actual Bridge result/);
  f.close(first,f.content);
  assert.equal(f.prepare('photo').route,'closed');
  assert.deepEqual(readyTasks(f.root).ready.map(task=>task.id),['draft-background','prepare-listing']);
  assert.notEqual(f.entry('prepare-campaign').state,'waiting_dependency');
});

test('claims protect shared objects and overlapping paths through uncertain delivery and cancellation',t=>{
  const f=fixture(t);
  f.task('publish','content',{resources:['listing:shop/a'],writePaths:['out/listing/'],priority:80});
  f.task('stock','ops',{resources:['listing:shop/a']});
  f.task('pricing','ops',{writePaths:['out/listing/data.json']});
  f.task('unrelated','ops',{writePaths:['out/listing-other/data.json']});
  const prepared=f.prepare('publish');
  assert.deepEqual(resumeTask(f.root,'publish',f.context('publish'),null).request,prepared.request);
  assert.equal(f.entry('stock').state,'waiting_resource');
  assert.equal(f.entry('pricing').state,'waiting_resource');
  assert.equal(f.entry('unrelated').state,'ready');
  assert.throws(()=>f.close(prepared,f.content,'blocked','cancel_requested'),/actual Bridge result/);
  assert.throws(()=>closeTeamTask(f.root,'publish',{identity:f.ops},{claimId:prepared.claimId,status:'blocked'}),/original coordinator/);
  const task=readBoard(f.root).items.find(item=>item.id==='publish');
  assert.throws(()=>f.save('task',{...task,teamClaim:undefined}),/team claim and close/);
  assert.throws(()=>f.save('task',{...task,writePaths:[]}),/claimed task scope/);
  assert.throws(()=>bindAgent(f.root,'content',identity('replacement')),/reconcile the active/i);
  f.close(prepared,f.content,'blocked','cancelled');
  assert.equal(f.entry('stock').state,'ready');
  assert.equal(readBoard(f.root).items[0].teamClaim.closed.status,'blocked');
});

test('concurrent CLI dispatch reserves a shared object once and exposes the real blocker',async t=>{
  const f=fixture(t);
  f.task('first','content',{resources:['account:shop'],priority:80});
  f.task('second','ops',{resources:['account:shop']});
  const script=new URL('../../../skills/byte-plan/scripts/collaboration.mjs',import.meta.url).pathname;
  const sessions=join(f.root,'sessions.json');
  writeFileSync(sessions,JSON.stringify(f.sessions));
  const run=promisify(execFile);
  const revision=String(readBoard(f.root).revision);
  const attempts=await Promise.allSettled(['first','second'].map(id=>{
    const context=join(f.root,id+'.json');
    writeFileSync(context,JSON.stringify(f.context(id)));
    return run(process.execPath,[script,'--project',f.root,'--action','prepare','--id',id,'--context',context,'--sessions',sessions,'--revision',revision]);
  }));
  assert.equal(attempts[0].status,'fulfilled');
  assert.equal(attempts[1].status,'rejected');
  assert.equal(readBoard(f.root).items.filter(task=>task.teamClaim).length,1);
  assert.equal(f.entry('second').waitingOn,'first');
  assert.equal(f.entry('second').state,'waiting_resource');
});

test('pinned workflow owns execution, and managed write claims reject directory aliases',t=>{
  const f=fixture(t);
  mkdirSync(join(f.root,'actual'));
  symlinkSync('actual',join(f.root,'alias'));
  f.task('work','content',{writePaths:['alias/out.json']});
  assert.throws(()=>f.prepare('work'),/real path/);
  mkdirSync(join(f.root,'.byte-os/coordination'));
  writeFileSync(join(f.root,'.byte-os/coordination/state.json'),JSON.stringify({overall_outcome:{workflow:{engine:'byte-workflow/v1'}}}));
  assert.equal(f.prepare('work').route,'workflow');
  assert.equal(f.entry('work').state,'workflow_owned');
  assert.equal(readBoard(f.root).items[0].teamClaim,undefined);
});

test('long role guidance travels as an immutable scoped brief within the Bridge message limit',t=>{
  const f=fixture(t);
  const guidance='# Content editor\n'+'Review sources and verify deliverables.\n'.repeat(3000);
  writeFileSync(join(f.root,'.byte-os/agents/content.md'),guidance);
  f.task('long-guide','content');
  const {request}=f.prepare('long-guide');
  const path=request.read_paths.find(name=>name.startsWith('.byte-os/handoffs/'));
  const brief=readFileSync(join(f.root,path),'utf8');
  assert.match(request.goal,/Read|read/);
  assert.ok(brief.includes(guidance));
  assert.ok(path.endsWith(hash(brief)+'.md'));
  assert.ok(Buffer.byteLength(JSON.stringify(request))<65536);
});

test('team assignment combines project guidance, role, and selected skills across handoff recovery',t=>{
  const f=fixture(t);
  const path='skills/catalog/SKILL.md';
  const original='# Catalog skill\nCheck the product ID before changing its record.\n';
  const rolePath='agent.md';
  mkdirSync(join(f.root,'skills/catalog'),{recursive:true});
  writeFileSync(join(f.root,path),original);
  writeFileSync(join(f.root,'AGENTS.md'),'# Shared project rules\n');
  writeFileSync(join(f.root,rolePath),'# Catalog editor\nOwn the catalog review.\n');
  useAgentDocument(f.root,'content',rolePath);
  bindAgent(f.root,'content',f.content);
  for(const role of ['content','ops'])mkdirSync(join(f.root,'.byte-os/agents',role));
  const contentMemory='.byte-os/agents/content/MEMORY.md';
  writeFileSync(join(f.root,contentMemory),'Catalog: prefer validating the source ID.\n');
  writeFileSync(join(f.root,'.byte-os/agents/ops/MEMORY.md'),'Ops-only note about fulfillment.\n');
  writeFileSync(join(f.root,'.byte-os/USER.md'),'User requests a short summary.\n');
  assert.equal(listAgents(f.root).find(agent=>agent.id==='content').document,rolePath);
  assert.match(agentContext(f.root,f.content).preferences.content,/short summary/);
  assert.match(agentContext(f.root,f.ops).agents[0].memory.content,/Ops-only/);
  assert.throws(()=>f.task('unsafe','ops',{skills:['../outside/SKILL.md']}),/project-relative/);
  f.task('catalog','content',{skills:['byte-build',path]});
  const prepared=f.prepare('catalog');
  const {request}=prepared;
  const briefPath=request.read_paths.find(item=>item.startsWith('.byte-os/handoffs/'));
  const brief=readFileSync(join(f.root,briefPath),'utf8');
  assert.ok(request.read_paths.includes('AGENTS.md'));
  assert.ok(request.read_paths.includes(path));
  assert.ok(request.read_paths.includes(rolePath));
  assert.match(brief,/Load the applicable installed skill by name: byte-build/);
  assert.ok(brief.includes(original)&&brief.includes(hash(original)));
  assert.match(brief,/Own the catalog review/);
  assert.match(brief,/short summary/);
  assert.match(brief,/validating the source ID/);
  assert.doesNotMatch(brief,/Ops-only/);
  writeFileSync(join(f.root,path),'# Improved catalog skill\n');
  writeFileSync(join(f.root,rolePath),'# Catalog editor\nOwn catalog review and checksum verification.\n');
  writeFileSync(join(f.root,contentMemory),'Catalog: check the final exported ID first.\n');
  writeFileSync(join(f.root,'.byte-os/USER.md'),'User requests a short, evidence-linked summary.\n');
  assert.deepEqual(resumeTask(f.root,'catalog',f.context('catalog'),null).request,request);
  assert.equal(readFileSync(join(f.root,briefPath),'utf8'),brief);
  f.close(prepared,f.content);
  f.task('catalog-next','content',{skills:[path]});
  const next=f.prepare('catalog-next').request.read_paths.find(item=>item.startsWith('.byte-os/handoffs/'));
  const evolved=readFileSync(join(f.root,next),'utf8');
  assert.match(evolved,/Improved catalog skill/);
  assert.match(evolved,/catalog review and checksum verification/);
  assert.match(evolved,/final exported ID first/);
  assert.match(evolved,/evidence-linked summary/);
  assert.doesNotMatch(evolved,/Ops-only|validating the source ID/);
});
