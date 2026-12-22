// Optional, operator-owned config. Nothing in a checkout can select a host,
// executable, key, command, session or account. Project IDs only scope visibility.
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { lstatSync, readFileSync, realpathSync, readdirSync } from 'node:fs';
import { isAbsolute, resolve, join } from 'node:path';
import { inside } from './files.mjs';
const runFile = promisify(execFile);

export function readComputeConfig(file) {
  if (!file) return null;
  const stat = lstatSync(file);
  if (!stat.isFile() || stat.size > 8192 || (stat.mode & 0o077) ||
      (process.getuid && stat.uid !== process.getuid())) throw Error('算力配置需为本人私有的常规文件');
  const c = JSON.parse(readFileSync(file,'utf8'));
  if (!isAbsolute(c.project) || (!c.ssh && !c.colab)) throw Error('未设置算力来源或项目');
  if (c.ssh) {
    if (!/^(?:[a-zA-Z0-9_][\w.-]*@)?[a-zA-Z0-9][\w.-]{0,252}$/.test(c.ssh.host) ||
        [c.ssh.key,c.ssh.socket].some(p => p != null && !isAbsolute(p))) throw Error('主机或密钥路径无效');
  }
  if (c.colab && !isAbsolute(c.colab)) throw Error('请指定 Colab CLI 绝对路径');
  if(c.receipts && (!Array.isArray(c.receipts)||c.receipts.length>12||
    c.receipts.some(x=>!x || !validLocation(x.folder) || typeof x.label!=='string'||!x.label||x.label.length>32)))
    throw Error('无效的作业回执目录');
  return { ...c, project: realpathSync(c.project) };
}

export function parseGPU(s) {
  const ids = new Set();
  const list = s.trim().split(/\r?\n/).map(line => {
    const fields = line.split(',').map(x=>x.trim());
    const [index,name,load,used,total] = fields;
    if (fields.length !== 5 || !/^[\w .()+/-]{1,80}$/.test(name) ||
        ![index,load,used,total].every(v=>/^\d{1,9}$/.test(v)) ||
        ids.has(+index) || +load>100 || +total<1 || +used>+total) throw Error('invalid GPU metrics');
    ids.add(+index);
    return {index:+index,name,load:+load,usedMiB:+used,totalMiB:+total};
  });
  if(list.length>64) throw Error('invalid device count');
  return list;
}

export function parseUsage(s) {
  const [balance,rate,active] = [
    /^Current balance:\s*([\d,.]+) compute units\s*$/mi,
    /^Usage rate:\s*([\d,.]+)\s*\/hr\s*$/mi,
    /^Active assignments:\s*(\d+)\s*$/mi,
  ].map(p=>{
    const v=s.match(p)?.[1];
    if (!v || !/^\d+(,\d{3})*(\.\d+)?$/.test(v)) throw Error('missing usage');
    return Number(v.replaceAll(',',''));
  });
  if (![balance,rate,active].every(Number.isFinite)) throw Error('invalid usage');
  return {balance,rate,active};
}

// A single prefix wildcard matches new batch directories under one trusted
// parent. Never ask the shell to expand a pattern or follow symlinks.
function validLocation(folder) {
  if (typeof folder !== 'string' || !folder || isAbsolute(folder)) return false;
  const parts = folder.split('/');
  return !parts.some(x=>!x || x==='..' || x==='.') &&
    (!folder.includes('*') || (parts.length>=2 && folder.indexOf('*')===folder.lastIndexOf('*')
    && /^[A-Za-z0-9][A-Za-z0-9_-]*[*]$/.test(parts.at(-2))));
}
function expand(root, folder) {
  if (!validLocation(folder)) throw Error();
  if (!folder.includes('*')) return [resolve(root,folder)];
  const parts = folder.split('/'), leaf=parts.pop(), prefix=parts.pop().slice(0,-1);
  const parent=resolve(root,...parts);
  if ((parent!==root && !inside(root,parent)) || realpathSync(parent)!==parent) throw Error();
  const list=[];
  for (const entry of readdirSync(parent,{withFileTypes:true})) {
    if(!entry.isDirectory() || !entry.name.startsWith(prefix)) continue;
    const dir=join(parent,entry.name,leaf);
    try { list.push({dir,time:lstatSync(dir).mtimeMs}); }
    catch (error) { if(error.code!=='ENOENT') throw error; }
  }
  return list.sort((a,b)=>b.time-a.time).slice(0,48).map(x=>x.dir);
}

// Only expose a bounded subset of receipt metadata. No job commands, hosts,
// output paths, credentials or arbitrary log text leave the process.
export function readRunReceipts(root,locations=[]) {
  const rows=[];
  let skipped=0;
  const dirs=new Map();
  for (const {label,folder} of locations) {
    try {
      for(const dir of expand(root,folder)) if(!dirs.has(dir))dirs.set(dir,label);
    } catch { skipped++; }
  }
  for(const [dir,label] of dirs) {
    try {
      if(!inside(root,dir)||realpathSync(dir)!==dir)throw Error();
      const names=readdirSync(dir).filter(s=>/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}\.json$/.test(s));
      if(names.length>150)throw Error();
      for(const name of names) try {
        const path=join(dir,name), stat=lstatSync(path);
        if(!stat.isFile()||stat.size>32768||stat.nlink!==1)throw Error();
        const r=JSON.parse(readFileSync(path,'utf8'));
        if (typeof r.job_id!=='string'||r.job_id+'.json'!==name||
            !['running','launched','done','failed','stopped','unknown','cancelled'].includes(r.status))throw Error();
        const end=['done','failed','stopped','cancelled'].includes(r.status);
        const at=Date.parse(end?r.finished_at:r.launched_at);
        if(!Number.isFinite(at)||(r.status==='done'&&r.exit_code!==0))throw Error();
        rows.push({label,id:r.job_id,status:r.status,at:new Date(at).toISOString(),
          gpu:/^\d{1,3}$/.test(String(r.gpu))?Number(r.gpu):null});
      } catch {skipped++}
    }catch{skipped++}
  }
  return {rows:rows.sort((a,b)=>b.at.localeCompare(a.at)),skipped};
}

const query = 'nvidia-smi --query-gpu=index,name,utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits';
const detailQuery = 'nvidia-smi --query-gpu=index,gpu_uuid,temperature.gpu,power.draw --format=csv,noheader,nounits; echo "---PROCS---"; nvidia-smi --query-compute-apps=gpu_uuid,pid,used_memory --format=csv,noheader,nounits; echo "---PS---"; ps -eo pid,user,pcpu,etime,args --no-headers | grep -E "ag4[0-9]|t3_v|t33[0-9]|python" | grep -v grep | head -n 12; echo "---SYS---"; cat /proc/loadavg; free -m | awk "NR==2{print \\$2,\\$3,\\$7}"';

function inferJobLabel(cmd) {
  const s = String(cmd || '');
  if (/ag43_/i.test(s)) return '课题 1 · AG-43';
  if (/ag42_/i.test(s)) return '课题 1 · AG-42';
  if (/ag41_/i.test(s)) return '课题 1 · AG-41';
  if (/t3_v18|t331/i.test(s)) return '课题 3 · T3-31';
  if (/t3_v17|t330/i.test(s)) return '课题 3 · T3-30';
  if (/t3_v16|t329/i.test(s)) return '课题 3 · T3-29';
  const py = s.match(/([A-Za-z0-9_.-]+\.py)\b/);
  return py ? py[1] : 'Python 作业';
}

export function parseServerDetail(s) {
  const sections = String(s || '').split(/---(?:PROCS|PS|SYS)---/);
  const uuidToIndex = new Map();
  const temps = {};
  for (const line of (sections[0] || '').trim().split(/\r?\n/)) {
    const parts = line.split(',').map((x) => x.trim());
    if (parts.length < 4) continue;
    const idx = Number(parts[0]);
    if (!Number.isInteger(idx)) continue;
    uuidToIndex.set(parts[1], idx);
    temps[idx] = {
      tempC: /^\d+$/.test(parts[2]) ? Number(parts[2]) : null,
      powerW: /^\d+(\.\d+)?$/.test(parts[3]) ? Math.round(Number(parts[3])) : null,
    };
  }
  const psMap = new Map();
  const cpuTasks = [];
  for (const line of (sections[2] || '').trim().split(/\r?\n/)) {
    const m = line.trim().match(/^(\d+)\s+(\S+)\s+([\d.]+)\s+(\S+)\s+(.+)$/);
    if (!m) continue;
    const pid = Number(m[1]);
    const user = m[2];
    const cpu = Number(m[3]);
    const etime = m[4];
    const cmd = m[5];
    const label = inferJobLabel(cmd);
    psMap.set(pid, { pid, user, cpu, etime, label });
    if (/ag4[0-9]|t3_v|t33[0-9]/.test(cmd) && !/run\.sh$/.test(cmd.trim()) && cpu >= 10) {
      cpuTasks.push({ pid, label, cpu: Math.round(cpu), etime });
    }
  }
  const gpuProcs = {};
  for (const line of (sections[1] || '').trim().split(/\r?\n/)) {
    const parts = line.split(',').map((x) => x.trim());
    if (parts.length < 3) continue;
    const idx = uuidToIndex.get(parts[0]);
    const pid = Number(parts[1]);
    const memMiB = Number(parts[2]);
    if (idx == null || !Number.isFinite(pid)) continue;
    const info = psMap.get(pid);
    if (!gpuProcs[idx]) gpuProcs[idx] = [];
    gpuProcs[idx].push({
      pid,
      usedMiB: Number.isFinite(memMiB) ? memMiB : 0,
      label: info?.label || `PID ${pid}`,
      user: info?.user || '',
      etime: info?.etime || '',
    });
  }
  const sysLines = (sections[3] || '').trim().split(/\r?\n/).filter(Boolean);
  const loadParts = (sysLines[0] || '').trim().split(/\s+/);
  const memParts = (sysLines[1] || '').trim().split(/\s+/);
  return {
    temps,
    gpuProcs,
    cpuTasks: cpuTasks.slice(0, 4),
    load1: loadParts[0] ? Number(loadParts[0]) : null,
    memTotalGiB: memParts[0] ? Number((Number(memParts[0]) / 1024).toFixed(0)) : null,
    memAvailGiB: memParts[2] ? Number((Number(memParts[2]) / 1024).toFixed(0)) : null,
  };
}

export function parseColabSessions(s) {
  const list = [];
  for (const line of String(s || '').split(/\r?\n/)) {
    const m = line.match(/^\[\s*([^\]]+)\s*\]\s+(\S+)\s*\|\s*Hardware:\s*([^|]+)\|\s*Shape:\s*([^|]+)\|\s*Variant:\s*(.+)$/);
    if (!m) continue;
    list.push({
      status: m[1].trim(),
      id: m[2].trim(),
      hardware: m[3].trim(),
      shape: m[4].trim(),
      variant: m[5].trim(),
    });
  }
  return list;
}
async function execute(program,args) {
  const {stdout,stderr} = await runFile(program,args, {
    timeout:12000,killSignal:'SIGKILL',maxBuffer:32*1024,
    env:{...process.env,BROWSER:'false',LC_ALL:'C',NO_COLOR:'1'}, shell:false,
  });
  return {stdout,stderr};
}
function cached(read,ttl,clock) {
  let last, pending,checked= -Infinity, healthy=false;
  return async function get() {
    if(pending) return pending;
    if(clock()-checked>=ttl || clock()<checked) {
      pending=(async()=>{
        try {
          const value=await read();
          last={at:new Date(clock()).toISOString(),value};
          healthy=true;
        } catch { healthy=false; }
        checked=clock();
        return status();
      })().finally(()=>{pending=null});
      return pending;
    }
    return status();
  };
  function status(){
    return {state:healthy?'ok':last?'stale':'unavailable',...last};
  }
}
export function makeCompute(config,run=execute,clock=Date.now) {
  const sources=[];
  const live = run === execute;
  if (config?.ssh) {
    const {host,key,socket}=config.ssh;
    const baseArgs=['-n','-T','-o','StrictHostKeyChecking=yes','-o','BatchMode=yes','-o','ConnectTimeout=7',
      '-o','ClearAllForwardings=yes','-o','IdentitiesOnly=yes',...(key?['-i',key]:[]),...(socket?['-S',socket]:[]),
      '--',host];
    sources.push(['gpu',cached(async()=>parseGPU((await run('/usr/bin/ssh',[...baseArgs,query])).stdout),20000,clock)]);
    if (live) {
      sources.push(['serverDetail',cached(async()=>parseServerDetail((await run('/usr/bin/ssh',[...baseArgs,detailQuery])).stdout),20000,clock)]);
    }
  }
  if (config?.colab) {
    sources.push(['colab',cached(async()=>{
      const {stdout,stderr}=await run(config.colab,['usage']);
      return parseUsage(stdout+'\n'+stderr);
    },60000,clock)]);
    if (live) {
      sources.push(['colabSessions',cached(async()=>{
        const {stdout,stderr}=await run(config.colab,['sessions']);
        return parseColabSessions(stdout+'\n'+stderr);
      },60000,clock)]);
    }
  }
  return async root=>{
    if (!root || root!==config?.project || !sources.length) return {enabled:false};
    const readings=await Promise.all(sources.map(async ([name,get])=>[name,await get()]));
    return {enabled:true,...Object.fromEntries(readings),jobs:readRunReceipts(root,config.receipts)};
  };
}
