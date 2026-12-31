import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, mkdirSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {readProgram, programHints, emitEvent} from '../skills/byte-do/scripts/program.mjs';

const worker={id:'lab',owner:'codex:app:test',title:'Lab',dir:'lab',
  handoff:'work',requestSha256:'0'.repeat(64),task:{id:'long',summary:'Track details',decision:'decisions.md'}};
const advisor={id:'advisor',owner:'antigravity:app:agent',title:'Advisor',mode:'active_proposal_and_writing'};
function fixture(t,lanes) {
  const path=mkdtempSync(join(tmpdir(),'byte-prog-'));
  t.after(()=>rmSync(path,{recursive:true,force:true}));
  mkdirSync(join(path,'.byte-os','coordination'),{recursive:true});
  writeFileSync(join(path,'.byte-os','program.json'),JSON.stringify({
    version:1,status:'active',objective:'lab',lead:'codex:app:manager',policy:'notes.md',taskPolicy:'one decision per scope',lanes}));
  return path;
}
test('discussion-only advisor cannot sign or hide invalid handoffs, task text grants no claim',t=>{
  const path=fixture(t,[worker,advisor]);
  const p=readProgram(path);
  assert.deepEqual(p.invalid,['lab']);
  assert.deepEqual(p.advisoryLanes,[advisor]);
  assert.equal(p.lanes.length,1);
  assert.equal(programHints(path,worker.owner).lanes[0].task.id,'long');
  assert.throws(()=>emitEvent(path,{lane:'advisor',session:advisor.owner,id:'z',hash:'0'.repeat(64)}));
  writeFileSync(join(path,'.byte-os','coordination','paused.flag'),'');
  assert.equal(readProgram(path).status,'paused');
});
test('incomplete worker, conflicting ID and partially issued advisory handoff still fail',t=>{
  for(const a of [{...advisor,mode:'active'}, {...advisor,id:'lab'}, {...advisor,dir:'some-dir'}]) {
    assert.throws(()=>readProgram(fixture(t,[worker,a])));
  }
});

test('entry reuses scoped guidance before a queue drains, without transferring ownership',t=>{
  const path=fixture(t,[{...worker,task:{...worker.task,report:'work/results.md'}},advisor]);
  for (const session of [worker.owner,advisor.owner,'codex:app:manager'])
    assert.equal(programHints(path,session).taskPolicy,'one decision per scope');
  assert.deepEqual(programHints(path,advisor.owner).lanes,[]);
  assert.equal(programHints(path,'codex:app:manager').lanes[0].task.report,'work/results.md');
  assert.equal(programHints(path,'codex:app:unassigned'),undefined);
});
