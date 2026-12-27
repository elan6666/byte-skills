import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtempSync, mkdirSync, writeFileSync, symlinkSync, rmSync, unlinkSync, renameSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { exchange } from '../../../skills/byte-do/scripts/handoff.mjs';
import { readProgram, readProgress, programHints, waitProgram, acknowledge, emitEvent } from '../../../skills/byte-do/scripts/program.mjs';
import { displaySnapshot } from '../lib/workboard.mjs';
import { resolveProfile } from '../../../skills/byte-do/scripts/program.mjs';
import { applyTodoAction, emptyTodos } from '../../../skills/byte-do/scripts/todo.mjs';

const levels={light:'medium',standard:'high',hard:'xhigh'};

test('model-only profiles do not pin effort or turn a past observation into a change request', t => {
  const {root,p,save}=fixture(t);
  const owner='codex:app:owner';
  p.pausedLanes=[{id:'writer',owner,title:'Editor',mode:'on_demand'}];
  p.sessionProfiles=[{owner,model:'a'}, {name:'Helper',mode:'planned',model:'b'}];
  save();
  assert.equal(resolveProfile(root,owner).check,'unverified');
  for (const effort of ['low','high','xhigh','max','ultra']) {
    p.sessionReadbacks={[owner]:{at:'2025-01-03T00:00:00Z',model:'a',effort}};
    save();
    assert.equal(programHints(root,owner).profile.check,'model_matched');
    for (const tier of ['light','standard','hard']) {
      const r=resolveProfile(root,owner,tier);
      assert.equal(r.check,'model_matched');
      assert.equal(r.observed.effort,effort);
      assert.equal(r.effort,undefined);
      assert.equal(r.codexOptions,undefined);
    }
  }
  p.sessionReadbacks[owner].model='other';
  save();
  assert.equal(resolveProfile(root,owner).check,'model_mismatch');
  for (const invalid of [null,{}, {hard:'high'}, {...levels,extra:'max'}]) {
    p.sessionProfiles[0].levels=invalid;
    save();
    assert.throws(()=>readProgram(root));
  }
});
test('one model per endpoint, per-turn effort, scoped hints and separate historical observations',t=>{
  const {root,p,save}=fixture(t);
  const owner='codex:app:owner';
  p.pausedLanes=[{id:'writer',owner,title:'Editor',mode:'on_demand'}];
  p.sessionProfiles=[{owner,model:'a',levels},{name:'New role',mode:'planned',model:'b',levels}];
  save();
  assert.equal(resolveProfile(root,owner).check,'unverified');
  assert.equal(programHints(root,p.lead).profile,undefined);
  assert.deepEqual(programHints(root,owner).lanes,[]);
  assert.throws(()=>resolveProfile(root,'codex:cli:owner'));
  assert.throws(()=>resolveProfile(root,'New role'));
  assert.throws(()=>resolveProfile(root,owner,'custom'));
  p.sessionReadbacks={[owner]:{at:'2025-01-03T00:00:00Z',model:'a',effort:'medium',privateText:'private'}};
  save();
  assert.equal(resolveProfile(root,owner,'light').check,'matched');
  assert.equal(resolveProfile(root,owner,'hard').check,'effort_change');
  assert.deepEqual(resolveProfile(root,owner,'hard').codexOptions,{threadId:'owner',model:'a',thinking:'xhigh'});
  p.sessionProfiles[0].levels = {...levels,hard:'ultra'};
  save();
  assert.equal(resolveProfile(root,owner,'hard').codexOptions.thinking,'ultra');
  assert.ok(!JSON.stringify(readProgram(root)).includes('privateText'));
  p.sessionReadbacks[owner].model='other';
  p.status='paused';save();
  assert.equal(resolveProfile(root,owner).check,'model_mismatch');
  assert.equal(resolveProfile(root,owner).codexOptions,undefined);
  p.sessionProfiles.push({owner,model:'duplicate',levels});save();
  assert.throws(()=>readProgram(root));
});
test('prepared work is separate from active work, aliases do not assign writing to the lead',t=>{
  const {root,p,write,save}=fixture(t);
  const owner='codex:app:reader';
  const {requestSha256}=exchange(root,'prepare',{session:p.lead,id:'next',to:owner,brief:'policy.md'});
  p.lanes.push({id:'reader',owner,title:'Reader',dir:'work/next',handoff:'next',requestSha256});
  p.pausedLanes=[{id:'writing',owner:'gamma:app:w',title:'文书',mode:'on_demand'}];
  p.sessionProfiles=[{owner:p.lead,model:'a',levels,aliases:['Old name']},
    {name:'Future',mode:'planned',model:'b',levels}];
  save();
  const store=emptyTodos();
  for (const alias of ['文书','oldname']) applyTodoAction(store,'add',{owner:alias,title:alias,status:'doing'});
  write('.byte-os/todos.json',JSON.stringify(store));
  const {liveTeam:team}=displaySnapshot({project:{root},warnings:[],sessions:[],tasks:[],runs:[],deliveries:[],counts:{}});
  assert.equal(team.counts.prepared,1);
  assert.equal(team.slots.length,1);
  assert.equal(team.members.find(x=>x.laneId==='reader').state,'prepared');
  assert.deepEqual(team.members.find(x=>x.isLead).doingTodos.map(x=>x.title),['oldname']);
  assert.deepEqual(team.members.find(x=>x.laneId==='writing').doingTodos.map(x=>x.title),['文书']);
});

function fixture(t){
  const root=mkdtempSync(join(tmpdir(),'byte-project-'));
  t.after(()=>rmSync(root,{force:true,recursive:true}));
  const write=(p,v)=>writeFileSync(join(root,p),v);
  const lead='alpha:app:lead';
  const p={version:1,status:'active',lead,policy:'policy.md',objective:'release',lanes:[]};
  const save=()=>write('.byte-os/program.json',JSON.stringify(p));
  write('policy.md','project limits');
  for(const id of ['a','b']){
    const owner='beta:app:'+id;
    const name='work/'+id;
    for(const d of ['/events','/receipts'])mkdirSync(join(root,name+d),{recursive:true});
    write(id+'.md','brief '+id);
    const {requestSha256}=exchange(root,'prepare',{session:lead,id,to:owner,brief:id+'.md'});
    exchange(root,'take',{session:owner,id,sha:requestSha256});
    p.lanes.push({id,owner,title:id,dir:name,handoff:id,requestSha256});
  }
  save();
  return {root,write,p,save};
}
test('lead transfer preserves verified original claims and moves only event authority',t=>{
  const {root,p,write,save}=fixture(t);
  const old=p.lead;
  p.lead='gamma:app:next';
  save();
  assert.equal(readProgram(root).invalid.length,2);
  for(const l of p.lanes) l.handoffFrom=old;
  save();
  write('work/a/events/result.md','evidence');
  const live=readProgram(root);
  assert.deepEqual(live.lanes.map(l=>l.claim),['claimed','claimed']);
  const opts={lane:'a',id:'result',hash:live.unhandled[0].sha256,decision:'checked'};
  assert.throws(()=>acknowledge(root,{...opts,session:old}));
  assert.equal(acknowledge(root,{...opts,session:p.lead}).state,'handled');
  p.lanes[0].handoffFrom='alpha:app:wrong';
  save();
  assert.equal(readProgram(root).invalid.length,1);
  p.lanes[0].handoffFrom=old;
  p.lanes[0].requestSha256='a'.repeat(64);
  save();
  assert.equal(readProgram(root).invalid.length,1);
});
test('incomplete drafts never trigger review, publication binds a complete snapshot', {timeout:4000}, async t=>{
  const {root,p,write}=fixture(t);
  const ready=waitProgram(root);
  const path='work/a/events/.draft-stage-1.md';
  const body='a complete event\n第二段\n';
  const hash=createHash('sha256').update(body).digest('hex');
  const args={lane:'a',session:p.lanes[0].owner,id:'stage-1',hash};
  write(path,'a complete event\n');
  assert.throws(()=>emitEvent(root,args));
  assert.deepEqual(readProgram(root).unhandled,[]);
  write(path,body);
  assert.throws(()=>emitEvent(root,{...args,session:p.lanes[1].owner}));
  assert.equal(emitEvent(root,args).sha256,hash);
  write(path,'new draft');
  assert.equal((await ready).unhandled[0].sha256,hash);
  assert.throws(()=>emitEvent(root,args));
  assert.throws(()=>emitEvent(root,{...args,id:'STAGE-1'}));
  assert.equal(acknowledge(root,{...args,session:p.lead,decision:'verified'}).state,'handled');
  assert.throws(()=>emitEvent(root,args));
  assert.deepEqual(readProgram(root).unhandled,[]);
});
test('event drafts require a live owner, valid ID, regular file and nonblank UTF-8',t=>{
  const {root,p,write,save}=fixture(t);
  const path='work/a/events/.draft-item.md';
  const args={lane:'a',id:'item',session:p.lanes[0].owner};
  function reject(data,overrides={}) {
    write(path,data);
    assert.throws(()=>emitEvent(root,{...args,hash:createHash('sha256').update(data).digest('hex'),...overrides}));
  }
  reject('   ');
  reject(Buffer.from([0xff]));
  reject('text',{id:'../item'});
  p.status='paused';save();reject('text');
  p.status='active';save();
  unlinkSync(join(root,path));
  symlinkSync(join(root,'policy.md'),join(root,path));
  assert.throws(()=>emitEvent(root,{...args,hash:createHash('sha256').update('project limits').digest('hex')}));
  assert.deepEqual(readProgram(root).unhandled,[]);
});
test('scoped recovery metadata, durable state survives first reviewed handoff',t=>{
  const {root,write,p}=fixture(t);
  write('work/a/current.md','private details');
  const owner=p.lanes[0].owner;
  assert.equal(programHints(root,owner).lanes.length,1);
  assert.equal(programHints(root,'beta:cli:a'),undefined);
  write('result.md','verified evidence');
  const reply=exchange(root,'return',{id:'a',session:owner,result:'result.md'});
  exchange(root,'review',{id:'a',session:p.lead,decision:'accept',sha:reply.result.sha256});
  const r=readProgram(root);
  assert.equal(r.status,'active');assert.equal(r.lanes[0].claim,'reviewed');
  assert.equal(r.lanes[1].claim,'claimed');
  assert.ok(!JSON.stringify(r).includes('private details'));
});
test('offline recovery, same event id in two lanes, hash mismatch, changed event and orphan',async t=>{
  const {root,write,p}=fixture(t);
  const path='work/a/events/progress.md';
  write(path,'first');write('work/b/events/progress.md','second');
  const result=await waitProgram(root);
  assert.equal(result.unhandled.length,2);
  const o={session:p.lead,lane:'a',id:'progress',hash:result.unhandled[0].sha256,decision:'proceed'};
  for (const bad of [{session:p.lanes[0].owner},{hash:'0'.repeat(64)},{decision:' '}])
    assert.throws(()=>acknowledge(root,{...o,...bad}));
  assert.equal(acknowledge(root,o).state,'handled');
  assert.throws(()=>acknowledge(root,o));
  assert.deepEqual((await waitProgram(root)).unhandled.map(e=>e.lane),['b']);
  write(path,'rewritten');assert.equal(readProgram(root).unhandled[0].state,'conflict');
  unlinkSync(join(root,path));assert.equal(readProgram(root).unhandled[0].state,'conflict');
});
test('file publication wakes attached wait without polling, including after checkout',async t=>{
  const {root,write}=fixture(t);
  rmSync(join(root,'work/a/events'),{recursive:true});
  const running=waitProgram(root,{signal:AbortSignal.timeout(3000)});
  mkdirSync(join(root,'work/a/events'));
  write('work/a/events/.tmp','milestone');
  renameSync(join(root,'work/a/events/.tmp'),join(root,'work/a/events/done.md'));
  assert.equal((await running).unhandled[0].id,'done');
});
test('pause survives restart and does not consume events',async t=>{
  const {root,write,p,save}=fixture(t);
  const running=waitProgram(root,{signal:AbortSignal.timeout(3000)});
  p.status='paused';save();
  assert.equal((await running).status,'paused');
  write('work/b/events/pause.md','kept');
  p.status='active';save();
  assert.equal((await waitProgram(root)).unhandled.length,1);
});
test('different project, invalid chain, altered brief and symlink do not imply work',t=>{
  const {root,write,p,save}=fixture(t);
  assert.equal(readProgram(join(root,'work')),null);
  write('a.md','changed');
  symlinkSync(join(root,'b.md'),join(root,'work/b/current.md'));
  assert.deepEqual(readProgram(root).invalid,['a','b']);
  unlinkSync(join(root,'work/b/current.md'));write('a.md','brief a');
  p.lanes[0].requestSha256='0'.repeat(64);
  save();assert.deepEqual(readProgram(root).invalid,['a']);
  p.lanes[0].dir='../other';save();assert.throws(()=>readProgram(root));
});
test('new progress changes workbench revision without returning or leaking its content',t=>{
  const {root,write}=fixture(t);
  const load=()=>displaySnapshot({project:{root},warnings:[],sessions:[],tasks:[],runs:[],deliveries:[],counts:{}});
  const before=load();
  write('work/b/current.md','do not publish this');
  const after=load();
  assert.notEqual(before.revision,after.revision);
  assert.ok(!JSON.stringify(after).includes('do not publish this'));
  assert.equal(after.program.lanes[1].current.path,'work/b/current.md');
  assert.equal(after.program.lanes[1].claim,'claimed');
  const hash=after.program.lanes[1].current.sha256;
  assert.equal(readProgress(root,'b',hash),'do not publish this');
  assert.throws(()=>readProgress(root,'a',hash));
  write('work/b/current.md','new progress');
  assert.throws(()=>readProgress(root,'b',hash));
});
test('actual late publication after idle wait wakes one observer',async t=>{
  const {root,write}=fixture(t);
  const obs=waitProgram(root,{signal:AbortSignal.timeout(4000)});
  await new Promise(resolve=>setTimeout(resolve,180));
  write('work/b/events/.atomic','notice');
  renameSync(join(root,'work/b/events/.atomic'),join(root,'work/b/events/later.md'));
  assert.equal((await obs).unhandled[0].id,'later');
});
test('preserve mixed-case event identity and reject case collisions across folders',t=>{
  const {root,write,p}=fixture(t);
  write('work/a/events/build-GPU.md','snapshot');
  const event=readProgram(root).unhandled[0];
  assert.equal(event.state,'pending');
  const opts={session:p.lead,lane:'a',id:event.id,hash:event.sha256,decision:'checked'};
  assert.throws(()=>acknowledge(root,{...opts,id:'build-gpu'}));
  assert.equal(acknowledge(root,opts).state,'handled');
  unlinkSync(join(root,'work/a/receipts/build-GPU.md'));
  write('work/a/receipts/build-gpu.md',event.sha256+'\nchecked');
  assert.deepEqual(readProgram(root).unhandled.map(e=>e.state),['conflict','conflict']);
  assert.throws(()=>acknowledge(root,opts));
});
test('quotaBalancing defaults to disabled and only activates when explicitly opted in',t=>{
  const {root,p,save}=fixture(t);
  const off={enabled:false,reserveFloorPct:null,strategy:null,heavyOwner:null,note:null};
  assert.deepEqual(readProgram(root).quotaBalancing,off);
  assert.deepEqual(programHints(root,p.lead).quotaBalancing,off);
  assert.deepEqual(displaySnapshot({project:{root},warnings:[],sessions:[],tasks:[],runs:[],deliveries:[],counts:{}}).program.quotaBalancing,off);
  p.quotaBalancing={enabled:false,reserveFloorPct:10,strategy:'balance',heavyOwner:'codex:app:worker'};
  save();
  assert.deepEqual(readProgram(root).quotaBalancing,off);
  p.quotaBalancing={enabled:'true',reserveFloorPct:10};
  save();
  assert.deepEqual(readProgram(root).quotaBalancing,off);
  p.quotaBalancing={enabled:true,reserveFloorPct:10,strategy:'cross-harness-balance',heavyOwner:'codex:app:worker',note:'shift heavy work'};
  save();
  assert.deepEqual(readProgram(root).quotaBalancing,{
    enabled:true,reserveFloorPct:10,strategy:'cross-harness-balance',heavyOwner:'codex:app:worker',note:'shift heavy work',
  });
  p.quotaBalancing={enabled:true,reserveFloorPct:120,strategy:'  ',heavyOwner:'not-an-endpoint',note:''};
  save();
  assert.deepEqual(readProgram(root).quotaBalancing,{
    enabled:true,reserveFloorPct:null,strategy:null,heavyOwner:null,note:null,
  });
});
