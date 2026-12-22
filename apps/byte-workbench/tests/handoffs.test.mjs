import test from 'node:test';
import assert from 'node:assert/strict';
import { writeFileSync, mkdirSync, mkdtempSync, rmSync, symlinkSync, readFileSync } from 'node:fs';
import { execFile, spawnSync } from 'node:child_process';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { exchange, readHandoffDocument, handoffs } from '../../../skills/byte-do/scripts/handoff.mjs';
import { buildNeuralSwarm } from '../lib/neural-swarm.mjs';
import { displaySnapshot } from '../lib/workboard.mjs';

const id='alpha-01', from='acme:app:a', to='echo:app:b';
const script=fileURLToPath(new URL('../../../skills/byte-do/scripts/handoff.mjs',import.meta.url));
const env={...process.env,CODEX_THREAD_ID:''};
function fixture(t){
  const root=mkdtempSync(join(tmpdir(),"byte-'space $-"));
  t.after(()=>rmSync(root,{force:true,recursive:true}));
  const file=(name,v)=>writeFileSync(join(root,name),v);
  file('question.md','unique brief content');
  file('result.json','{"ok":true}');
  function act(a,o={},session=['take','return'].includes(a)?to:from) {
    return exchange(root,a,{session,id,...o});
  }
  const prep={task:'proofread',to,brief:'question.md'};
  const record=act('prepare',prep);
  const take={sha:record.requestSha256};
  return {root,file,act,record,take,prep};
}
test('exact claim and return only, duplicate does not repeat work, acceptance requires exact result',t=>{
  const {root,file,act,record,take,prep}=fixture(t);
  assert.deepEqual(act('prepare',prep),record);
  assert.throws(()=>act('prepare',{...prep,to:'echo:cli:b'}),/already bound/);
  assert.throws(()=>act('take',take,'echo:cli:b'),/participant/);
  assert.throws(()=>act('take',take,from),/actor/);
  assert.throws(()=>act('take',{sha:'0'.repeat(64)}),/mismatch/);
  assert.throws(()=>act('return',{result:'result.json'}),/previous/);
  assert.equal(act('take',take).briefText,'unique brief content');
  assert.equal(act('take',take).created,false);
  assert.equal(act('take',take).briefText,undefined);
  const reply=act('return',{result:'result.json'});
  assert.equal(act('return',{result:'result.json'}).created,false);
  file('other.md','x');
  assert.throws(()=>act('return',{result:'other.md'}),/Conflicting/);
  const sha=reply.result.sha256;
  assert.throws(()=>act('review',{sha:take.sha,decision:'accept'}),/hash/);
  assert.throws(()=>act('review',{sha,decision:'accept'},to),/actor/);
  assert.equal(act('review',{sha,decision:'revise'}).decision,'revise');
  assert.throws(()=>act('review',{sha,decision:'accept'}),/Conflicting/);
  assert.equal(handoffs(root).length,1);
});
test('reject moved inputs and stale results, unexpected paths and malformed chains',t=>{
  const {root,act,file,take,prep}=fixture(t);
  for(const bad of ['../secret.md','/tmp/a.md','.git/a.md','.env.json','abc.key','../project/file.md']) {
    assert.throws(()=>act('prepare',{...prep,id:'alt',brief:bad}));
  }
  symlinkSync(join(root,'question.md'),join(root,'indirect.md'));
  symlinkSync(root,join(root,'link'));
  for(const bad of ['indirect.md','link/question.md']) assert.throws(()=>act('prepare',{...prep,brief:bad}));
  file('question.md','replaced');
  assert.throws(()=>act('take',take),/changed/);
  file('question.md','unique brief content');
  act('take',take);
  const result=act('return',{result:'result.json'}).result;
  assert.equal(readHandoffDocument(root,id,'result',result.sha256),'{"ok":true}');
  assert.throws(()=>readHandoffDocument(root,id,'result','f'.repeat(64)),/Stale/);
  file('result.json','oops');
  assert.throws(()=>act('review',{sha:result.sha256,decision:'accept'}),/changed/);
  assert.throws(()=>readHandoffDocument(root,id,'result',result.sha256),/changed/);
  const path=join('.byte-os/handoffs',id,'claimed.json');
  file(path,readFileSync(join(root,path),'utf8')+' ');
  assert.deepEqual(handoffs(root),[{id,state:'invalid'}]);
});
test('concurrent processes take once, bounded wait resumes and Codex actor guard fails closed',async t=>{
  const {root,take,record}=fixture(t);
  const options={cwd:root,env};
  const run=(...args)=>promisify(execFile)(process.execPath,[script,...args,'--id',id],options);
  const awaited=run('wait','--until','claimed','--seconds','4','--session',from);
  const calls=await Promise.all(Array.from({length:8},()=>run('take','--session',to,'--sha',take.sha)));
  assert.equal(calls.filter(r=>JSON.parse(r.stdout).created).length,1);
  assert.equal(JSON.parse((await awaited).stdout).state,'claimed');
  assert.match(record.pickup,/--project/);
  const wait=spawnSync(process.execPath,[script,'wait','--session',from,'--id','still-missing','--seconds','0'],options);
  assert.equal(wait.status,3);
  assert.equal(JSON.parse(wait.stdout).state,'absent');
  const wrong=spawnSync(process.execPath,[script,'status','--id',id,'--session',from],{...options,env:{...env,CODEX_THREAD_ID:'other'}});
  assert.match(String(wrong.stderr),/Different native/);
});
test('workbench projects only metadata, shows actual endpoints, preserves terminal state and separates task verification',t=>{
  const {root,act,take}=fixture(t);
  const make=()=>displaySnapshot({project:{name:'Copy desk',root},workflow:{status:'complete'},warnings:[],sessions:[],tasks:[],deliveries:[],runs:[]});
  const before=make();
  assert.ok(!JSON.stringify(before).includes('unique brief content'));
  assert.equal(buildNeuralSwarm(root,before).links.length,0);
  act('take',take);
  const ready=make();
  assert.notEqual(ready.revision,before.revision);
  assert.equal(buildNeuralSwarm(root,ready).links[0].type,'oneway');
  const sha=act('return',{result:'result.json'}).result.sha256;
  assert.equal(buildNeuralSwarm(root,make()).metrics.returned,1);
  act('review',{sha,decision:'accept'});
  const s=make(), graph=buildNeuralSwarm(root,s);
  assert.equal(s.sessions.length,0);
  assert.equal(graph.core.status,'complete');
  assert.equal(graph.links[0].type,'mutual');
  assert.equal(graph.metrics.verifiedCount,0);
  assert.equal(graph.metrics.returned,0);
  assert.equal(graph.clusters.length,2);
});
test('activation hints are scoped to the native endpoint, render no body and clear after review',t=>{
  const {root,act,take}=fixture(t);
  const activate=(session,surface)=>{
    const v=spawnSync(process.execPath,[join(script,'..','activate.mjs'),'--session',session,'--surface',surface],{cwd:root,env,encoding:'utf8'});
    assert.equal(v.status,0,v.stderr);
    assert.ok(!v.stdout.includes('unique brief content'));
    return JSON.parse(v.stdout).handoffs;
  };
  assert.equal(activate('claude:b','cli').count,0);
  const req=act('prepare',{id:'other',task:'peer',to:'claude:app:b',brief:'question.md'});
  assert.equal(activate('claude:b','cli').count,0);
  assert.equal(activate('claude:b','app').recent[0].requestSha256,req.requestSha256);
  act('take',take);
  const result=act('return',{result:'result.json'}).result;
  assert.equal(act('inspect',{only:'result'}).briefText,undefined);
  assert.equal(act('inspect',{only:'brief'}).resultText,undefined);
  act('review',{decision:'accept',sha:result.sha256});
  assert.equal(act('list').filter(r=>r.state==='reviewed').length,1);
});
test('missing claim cannot resurrect a completed delivery',t=>{
  const {root,act,take}=fixture(t);
  act('take',take);
  act('return',{result:'result.json'});
  rmSync(join(root,'.byte-os/handoffs',id,'claimed.json'));
  assert.throws(()=>act('take',take),/Incomplete/);
  assert.equal(handoffs(root)[0].state,'invalid');
});
test('pasted pickup command handles spaces, quotes and shell metacharacters in root paths',t=>{
  const {root,record}=fixture(t);
  const fakeHome=join(root,'test home');
  const target=join(fakeHome,'.agents/skills/byte-do/scripts');
  mkdirSync(target,{recursive:true});
  symlinkSync(script,join(target,'handoff.mjs'));
  const run=spawnSync('/bin/sh',['-c',record.pickup],{env:{...env,HOME:fakeHome},encoding:'utf8'});
  assert.equal(run.status,0,run.stderr);
  assert.equal(JSON.parse(run.stdout).briefText,'unique brief content');
});
test('text pickup is path-free, digest-bound, not shell code and never replaces identity checks',t=>{
  const {record,act,take}=fixture(t);
  assert.ok(record.pickupNote.includes(id+' sha256 '+take.sha));
  assert.match(record.pickupNote,/^[a-zA-Z0-9 _.,-]+$/);
  for(const raw of [from,to,'question.md','proofread','unique brief content'])assert.ok(!record.pickupNote.includes(raw));
  assert.throws(()=>act('take',take,'echo:cli:b'));
  assert.throws(()=>act('take',{sha:take.sha.slice(1)}));
  assert.equal(act('take',take).created,true);
  assert.equal(act('take',take).created,false);
});
