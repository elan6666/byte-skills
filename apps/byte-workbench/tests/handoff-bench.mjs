// Local synthetic probe. No native apps, paid calls or project files.
import { spawn } from 'node:child_process';
import { mkdtempSync, writeFileSync, rmSync } from 'node:fs';
import { once } from 'node:events';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { setTimeout as delay } from 'node:timers/promises';
import assert from 'node:assert/strict';
import { exchange, handoffHints } from '../../../skills/byte-do/scripts/handoff.mjs';
import { displaySnapshot } from '../lib/workboard.mjs';
const script=fileURLToPath(new URL('../../../skills/byte-do/scripts/handoff.mjs',import.meta.url));
const root=mkdtempSync(join(tmpdir(),'byte-document-latency-'));
const from='example:app:author',to='runner:cli:check';
const send=(action,opts)=>exchange(root,action,{session:['take','return'].includes(action)?to:from,...opts});
function stats(values){
  const sorted=values.slice().sort((a,b)=>a-b);
  const rank=x=>+sorted[Math.ceil(x*sorted.length)-1].toFixed(2);
  return {n:values.length,median_ms:rank(.5),p95_ms:rank(.95),max_ms:rank(1)};
}
function measure(fn,n=20){
  return stats(Array.from({length:n},()=>{const start=performance.now();fn();return performance.now()-start;}));
}
try{
  writeFileSync(join(root,'brief.md'),'A'.repeat(1024));
  writeFileSync(join(root,'result.md'),'B'.repeat(2048));
  const waits=[];
  for(let i=0;i<100;i++){
    const id='sample-'+i;
    const req=send('prepare',{id,brief:'brief.md',to});
    send('take',{id,sha:req.requestSha256});
    let child,done;
    if(i<20){
      child=spawn(process.execPath,[script,'wait','--session',from,'--seconds','5','--id',id],
        {cwd:root,env:{...process.env,CODEX_THREAD_ID:''},stdio:['ignore','pipe','inherit']});
      done=once(child,'close');
      // Spread publication over the former polling interval, excluding process startup.
      await delay(80+(i*113)%460);
    }
    const before=performance.now();
    const res=send('return',{id,result:'result.md'});
    if(child){
      const data=await once(child.stdout,'data');
      waits.push(performance.now()-before);
      assert.equal(JSON.parse(String(data[0])).result.sha256,res.result.sha256);
      assert.equal((await done)[0],0);
    }
    if(i<92)send('review',{id,sha:res.result.sha256,decision:'accept'});
  }
  const raw={project:{root,name:'fixture'},warnings:[],sessions:[],tasks:[],deliveries:[],runs:[]};
  const snapshot=()=>displaySnapshot(raw);
  const hints=handoffHints(root,from);
  assert.equal(hints.count,8);
  assert.equal(hints.recent.length,5);
  const s=snapshot();
  assert.equal(s.handoffs.length,100);
  console.log(JSON.stringify({wait_for_return:stats(waits),project_snapshot_100:measure(snapshot),
    open_count:hints.count,visible_hints:hints.recent.length,hint_bytes:Buffer.byteLength(JSON.stringify(hints)),
    history_bytes:Buffer.byteLength(JSON.stringify(s.handoffs))},null,2));
}finally{rmSync(root,{recursive:true,force:true});}
