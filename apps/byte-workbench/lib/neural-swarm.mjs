// No inferred workers or links from file counts. Board, transport and document evidence stay separate.
import { basename } from 'node:path';
import { demoSnapshot } from './demo.mjs';
import { displaySnapshot } from './workboard.mjs';
import { projectSnapshot } from './projection.mjs';

const colors = ['#a78bfa','#60a5fa','#34d399','#38bdf8','#fbbf24','#f472b6'];
const phases = {prepared:'已备妥', claimed:'已接手', returned:'已交回', accept:'已认可', revise:'需修订'};
const actions = {todo:'待办',in_progress:'登记进行中',review:'登记待核验',blocked:'登记受阻',done:'登记完成'};
export function buildDemoNeuralSwarm(step=0) {
  return buildNeuralSwarm(null,demoSnapshot(step));
}
export function buildNeuralSwarm(root, s=displaySnapshot(projectSnapshot({root,name:basename(root)}, {enabled:false, sessions:()=>({sessions:[],warnings:[]})}))) {
  const clusters=[], trees={}, timeline=[], routes=new Map(), refs=new Map(), desks=new Map();
  const tasks=s.tasks||[], board=s.board||{}, docs=s.handoffs||[];
  function desk(key,title,sub) {
    if (desks.has(key)) return desks.get(key);
    const id='c'+clusters.length;
    const c={key,id,title,sub,en:sub,count:0,metricLabel:'关联记录',state:'waiting',color:colors[clusters.length%colors.length]};
    clusters.push(c); desks.set(key,c); trees[id]=[];
    return c;
  }
  function add(c,title,subtitle,ts,flow='',children=[],state='waiting') {
    if(!c) return;
    const id=c.id+'-'+(++c.count);
    if(state==='stalled' || c.state==='waiting') c.state=state;
    trees[c.id].push({id,title,subtitle,color:c.color,outCount:Number(flow==='out'),inCount:Number(flow==='in'),
      children:children.map((v,i)=>({...v,id:id+'-'+i,color:c.color}))});
    if(ts && flow!=='out') timeline.push({ts,clusterId:c.id,label:title+' · '+subtitle,color:c.color});
  }
  function link(a,b,returned) {
    if(!a || !b || a===b) return;
    const key=[a.id,b.id].sort().join('-');
    const route=routes.get(key)||{from:a.id,to:b.id,weight:0,type:'oneway'};
    if(returned || route.from!==a.id) route.type='mutual';
    route.weight++; routes.set(key,route);
  }
  function person(p) {
    const key=p.harness+':'+p.nativeId;
    const c=desk('desk:'+key,p.title||p.harness+' · '+p.nativeId.slice(0,8),p.harness+' · 登记');
    refs.set(key,c);
    return c;
  }
  for (const v of s.sessions||[]) refs.set(v.id,person(v));
  for (const v of board.displaySessions||[]) person(v);
  const agents=new Map((board.agents||[]).filter(v=>v.session).map(v=>[v.id,v.session]));
  for(const item of board.items||[]) {
    const participants=[...(item.participants||[]),agents.get(item.agentId)].filter(Boolean);
    for(const c of new Set(participants.map(p=>refs.get(p.harness+':'+p.nativeId)))) {
      add(c,item.title||item.id,'计划 · '+(actions[item.status]||item.status),item.updatedAt);
    }
  }
  for (const t of tasks) {
    const a=refs.get(t.source), b=refs.get(t.target);
    const back=['result_reported','verified','main_continued'].includes(t.state);
    link(a,b,back);
    const label='Bridge · '+(t.label||t.state);
    add(a,t.goal||t.id,label,t.updatedAt,'out');
    add(b,t.goal||t.id,label,t.updatedAt,'in',[],t.state==='running'?'working':
      ['failed','needs_input','cancel_requested'].includes(t.state)?'stalled':'waiting');
  }
  // Document participants have a surface, unlike unqualified workboard registrations.
  // Show their roles in the record, without promoting them to registered sessions.
  function endpoint(key) {
    const [harness,surface,id]=key.split(':');
    const display=refs.get(harness+':'+id);
    return desk('doc:'+key,harness+' · '+id.slice(0,8),surface+' · 文档记录'+(display?' · '+display.title:''));
  }
  for (const r of docs) {
    if(r.state==='invalid') continue;
    const a=endpoint(r.from),b=endpoint(r.to);
    if (r.claimedAt) link(a,b,!!r.result);
    const artifacts=['brief','result'].filter(k=>r[k]).map(k=>({
      title:(k==='brief'?'交接单':'交付物')+' · '+r[k].path, subtitle:'SHA-256 · '+r[k].sha256.slice(0,12),
      document:{delivery:r.id,kind:k,sha:r[k].sha256}
    }));
    const description='文档 · '+phases[r.decision||r.state]+' · '+r.id;
    add(a,r.task,description,null,'out',artifacts);
    add(b,r.task,description,null,'in',artifacts);
    for(const [ts,c,label] of [[r.createdAt,a,'备妥'],[r.claimedAt,b,'接手'],[r.returnedAt,b,'交回'],[r.reviewedAt,a,phases[r.decision]]])
      if(ts) timeline.push({ts,clusterId:c.id,label:r.id+' · '+label,color:c.color});
  }
  timeline.sort((a,b)=>Date.parse(a.ts)-Date.parse(b.ts));
  const links=[...routes.values()];
  const invalid=docs.filter(r=>r.state==='invalid').length;
  const status=s.workflow?.status||'unknown';
  const metrics={totalNodes:clusters.length,totalLinks:links.length,mutualLinks:links.filter(l=>l.type==='mutual').length,
    verifiedCount:tasks.filter(t=>['verified','main_continued'].includes(t.state)).length,
    runningCount:tasks.filter(t=>t.state==='running').length,
    pendingCount:tasks.filter(t=>t.state==='result_reported').length,
    stalledCount:tasks.filter(t=>['failed','needs_input','cancel_requested'].includes(t.state)).length+invalid,
    documents:docs.length, returned:docs.filter(r=>r.state==='returned').length};
  return {mode:s.demo?'demo':'live', core:{title:s.project.name,status,
    subtitle:s.demo?'模拟项目':'工作流 · '+({unknown:'无状态',complete:'已结束',completed:'已结束',paused:'已暂停',active:'进行中'}[status]||status)},
    clusters,trees,links,metrics,timeline,stallDiagnosis:{stalled:!!metrics.stalledCount,
      reason:metrics.stalledCount?metrics.stalledCount+' 项异常':docs.length+' 项文档交接 · '+metrics.returned+' 待审阅'}};
}
