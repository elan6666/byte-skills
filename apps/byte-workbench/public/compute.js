const make=(tag,cls,value)=>{
  const n=document.createElement(tag);
  if (cls) n.className=cls;
  if (value!=null) n.textContent=value;
  return n;
};
const time = at => new Date(at).toLocaleTimeString('zh-CN',{hour12:false});
const units = n => (n/1024).toFixed(1);

function sampleTitle(label,sample,extra=''){
  const fresh=sample?.state==='ok';
  const line=make('div','power-source');
  line.dataset.state=sample?.state||'unknown';
  line.append(
    make('b','',label),
    make('small','',[extra, sample?.at ? (fresh?'采样 ':'上次读数 · ')+time(sample.at):'暂不可读'].filter(Boolean).join(' · '))
  );
  return line;
}

function card(data, refresh) {
  const top=make('div','px-top');
  const update=make('button','px-link','↻ 刷新算力');
  update.type='button';
  update.onclick=refresh;
  top.append(make('i','power-chip'),make('h3','','实时算力监控（服务器 + Colab）'),update);

  const body=make('div','power-body');
  const cols=make('div','power-cols');

  if(data.gpu){
    const srv=make('div','power-pane');
    const detail=data.serverDetail?.value;
    const sysExtra=detail && detail.load1!=null && detail.memAvailGiB!=null
      ? `CPU负载 ${detail.load1.toFixed(1)} · 可用内存 ${detail.memAvailGiB}/${detail.memTotalGiB} GiB`
      : '';
    srv.append(sampleTitle('研究服务器 · 2×RTX 5090', data.gpu, sysExtra));
    for (const gpu of data.gpu.value||[]){
      const name=gpu.name.replace(/^NVIDIA (GeForce )?/,'');
      const procs=detail?.gpuProcs?.[gpu.index]||[];
      const tempInfo=detail?.temps?.[gpu.index];
      const row=make('div','power-gpu'+(gpu.load>0||procs.length?' is-busy':' is-idle'));
      const head=make('div','power-gpu-head');
      const badgeText=procs.length
        ? procs.map(p=>`${p.label}${p.etime?' ('+p.etime+')':''}`).join(' + ')
        : gpu.index===1 ? '空闲（永留给同事）' : '空闲可用';
      head.append(
        make('b','',`${name} · GPU ${gpu.index}`),
        make('span','power-owner'+(procs.length?' is-busy':''), badgeText),
      );
      const metrics=make('div','power-gpu-metrics');
      const fill=make('meter','');
      fill.min=0;fill.max=gpu.totalMiB;fill.value=gpu.usedMiB;
      fill.setAttribute('aria-label','GPU '+gpu.index+' 显存用量，单位 MiB');
      const tempStr=tempInfo?.tempC!=null?` · ${tempInfo.tempC}°C`:'';
      const powerStr=tempInfo?.powerW!=null?` · ${tempInfo.powerW}W`:'';
      metrics.append(
        make('b','load','负载 '+gpu.load+'%'),
        make('small','memory',(gpu.usedMiB>0 && gpu.usedMiB<52?'<0.1':units(gpu.usedMiB))+' / '+units(gpu.totalMiB)+' GiB'+tempStr+powerStr),
        fill
      );
      row.title='显存 '+gpu.usedMiB+' / '+gpu.totalMiB+' MiB';
      row.append(head,metrics);
      srv.append(row);
    }
    const cpuOnly=(detail?.cpuTasks||[]).filter(t=>!Object.values(detail?.gpuProcs||{}).flat().some(g=>g.pid===t.pid));
    if (cpuOnly.length) {
      const cpuBox=make('div','power-cpu-row');
      cpuBox.append(make('span','power-cpu-label','纯 CPU 活跃'));
      for (const t of cpuOnly) {
        cpuBox.append(make('span','power-cpu-pill',`${t.label} · ${t.cpu}% CPU · ${t.etime}`));
      }
      srv.append(cpuBox);
    }
    cols.append(srv);
  }

  if(data.colab){
    const col=make('div','power-pane');
    col.append(sampleTitle('Google Colab AI Ultra', data.colab));
    const x=data.colab.value;
    if(x){
      const row=make('div','power-colab');
      row.append(
        make('b','',x.active+' 个活跃实例'),
        make('span','',x.rate.toFixed(2)+' CU/h'),
        make('b','balance',x.balance.toFixed(2)+' CU 可用')
      );
      col.append(row);
    }
    const sessions=data.colabSessions?.value||[];
    if (sessions.length) {
      const list=make('div','power-colab-list');
      for (const s of sessions) {
        const item=make('div','power-colab-item');
        item.append(
          make('b','',`${s.hardware} (${s.variant})`),
          make('span','',s.shape),
          make('small','',s.id.slice(0,22))
        );
        list.append(item);
      }
      col.append(list);
    } else if (x && x.active===0) {
      col.append(make('div','power-colab-empty','当前无开机实例（已全面放行，随时可多开 A100/H100）'));
    }
    cols.append(col);
  }

  body.append(cols);

  if(data.jobs?.rows?.length || data.jobs?.skipped){
    const statuses={done:'已结束',failed:'失败',stopped:'已停止',cancelled:'已取消',running:'运行记录',launched:'启动记录',unknown:'未知'};
    const jobs=make('details','power-jobs');
    const rows=data.jobs.rows;
    const n=rows.filter(r=>r.status==='failed').length;
    jobs.append(make('summary','', '历史作业回执 · '+rows.length+' 条'+(n?' · 历史失败 '+n+' 次':'')+(data.jobs.skipped?' · 有记录不可读':'')));
    for(const r of rows.slice(0,12)){
      const line=make('div','power-job');
      line.dataset.state=r.status;
      const name=make('span','',r.label+' · '+r.id);
      name.title=r.id+' · '+new Date(r.at).toLocaleString('zh-CN');
      line.append(name,make('b','',statuses[r.status]),make('small','',time(r.at)));
      jobs.append(line);
    }
    body.append(jobs);
  }
  if(data.failed) body.append(make('small','power-error','连接中断，当前用量未知'));
  return [top,body];
}

// Keep one widget across project snapshots, and never replace an open document
// when a resource sample changes. The server coalesces reads across tabs.
export function computeWidget(){
  const box=make('section','px-power');
  box.hidden=true;
  let current=null,request,timer;
  async function sample(){
    if(!current || document.hidden || !box.isConnected || request) return;
    const id=current;
    const controller=new AbortController();
    request=controller;
    clearTimeout(timer);
    const deadline=setTimeout(()=>controller.abort(),16000);
    box.setAttribute('aria-busy','true');
    const update=box.querySelector('button');
    if(update)update.textContent='读取中…';
    try{
      const res=await fetch('/api/compute?project='+encodeURIComponent(id),{signal:controller.signal,cache:'no-store'});
      if(!res.ok)throw Error();
      const data=await res.json();
      if(request!==controller)return;
      const opened=box.querySelector('.power-jobs')?.open;
      box.hidden=!data.enabled;
      box.replaceChildren(...(data.enabled?card(data,sample):[]));
      if(opened && box.querySelector('.power-jobs'))box.querySelector('.power-jobs').open=true;
      if(!data.enabled)current=null;
    }catch{
      if(request===controller){
        box.hidden=false;
        box.replaceChildren(...card({failed:true},sample));
      }
    }finally{
      clearTimeout(deadline);
      if(request===controller){
        request=null;
        box.removeAttribute('aria-busy');
        if(current)timer=setTimeout(sample,25000);
      }
    }
  }
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)sample()});
  let chosen;
  return {
    box,
    set(project){
      if(chosen===project)return;
      chosen=current=project;
      request?.abort();
      request=null;
      clearTimeout(timer);
      box.hidden=true;
      box.replaceChildren();
      if(project) sample();
    }
  };
}
