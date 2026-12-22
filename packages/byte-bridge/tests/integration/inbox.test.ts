import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { test } from 'node:test';
import { inboxCommand } from '../../src/cli/inbox.js';
import { tempRoot } from '../helpers/fixtures.js';

interface Result {state:string;token:string;delivery:string;external_data:string;reply:string|null}
async function invoke(command:string,body:object):Promise<Result>{
 let output='';
 await inboxCommand([command,'--stdin'],{stdin:JSON.stringify(body),stdout:s=>output+=s,stderr:()=>{},isTTY:false});
 return JSON.parse(output) as Result;
}

test('eight original-session routes deliver and return without cross-talk',async t=>{
 const {root,cleanup}=tempRoot();
 const before=process.env.BYTE_BRIDGE_HOME;
 process.env.BYTE_BRIDGE_HOME=root;
 t.after(()=>{if(before===undefined)delete process.env.BYTE_BRIDGE_HOME;else process.env.BYTE_BRIDGE_HOME=before;cleanup();});
 const peers=await (async()=>{
  const result=[];
  for(const harness of ['dsh','codex','antigravity','zcode']){
   for(const type of ['app','cli']){
    const session=`${harness}:${type}:native-${harness}-${type}`;
    const {token}=await invoke('bind',{session});
    result.push({session,token});
   }
  }
  return result;
 })();
 for(const sender of peers){
  for(const recipient of peers){
   if(sender===recipient)continue;
   const id=randomUUID(),text='Identical request text across all pairs';
   const request={...sender,to:recipient.session,id,text};
   assert.equal((await invoke('post',request)).state,'queued');
   assert.equal((await invoke('post',request)).state,'queued');
   await assert.rejects(invoke('post',{...request,text:'changed'}),/immutable/);
   assert.equal((await invoke('receipt',{...sender,id})).state,'queued');
   const [a,b]=await Promise.all([invoke('wait',{...recipient,id}),invoke('wait',{...recipient,id})]);
   assert.deepEqual([a.state,b.state].sort(),['received','waiting']);
   assert.equal((a.external_data??b.external_data),text);
   assert.equal((await invoke('receipt',{...sender,id})).state,'received');
   await assert.rejects(invoke('reply',{...sender,id,text:'spoofed'}),/Missing receipt/);
   assert.equal((await invoke('reply',{...recipient,id,text:'PONG '+id})).state,'completed');
   assert.equal((await invoke('receipt',{...sender,id})).reply,'PONG '+id);
  }
 }
 const [source,peer]=peers;
 assert.ok(source && peer);
 const old=randomUUID();
 await invoke('post',{...source,to:peer.session,id:old,text:'do not forward after rebind'});
 await invoke('detach',peer);
 const replacement={session:peer.session,token:(await invoke('bind',{session:peer.session})).token};
 assert.equal((await invoke('wait',{...replacement,id:old})).state,'waiting');
 await assert.rejects(invoke('wait',peer),/credentials/);
});
