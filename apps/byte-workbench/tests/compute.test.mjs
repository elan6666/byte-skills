import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,mkdirSync,writeFileSync,chmodSync,rmSync,symlinkSync,realpathSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {parseGPU,parseUsage,readComputeConfig,makeCompute,readRunReceipts} from '../lib/compute.mjs';
const gpu='0, NVIDIA GeForce RTX 5090, 15, 3200, 32607\n1, T4, 0, 1, 15000\n';
const usage='Current balance: 1,003.40 compute units\nUsage rate: 0.00/hr\nActive assignments: 0\n';
function temp(t){
 const root=realpathSync(mkdtempSync(join(tmpdir(),'wb-sample-')));
 t.after(()=>rmSync(root,{recursive:true,force:true}));return root;
}
test('hardware samples are bounded and do not treat parser failure as idle',()=>{
 assert.equal(parseGPU(gpu)[0].usedMiB,3200);
 assert.deepEqual(parseUsage(usage),{balance:1003.4,rate:0,active:0});
 for (const x of ['','secret','1,x,320,0,250',gpu+gpu,'0,x,,2,3','0,x,0,300,10']) assert.throws(()=>parseGPU(x));
 for (const x of ['', '0',usage.replace('0.00','..')])assert.throws(()=>parseUsage(x));
});
test('operator configuration rejects shell-like hosts, symlinks and broad permissions',t=>{
 const root=temp(t),file=join(root,'secret.json');
 const conf=host=>writeFileSync(file,JSON.stringify({project:root,ssh:{host}}),{mode:0o600});
 conf('-oProxyCommand=x');
 assert.throws(()=>readComputeConfig(file));
 conf('dev@myhost.example');
 assert.equal(readComputeConfig(file).project,root);
 symlinkSync(file,join(root,'link'));assert.throws(()=>readComputeConfig(join(root,'link')));
 chmodSync(file,0o644);assert.throws(()=>readComputeConfig(file));
});
test('scoped requests coalesce, degrade per source and never expose command errors',async()=>{
 let calls=0,now=100000;
 const probe=makeCompute({project:'/x',ssh:{host:'example'},colab:'/bin/colab'},async (program,args)=>{
   calls++;
   if(program==='/bin/colab'){assert.deepEqual(args,['usage']);return {stdout:'',stderr:usage}}
   assert.match(args.at(-1),/^nvidia-smi /);
   if(now>100000)throw Error('private ssh diagnostic');
   return {stdout:gpu};
 },()=>now);
 assert.equal((await probe('/y')).enabled,false);assert.equal(calls,0);
 const [a,b]=await Promise.all([probe('/x'),probe('/x')]);assert.deepEqual(a,b);assert.equal(calls,2);
 now+=22000;const c=await probe('/x');
 assert.equal(calls,3);assert.equal(c.gpu.state,'stale');assert.equal(c.colab.state,'ok');
 assert.equal(c.gpu.at,a.gpu.at);assert(!JSON.stringify(c).includes('private'));
 assert.equal((await makeCompute({project:'/x',colab:'/bad'},async()=>{throw Error()})('/x')).colab.state,'unavailable');
});
test('job summaries exclude unrelated folders, symlinks and commands; require terminal success',t=>{
 const root=temp(t);mkdirSync(join(root,'r'));
 const rec={job_id:'run',status:'done',command:'private',finished_at:'2026-01-01T00:00:00Z',exit_code:0};
 writeFileSync(join(root,'r/run.json'),JSON.stringify(rec));
 writeFileSync(join(root,'r/bad.json'),JSON.stringify({...rec,job_id:'bad',exit_code:1}));
 symlinkSync(join(root,'r/run.json'),join(root,'r/link.json'));
 const j=readRunReceipts(root,[{label:'node',folder:'r'},{label:'outside',folder:'..'}]);
 assert.equal(j.skipped,3);assert.equal(j.rows.length,1);assert.equal(j.rows[0].status,'done');
 assert(!JSON.stringify(j).includes('private'));
});
test('new run directories appear after startup and only the authorized prefix is read',t=>{
 const root=temp(t);
 const write=(folder,id)=>{
   const dir=join(root,'runs',folder,'watch');mkdirSync(dir,{recursive:true});
   writeFileSync(join(dir,id+'.json'),JSON.stringify({job_id:id,status:'done',exit_code:0,finished_at:'2026-01-01T00:01:00Z'}));
 };
 write('alpha','a'); write('other','hidden');
 const locations=[{folder:'runs/alpha*/watch',label:'A'},{folder:'runs/alpha/watch',label:'legacy'}];
 assert.deepEqual(readRunReceipts(root,locations).rows.map(r=>r.id),['a']);
 write('alpha2','b');
 symlinkSync(join(root,'runs/other'),join(root,'runs/alpha3'));
 mkdirSync(join(root,'runs/alpha4'));
 symlinkSync(join(root,'runs/other/watch'),join(root,'runs/alpha4/watch'));
 const result=readRunReceipts(root,locations);
 assert.deepEqual(result.rows.map(r=>r.id).sort(),['a','b']);
 assert.equal(result.skipped,1);
 for(const folder of ['../runs/alpha*/watch','runs/**/watch','runs/*/watch','runs/a*/../watch','runs/a*/w*']){
   assert.equal(readRunReceipts(root,[{folder,label:'bad'}]).skipped,1);
 }
});
