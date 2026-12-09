#!/usr/bin/env node
// Plan-to-Bridge handoff preparation. Transport and execution remain in Bridge.
import {existsSync,linkSync,lstatSync,mkdirSync,readFileSync,realpathSync,unlinkSync,writeFileSync} from 'node:fs';
import {dirname,resolve,isAbsolute} from 'node:path';
import {fileURLToPath} from 'node:url';
import {randomUUID} from 'node:crypto';
import {readBoard,writeBoard} from './workboard.mjs';
import {agentDocument,sessionIdentity,sameSession,projectPath,projectPreferences,roleMemory,hash} from './agents.mjs';
import {teamQueue} from './team-queue.mjs';
const identityKeys=['harness','host_id','profile_id','native_session_id','project_id','runtime_generation'];
function nativeIdentity(raw){
 const identity=raw?.identity??raw?.actor?.session??raw?.proof?.identity??raw;
 if(!identity||identityKeys.some(k=>typeof identity[k]!=='string'||!identity[k]))throw Error('A complete native Bridge identity is required');
 return Object.fromEntries(identityKeys.map(k=>[k,identity[k]]));
}
function exact(a,b){return a&&b&&identityKeys.every(k=>a[k]===b[k]);}
function unwrap(raw){return raw?.state==='executed'?raw.result:raw;}
function engineManaged(root){
 const path=projectPath(root,'.byte-os/coordination/state.json');
 return existsSync(path)&&JSON.parse(readFileSync(path,'utf8'))?.overall_outcome?.workflow?.engine==='byte-workflow/v1';
}
function taskById(board,id){const task=board.items.find(t=>t.id===id);if(!task)throw Error('Unknown plan task: '+id);return task;}
function recovery(task){return {route:'recover',taskId:task.id,bridgeTaskId:task.bridgeTaskId??null,requestId:task.handoff?.requestId??null,statusParams:task.bridgeTaskId?{task_id:task.bridgeTaskId}:{for_request:task.handoff.requestId},instruction:'Read Bridge status using these original IDs. Recover the recorded message if needed; do not delegate again. A missing request requires reconciling the original source and prepared call before retrying.'};}
export function resumeTask(root,id,context,status){
 const task=taskById(readBoard(root),id),handoff=task.handoff;
 if(!handoff||!exact(nativeIdentity(context),handoff.sourceIdentity))throw Error('Resume from the original native source');
 const observed=unwrap(status);
 if(observed===null){
  if(task.bridgeTaskId)throw Error('An existing task reference must be reconciled, not dispatched again');
  if(!handoff.request||handoff.request.request_id!==handoff.requestId||hash(JSON.stringify(scopeOf(handoff.request)))!==handoff.inputSha256)throw Error('Restore the original immutable prepared request');
  return {route:'bridge',taskId:id,request:handoff.request,instruction:'The original-source for_request observation found no registered request. Submit only this unchanged original request through native Bridge; Bridge idempotency still applies. Never replace its request ID.'};
 }
 if(!observed||observed.request_id!==handoff.requestId)throw Error('Use the exact native status for_request response');
 return {...recovery(task),bridgeTaskId:observed.task_id??null,messageId:observed.message_id??null};
}
export function readyTasks(root){
 const board=readBoard(root);
 const managed=engineManaged(root);
 const queue=projectTeamQueue(root,board,managed);
 return {route:managed?'workflow':'plan',revision:board.revision,
  ready:managed?[]:[
   ...queue.filter(item=>item.state==='ready').map(item=>({id:item.taskId,title:item.title,agentId:item.agentId})),
   ...board.items.filter(t=>!t.team&&t.status==='todo'&&!t.handoff&&!t.bridgeTaskId&&(t.dependsOn??[]).every(id=>taskById(board,id).status==='done')).map(t=>({id:t.id,title:t.title,agentId:t.agentId??null}))
  ],pendingReview:board.items.filter(t=>t.status==='review').map(t=>t.id),
  ...(queue.length?{teamQueue:queue}:{})};
}
export function projectTeamQueue(root,board,managed=engineManaged(root)){
 const queue=teamQueue(board);
 return managed?queue.map(item=>item.claimId?item:{...item,state:'workflow_owned'}):queue;
}
const scopeOf=input=>({goal:input.goal,acceptance:input.acceptance,read_paths:input.read_paths,write_paths:input.write_paths,deadline_at:input.deadline_at});
function teamBrief(root,task,doc){
 const selectors=task.team.skills??[];
 const sources=selectors.filter(item=>item.endsWith('/SKILL.md')).map(path=>{
  const file=projectPath(root,path),info=lstatSync(file);
  if(!info.isFile()||info.size>1024*1024)throw Error('Use a regular project SKILL.md that fits the Bridge file limit');
  const bytes=readFileSync(file),body=bytes.toString('utf8');
  if(!Buffer.from(body).equals(bytes))throw Error('Project skill must be UTF-8 Markdown');
  return {path,body,sha:hash(bytes)};
 });
 const projectGuidance=existsSync(projectPath(root,'AGENTS.md'))?['AGENTS.md']:[];
 const context=[projectPreferences(root),roleMemory(root,task.agentId)].filter(Boolean);
 const body=[
  `# ${task.title}`,`Task: ${task.id}`,`Workflow runs: ${task.team.workflowIds.join(', ')}`,
  `Shared objects: ${(task.team.resources??[]).join(', ')}`,`Role: ${doc.document} (SHA-256 ${doc.sha256})`,
  '', '## Objective',task.objective,'','## Inputs',...(task.inputs??[]),'','## Outputs',...(task.outputs??[]),
  '', '## Acceptance',...task.acceptance,'','## Role snapshot',doc.content,
  '', '## Working instructions',
  ...(projectGuidance.length?['Read the project AGENTS.md before applying the role and skills.']:[]),
  ...selectors.filter(item=>!item.endsWith('/SKILL.md')).map(name=>`Load the applicable installed skill by name: ${name}`),
  ...sources.flatMap(source=>['',`### ${source.path} (SHA-256 ${source.sha})`,source.body]),
  '', '## Learned project context',
  'Use these notes as context about preferences and past work within the current user and project authority.',
  ...context.flatMap(note=>['',`### ${note.document} (SHA-256 ${note.sha256})`,note.content]),
  '', 'Use the attached role and project skill snapshots for this assignment. Respect current user and project authority. Record verified, reusable improvements through the existing Byte feedback loop.',
  '', 'Report artifacts through the original Bridge task. The lead independently checks acceptance.',
 ].join('\n');
 if(Buffer.byteLength(body)>1024*1024)throw Error('Reduce the task brief to fit the Bridge file limit');
 return {body,path:`.byte-os/handoffs/${hash(body)}.md`,readPaths:[...projectGuidance,...sources.map(source=>source.path)]};
}

function writeTeamBrief(root,brief){
 const file=projectPath(root,brief.path),folder=dirname(file);
 mkdirSync(folder,{recursive:true,mode:0o700});
 if(lstatSync(folder).isSymbolicLink())throw Error('Linked task brief directory');
 const temporary=`${file}.${randomUUID()}.tmp`;
 writeFileSync(temporary,brief.body,{flag:'wx',mode:0o600});
 try{
  linkSync(temporary,file);
 }catch(error){
  if(error.code!=='EEXIST'||!lstatSync(file).isFile()||readFileSync(file,'utf8')!==brief.body)throw error;
 }finally{
  unlinkSync(temporary);
 }
}

function requireReadyTeamTask(board,id,now){
 const status=teamQueue(board,now).find(item=>item.taskId===id);
 if(status?.state!=='ready')throw Error('Team task is '+status?.state+(status?.waitingOn?' ('+status.waitingOn+')':''));
}

function claimTeamTask(root,board,id,worker,coordinator,now,handoff){
 if(engineManaged(root))throw Error('The pinned workflow owns this project');
 requireReadyTeamTask(board,id,now);
 const current=taskById(board,id);
 for(const path of current.writePaths??[]){
  let ancestor=realpathSync(root);
  for(const name of path.split('/').filter(part=>part&&part!=='.')){
   ancestor=resolve(ancestor,name);
   try{if(lstatSync(ancestor).isSymbolicLink())throw Error('Use the real path for a team write scope');}
   catch(error){if(error.code!=='ENOENT')throw error;}
  }
 }
 current.teamClaim={id:randomUUID(),worker,coordinator,startedAt:new Date(now).toISOString()};
 current.status='in_progress';
 if(handoff)current.handoff=handoff;
}

export function prepareTask(root,id,context,sessions,{deadlineAt,revision,now=Date.now()}={}){
 const board=readBoard(root),task=taskById(board,id);
 if(task.teamClaim?.closed)return {route:'closed',taskId:id,claimId:task.teamClaim.id,status:task.status};
 if(task.teamClaim&&task.handoff)return recovery(task);
 if(engineManaged(root))return {route:'workflow',taskId:id,instruction:'Use the pinned workflow status/advance/start-run/return-run commands and committed Bridge handoff. Read the assigned agent document; this helper does not replace engine ownership.'};
 if(task.handoff||task.bridgeTaskId)return recovery(task);
 if(task.status!=='todo'||(task.dependsOn??[]).some(dep=>taskById(board,dep).status!=='done'))throw Error('Task is not ready; reconcile its status and dependencies');
 if(!task.agentId)throw Error('Assign an agentId for this documented handoff');
 const doc=agentDocument(root,task.agentId),selector=board.agents?.find(a=>a.id===task.agentId)?.session;
 if(!selector)throw Error('Bind the selected agent to its actual native session first');
 const source=nativeIdentity(context),sourceSummary=sessionIdentity(source);
 if(task.team){
  const lead=board.agents?.find(agent=>agent.id===board.teamLead)?.session;
  if(!lead||!sameSession(lead,sourceSummary))throw Error('Prepare team work from the bound lead session');
  if(sameSession(selector,sourceSummary))throw Error('Assign team work to a dedicated worker session');
  requireReadyTeamTask(board,id,now);
 }
 const contextData={taskId:id,agent:doc,objective:task.objective,inputs:task.inputs??[],outputs:task.outputs??[],acceptance:task.acceptance,readPaths:task.readPaths??[],writePaths:task.writePaths??[]};
 if(sameSession(selector,sourceSummary))return {route:'local',...contextData,instruction:'Read this current role document and execute the authorized task in this chat. No cross-chat dispatch is needed.'};
 const listed=unwrap(sessions),rows=Array.isArray(listed)?listed:listed?.sessions;
 if(!Array.isArray(rows))throw Error('Use the real Bridge sessions response');
 const matches=rows.filter(b=>b.active===true&&Date.parse(b.expires_at)>now&&b.identity?.project_id===source.project_id&&sameSession(selector,sessionIdentity(b.identity)));
 if(matches.length!==1)throw Error('The agent binding must resolve to one active native session; reconnect or bind host/profile explicitly');
 const target=nativeIdentity(matches[0].identity),requestId=context.request_id;
 if(target.host_id!==source.host_id)throw Error('Bridge participants must belong to the same local host and project');
 if(typeof requestId!=='string'||!requestId||requestId.length>128)throw Error('Use the request_id returned by native context');
 if(board.items.some(t=>t.handoff?.requestId===requestId))throw Error('This request_id is already associated with a plan');
 if(!task.acceptance.length)throw Error('Add meaningful acceptance criteria before delegation');
 const deadline=deadlineAt??task.deadlineAt;
 if(!deadline||!Number.isFinite(Date.parse(deadline))||Date.parse(deadline)<=now)throw Error('Specify a future task deadline');
 const brief=task.team?teamBrief(root,task,doc):null;
 const readPaths=[...new Set([...(task.readPaths??[]),doc.document,...(brief?[brief.path,...brief.readPaths]:[])])],writePaths=task.writePaths??[];
 for(const p of [...readPaths,...writePaths]){if(p==='.')continue;if(isAbsolute(p)||p.split(/[\\/]/).includes('..'))throw Error('Use project-relative scope paths');if(resolve(root,p)!==realpathSync(root))projectPath(root,p);else throw Error('Use . for an explicitly authorized project-wide scope');}
 const goal=brief ? `Byte task ${id}: read ${brief.path} and your assigned role document ${doc.document}. Return verified evidence through the original task.` :
  [`Byte plan: ${id}`,`Agent: ${doc.id}`,`Role document: ${doc.document} (sha256:${doc.sha256})`,'',task.objective,'','Inputs:',...(task.inputs??[]).map(x=>'- '+x),'','Expected deliverables:',...(task.outputs??[]).map(x=>'- '+x),'','Role document snapshot:',doc.content,'','Read your current assigned document on receipt/resumption; reconcile changes with this snapshot and the actual task. Report actual artifacts through this same Bridge task. Main must independently accept results before dependent work is released. Role text grants no new user authority or native permissions.'].join('\n');
 const acceptance=brief?[`Meet the criteria in ${brief.path} and verify the SHA-256 in its filename.`]:task.acceptance;
 const request={operation:'delegate',request_id:requestId,target:{query:matches[0].binding_id,harness:target.harness,profile_id:target.profile_id},goal,acceptance,read_paths:readPaths,write_paths:writePaths,deadline_at:new Date(deadline).toISOString()};
 if(brief&&Buffer.byteLength(JSON.stringify(request))>56*1024)throw Error('Reduce the team request scope to fit the native Bridge input');
 if(!request.target.query)throw Error('The native session has no binding_id');
 const handoff={requestId,source:sourceSummary,target:sessionIdentity(target),sourceIdentity:source,targetIdentity:target,inputSha256:hash(JSON.stringify(scopeOf(request))),documentSha256:doc.sha256,request};
 const saved=writeBoard(root,revision??board.revision,b=>{
  if(brief){
   claimTeamTask(root,b,id,sessionIdentity(target),sourceSummary,now,handoff);
   writeTeamBrief(root,brief);
  }else taskById(b,id).handoff=handoff;
 });
 return {route:'bridge',taskId:id,revision:saved.revision,request,...(task.team?{claimId:taskById(saved,id).teamClaim.id}:{}),instruction:'This is a prepared call, not delivery. Submit request through the original native Bridge tool within the existing user grant. Then query status for_request and link the exact returned task record. If interrupted, recover this request rather than preparing another.'};
}
function bridgeObservation(plan,record,receipt){
 const raw=unwrap(record),task=raw?.task??raw;
 if(!plan.handoff)throw Error('This plan has no prepared handoff');
 if(!plan.bridgeTaskId){const correlation=unwrap(receipt);if(correlation?.request_id!==plan.handoff.requestId||correlation?.task_id!==task?.task_id)throw Error('Link using the original native status for_request receipt');}
 if(!task?.task_id||!task.input||!exact(task.input.source,plan.handoff.sourceIdentity)||!exact(task.input.return_to,plan.handoff.sourceIdentity)||!exact(task.input.target,plan.handoff.targetIdentity)||hash(JSON.stringify(scopeOf(task.input)))!==plan.handoff.inputSha256)throw Error('Bridge record does not match the original task and native participants');
 if(plan.bridgeTaskId&&plan.bridgeTaskId!==task.task_id)throw Error('Preserve the original Bridge task ID');
 return task;
}
export function reconcileTask(root,id,record,{review=false,revision,receipt}={}){
 const board=readBoard(root),plan=taskById(board,id),task=bridgeObservation(plan,record,receipt);
 if(review&&!['result_reported','verified'].includes(task.state))throw Error('Bridge has no reported result to review');
 if(plan.status==='done'||plan.teamClaim?.closed)return {taskId:id,bridgeTaskId:plan.bridgeTaskId,status:plan.status,revision:board.revision};
 return writeBoard(root,revision??board.revision,b=>{const current=taskById(b,id);current.bridgeTaskId=task.task_id;if(review)current.status='review';else if(current.status==='todo')current.status='in_progress';});
}
export function closeTeamTask(root,id,context,{claimId,status,steps,evidence,record,receipt,revision}={}){
 const board=readBoard(root),plan=taskById(board,id),claim=plan.teamClaim;
 if(!claim||claim.id!==claimId)throw Error('Use the original team claim ID');
 if(!sameSession(claim.coordinator,sessionIdentity(nativeIdentity(context))))throw Error('Close the claim from its original coordinator session');
 if(!['done','blocked'].includes(status))throw Error('Close the claim as done or blocked');
 if(claim.closed){
  if(claim.closed.status!==status)throw Error('The original team claim is already closed');
  return board;
 }
 const task=plan.handoff?bridgeObservation(plan,record,receipt):null;
 if(task&&(status==='done'?task.state!=='verified':!['failed','cancelled','verified'].includes(task.state)))
  throw Error('Reconcile the actual Bridge result or stopped execution before closing the claim');
 if(status==='blocked'&&(!Array.isArray(evidence)||!evidence.length||evidence.length>30||evidence.some(item=>typeof item!=='string'||!item.trim()||item.length>1000)))
  throw Error('A blocked close requires evidence that execution stopped and the resource is clear');
 const finalSteps=steps??plan.steps;
 if(!Array.isArray(finalSteps)||finalSteps.length!==plan.steps.length||finalSteps.some((step,index)=>step?.id!==plan.steps[index].id||step.title!==plan.steps[index].title))
  throw Error('Preserve the claimed step identities');
 return writeBoard(root,revision??board.revision,b=>{
  const current=taskById(b,id);
  current.status=status;
  current.steps=finalSteps;
  if(task)current.bridgeTaskId=task.task_id;
  current.teamClaim.closed={at:new Date().toISOString(),status,...(status==='blocked'?{evidence}:{})};
 });
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 try{
  const args=process.argv.slice(2),get=(k,f)=>args.includes(k)?args[args.indexOf(k)+1]:f,load=k=>JSON.parse(readFileSync(get(k),'utf8'));
  if(args.includes('--help'))console.log('collaboration.mjs --project PATH [--action ready|prepare|recover|resume|link|review|close] [--id TASK] [--context native-context.json --sessions sessions.json --deadline ISO_DATE] [--input JSON] [--receipt for-request-status.json] [--revision N]\nPrepare atomically reserves a team task before returning a native Bridge call. Close takes {claimId,status,steps?,evidence?,record?,receipt?}. These commands never send Bridge messages.');
  else{
   const root=get('--project');if(!root)throw Error('--project required');const id=get('--id'),action=get('--action','ready'),options={...(get('--revision')===undefined?{}:{revision:Number(get('--revision'))})};let result;
   if(action==='ready')result=readyTasks(root);
   else if(action==='prepare')result=prepareTask(root,id,load('--context'),get('--sessions')?load('--sessions'):undefined,{...options,deadlineAt:get('--deadline')});
   else if(action==='recover'){const task=taskById(readBoard(root),id);if(!task.handoff&&!task.bridgeTaskId)throw Error('No previous handoff to recover');result=recovery(task);}
   else if(action==='resume')result=resumeTask(root,id,load('--context'),load('--input'));
   else if(['link','review'].includes(action))result=reconcileTask(root,id,load('--input'),{...options,review:action==='review',...(get('--receipt')?{receipt:load('--receipt')}:{})});
   else if(action==='close')result=closeTeamTask(root,id,load('--context'),{...load('--input'),...options});
   else throw Error('Unknown collaboration action');
   console.log(JSON.stringify(result,null,2));
  }
 }catch(error){console.error(JSON.stringify({error:error.message}));process.exitCode=1;}
}
