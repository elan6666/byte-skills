// Read a bounded projection. Never run Python or echo evidence/notes during UI refresh.
import { readFileSync, lstatSync } from 'node:fs';
import { join } from 'node:path';

function localJSON(path, limit) {
  try {
    const st = lstatSync(path);
    if (!st.isFile() || st.size > limit) throw Error('invalid learning input');
    return JSON.parse(readFileSync(path, 'utf8'));
  } catch (e) {
    if (e.code === 'ENOENT') return null;
    throw e;
  }
}

export function learningStatus(root, resolved) {
  const dir = join(root,'.byte-os');
  const token = 'byte-evolve:learn';
  try {
    try { if (!lstatSync(dir).isDirectory()) return {enabled:false}; }
    catch (e) { if (e.code !== 'ENOENT') throw e; }
    if (resolved) {
      if (!resolved.post_task?.includes(token)) return {enabled:false};
    } else {
      const h = localJSON(join(dir,'program.json'),4194304)?.skillHooks || {};
      if (h.disabled?.includes(token) ||
          (h.disableDefault && ![h.post_task].flat().includes(token))) return {enabled:false};
    }
    const data = localJSON(join(dir,'learning.json'),4194304) ?? {schema:1,lessons:{}};
    if (data.schema !== 1 || !data.lessons || typeof data.lessons !== 'object' || Array.isArray(data.lessons)) throw Error();
    const counts = {review:0,pending:0,observed:0,retired:0};
    const follow = [];
    for (const key of Object.keys(data.lessons).sort()) {
      const {revision,state,history} = data.lessons[key];
      if (!/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$/.test(key) || !Number.isSafeInteger(revision)
          || !Array.isArray(history) || typeof state !== 'string' || !Object.hasOwn(counts,state)) throw Error();
      counts[state]++;
      if (state === 'review' || state === 'pending') follow.push({key,revision,state});
    }
    const followUp = follow.sort((a,b)=>Number(b.state==='review')-Number(a.state==='review')).slice(0,5);
    const action = counts.review ? 'review-method-and-check' : counts.pending ? 'test-on-next-relevant-task' : 'reflect-if-useful';
    return {enabled:true,counts,followUp,action};
  } catch { return {enabled:false,error:'inspect-learning-state'}; }
}
