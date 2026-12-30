import assert from 'node:assert/strict';
import { chmod, mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { createServer, type Socket } from 'node:net';
import { join } from 'node:path';
import { test, type TestContext } from 'node:test';
import { initProject } from '../../src/cli/init.js';
import { say } from '../../src/cli/quick.js';
import { openStore } from '../../src/core/database.js';

async function setupEnv(t: TestContext) {
 const base = await mkdtemp('/tmp/byte-quick-');
 const hub = join(base, 'hub');
 const codexHome = join(base, 'codex');
 const sessions = join(codexHome, 'sessions', '2026', '12', '28');
 await mkdir(hub, { recursive: true, mode: 0o700 });
 await mkdir(sessions, { recursive: true, mode: 0o700 });
 await initProject(hub, { dryRun: false });
 openStore(hub).close();

 const threadId = '11111111-2222-3333-4444-555555555555';
 const rollout = join(sessions, `rollout-2026-12-28T00-00-00-${threadId}.jsonl`);
 await writeFile(rollout, JSON.stringify({ type: 'session_meta', payload: { cwd: base } }) + '\n');

 const prev = {
  hub: process.env.BYTE_BRIDGE_HOME,
  codex: process.env.CODEX_HOME,
  bin: process.env.BYTE_BRIDGE_CODEX_BIN,
  resume: process.env.BYTE_BRIDGE_CODEX_RESUME,
 };
 process.env.BYTE_BRIDGE_HOME = hub;
 process.env.CODEX_HOME = codexHome;

 t.after(async () => {
  if (prev.hub === undefined) delete process.env.BYTE_BRIDGE_HOME; else process.env.BYTE_BRIDGE_HOME = prev.hub;
  if (prev.codex === undefined) delete process.env.CODEX_HOME; else process.env.CODEX_HOME = prev.codex;
  if (prev.bin === undefined) delete process.env.BYTE_BRIDGE_CODEX_BIN; else process.env.BYTE_BRIDGE_CODEX_BIN = prev.bin;
  if (prev.resume === undefined) delete process.env.BYTE_BRIDGE_CODEX_RESUME; else process.env.BYTE_BRIDGE_CODEX_RESUME = prev.resume;
  await rm(base, { force: true, recursive: true });
 });
 return { base, codexHome, threadId };
}

test('say() routes through desktop native steer when IPC owner is active', { skip: process.platform !== 'darwin' }, async t => {
 const { codexHome, threadId } = await setupEnv(t);
 const ipc = join(codexHome, 'ipc');
 await mkdir(ipc, { mode: 0o700 });
 const sockPath = join(ipc, 'ipc.sock');
 const methods: string[] = [];
 const sockets = new Set<Socket>();
 const server = createServer(socket => {
  sockets.add(socket);
  socket.once('close', () => sockets.delete(socket));
  let buffer = Buffer.alloc(0);
  socket.on('data', chunk => {
   buffer = Buffer.concat([buffer, chunk]);
   while (buffer.length >= 4) {
    const size = buffer.readUInt32LE(0);
    if (buffer.length < 4 + size) return;
    const req = JSON.parse(buffer.subarray(4, size + 4).toString()) as { requestId: string; method: string };
    buffer = buffer.subarray(size + 4);
    methods.push(req.method);
    const answer: Record<string, unknown> = {
     type: 'response', requestId: req.requestId, method: req.method, resultType: 'success',
     handledByClientId: 'desktop-owner', result: {},
    };
    if (req.method === 'initialize') answer.result = { clientId: 'quick-client' };
    else if (req.method === 'thread-owner-discovery') answer.result = { supportsUntrustedAppInput: true };
    const body = Buffer.from(JSON.stringify(answer));
    const header = Buffer.alloc(4);
    header.writeUInt32LE(body.length);
    socket.write(header);
    socket.write(body);
   }
  });
 });
 t.after(async () => {
  for (const s of sockets) s.destroy();
  await new Promise<void>(resolve => server.close(() => resolve()));
 });
 await new Promise<void>((resolve, reject) => server.listen(sockPath, resolve).once('error', reject));
 await chmod(sockPath, 0o600);

 const out = await say(threadId, 'hello native steer', { waitMs: 0 });
 assert.equal(out.ok, true);
 assert.equal(out.state, 'started');
 assert.equal(out.native_receipt, `desktop:steer:${out.delivery}`);
 assert.deepEqual(methods, ['initialize', 'thread-owner-discovery', 'thread-follower-steer-turn']);
});

test('say() appends --resume to codex queue when app-server-control.sock exists', async t => {
 const { base, codexHome, threadId } = await setupEnv(t);
 const ctrl = join(codexHome, 'app-server-control');
 await mkdir(ctrl, { mode: 0o700 });
 await writeFile(join(ctrl, 'app-server-control.sock'), '');

 const argsFile = join(base, 'codex-args.json');
 const mockBin = join(base, 'mock-codex.mjs');
 await writeFile(
  mockBin,
  `#!/usr/bin/env node\nimport { writeFileSync } from 'node:fs';\nwriteFileSync(${JSON.stringify(argsFile)}, JSON.stringify(process.argv.slice(2)));\nconsole.log('Queued message q-123 for thread ${threadId}');\n`,
 );
 await chmod(mockBin, 0o755);
 process.env.BYTE_BRIDGE_CODEX_BIN = mockBin;

 const out = await say(threadId, 'hello queue resume', { waitMs: 0 });
 assert.equal(out.ok, true);
 assert.equal(out.state, 'queued');
 assert.equal(out.native_receipt, 'q-123');
 const passedArgs = JSON.parse(await readFile(argsFile, 'utf8')) as string[];
 assert.equal(passedArgs[0], 'queue');
 assert.equal(passedArgs.includes('--resume'), true);
});
