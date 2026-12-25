// One WebView and one explicitly selected workspace per local service.
import { createWorkbench } from '../byte-workbench/server.mjs';
import { hash, rootPath } from '../byte-workbench/lib/files.mjs';
import { readComputeConfig } from '../byte-workbench/lib/compute.mjs';
import { randomBytes } from 'node:crypto';
import { join } from 'node:path';
import { homedir } from 'node:os';
import { readFileSync, mkdirSync, writeFileSync, existsSync, realpathSync } from 'node:fs';
import { once } from 'node:events';

process.umask(0o077);
const [folder, mode, computeFile] = process.argv.slice(2);
const demoOnly = !folder;
const root = demoOnly ? null : rootPath(folder);
if (root === '/' || root === homedir()) throw Error('请选择具体项目目录');
const rooms = !!root && mode === 'rooms';
const project = root ? hash(root).slice(0, 24) : 'demo-office';
const state = join(homedir(), 'Library/Application Support/Byte');
mkdirSync(state, { recursive: true, mode: 0o700 });
const dataHome = realpathSync(state);
const secret = randomBytes(32).toString('hex');
const server = createWorkbench({
  roots: root ? [root] : [],
  discover: !!root,
  discoverProjects: false,
  demoOnly,
  rooms,
  config: join(dataHome, 'selection.json'),
  desktop: { secret, dataHome },
  computeConfig: root && computeFile ? readComputeConfig(computeFile) : null,
});
const portFile = join(dataHome, project + '.port');
const port = rooms && existsSync(portFile) ? Number(readFileSync(portFile, 'utf8')) : 0;
if (port !== 0 && (!Number.isInteger(port) || port < 1024 || port > 65535)) throw Error('本地端口无效');
server.listen(port, '127.0.0.1');
await once(server, 'listening');
const number = server.address().port;
let config = '',
  key = '';
if (rooms) {
  config = join(dataHome, '.config/byte-workbench/rooms', project);
  key = JSON.parse(readFileSync(join(config, 'keys.json'))).operator;
  if (!port) writeFileSync(portFile, String(number), { flag: 'wx' });
}
// Never pass a credential through argv or the child environment.
console.log(JSON.stringify({ number, secret, project, config, key }));
let closing = false;
async function shutdown() {
  if (closing) return;
  closing = true;
  setTimeout(() => process.exit(0), 2000).unref();
  await server.closeWorkbench();
  process.exit(0);
}
process.on('SIGTERM', shutdown);
process.on('SIGINT', shutdown);
process.stdin.once('end', shutdown);
process.stdin.resume();
