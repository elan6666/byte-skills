// Render references only. Bodies are fetched on explicit demand and treated as text.
const el=(tag,cls,text)=>{
  const n=document.createElement(tag);
  n.className=cls;
  if(text!=null) n.textContent=text;
  return n;
};
const steps=[['createdAt','已备妥'],['claimedAt','接手'],['returnedAt','交回'],['reviewedAt','审阅']];
const stage=r=>r.decision||r.state;
const labels={prepared:'待接手',claimed:'已接手',returned:'待审阅',revise:'需修订',accept:'交付已验',invalid:'记录异常'};
const next={accept:'本次交付已核验，目标进展以交付物结论为准。',prepared:'通过已授权的原会话发送接手命令。文件本身不会唤醒对方。',claimed:'接收方已登记接手。中断时核对已有进度。',returned:'由发起方对照任务和交付物核验。',revise:'保留原记录，修订时沿同一任务另设交接编号。',invalid:'核对事件文件及其前序摘要。'};
const date=t=>new Date(t).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
const duration=(start,end)=> {
  const seconds=(Date.parse(end)-Date.parse(start))/1000;
  if(seconds<0) return '检查时钟';
  if(seconds<60) return seconds.toFixed(1)+' 秒';
  if(seconds<3600) return Math.floor(seconds/60)+' 分 '+Math.floor(seconds%60)+' 秒';
  return (seconds/3600).toFixed(1)+' 小时';
};
function participant(id){
  const [harness,surface,native]=id.split(':');
  const box=el('span','ho-party');
  box.append(el('b','',harness),el('span','',surface),el('code','',native));
  box.title=id;
  return box;
}
function documentButton(project,r,kind,preview) {
  const ref=r[kind], btn=el('button','ho-file');
  btn.append(el('span','',kind==='result'?'交付物':'交接单'),el('strong','',ref.path),el('code','',ref.sha256.slice(0,12)));
  btn.title='SHA-256 '+ref.sha256;
  btn.onclick=async()=>{
    if(preview.dataset.kind===kind && !preview.hidden) { preview.hidden=true; return; }
    preview.hidden=false;
    preview.dataset.kind=kind;
    const body=el('pre','','核对文件中…');
    preview.replaceChildren(el('code','','SHA-256 '+ref.sha256),body);
    try{
      const params=new URLSearchParams({project,delivery:r.id,kind,sha:ref.sha256});
      const res=await fetch('/api/handoff-document?'+params);
      const data=await res.json();
      body.textContent=res.ok?data.content:data.error;
    }catch{ body.textContent='暂时无法读取，请重试。'; }
  };
  return btn;
}
function item(project,r){
  const card=el('article','ho-card');
  card.dataset.state=stage(r);
  const head=el('div','ho-head');
  head.append(el('strong','',r.task||r.id),el('code','',r.id),el('span','ho-state',labels[stage(r)]));
  card.append(head);
  if(r.from){
    const path=el('div','ho-route');
    path.append(participant(r.from),el('span','ho-arrow','→'),participant(r.to));
    const rail=el('ol','ho-rail');
    let last;
    for(const [at,title] of steps) {
      const step=el('li',r[at]?'reached':'');
      step.append(el('span','',title),el('time','',r[at]?date(r[at]):'—'));
      if(last && r[at]) step.append(el('small','','+'+duration(last,r[at])));
      last=r[at];
      rail.append(step);
    }
    const files=el('div','ho-files'), preview=el('div','ho-preview');
    preview.hidden=true;
    for (const kind of ['brief','result']) if(r[kind]) files.append(documentButton(project,r,kind,preview));
    card.append(path,rail,files,preview);
  }
  if(next[stage(r)]) card.append(el('p','ho-next',next[stage(r)]));
  for(const [text,caption] of [[r.pickupNote,'复制短交接'],[r.pickup,'复制接手命令']]){
    if(!text)continue;
    const copy=el('button','wb-action',caption);
    copy.onclick=async()=>{
      try {await navigator.clipboard.writeText(text);copy.textContent='已复制，尚未发送';}
      catch {copy.replaceWith(el('pre','ho-copy',text));}
    };
    card.append(copy);
  }
  return card;
}
export function handoffView(root) {
  let project, filter='all', limit=10;
  return s=>{
    if(s.project.id!==project){project=s.project.id;filter='all';limit=10;}
    const rows=s.handoffs||[];
    const draw=()=>{
      const bar=el('div','ho-filters');
      const groups=[['all','全部',()=>true],['open','待接手 / 处理中',r=>['prepared','claimed'].includes(stage(r))],
        ['review','待审阅',r=>stage(r)==='returned'],['exception','需处理',r=>['invalid','revise'].includes(stage(r))],
        ['done','交付已验',r=>stage(r)==='accept']];
      for (const [id,title,test] of groups) {
        const btn=el('button','',title+'  '+rows.filter(test).length);
        btn.setAttribute('aria-pressed',String(filter===id));
        btn.onclick=()=>{filter=id;limit=10;draw();};
        bar.append(btn);
      }
      const lead=el('div','ho-intro');
      lead.append(el('h2','','文档交接'),el('p','','仅显示本项目的协作记录。接手由参与方登记，文档指纹在打开时核对。'));
      const selected=rows.filter(groups.find(g=>g[0]===filter)[2]);
      root.replaceChildren(lead,bar,...selected.slice(0,limit).map(r=>item(project,r)));
      if(!selected.length) root.append(el('p','wb-empty',rows.length?'当前分类没有记录。':'暂无交接记录。可用 Byte Do 的 handoff.mjs prepare 登记任务文档。'));
      if(selected.length>limit){
        const more=el('button','wb-action','显示更多');
        more.onclick=()=>{limit+=10;draw();};root.append(more);
      }
    };
    draw();
  };
}

export { documentButton, labels, steps, stage, next, date, duration };
