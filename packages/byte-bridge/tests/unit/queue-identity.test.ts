import assert from 'node:assert/strict';
import { chmod, mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { ensureHubRoot } from '../../src/core/hub.js';
import { openStore } from '../../src/core/database.js';
import { say } from '../../src/cli/quick.js';

test('queue receipts preserve the exact UUID with or without sentence punctuation', async t => {
 const root = await mkdtemp(join(tmpdir(), 'queue-id-'));
 const saved = { ...process.env };
 t.after(async () => {
  for (const k of ['BYTE_BRIDGE_HOME', 'CODEX_HOME', 'BYTE_BRIDGE_CODEX_BIN']) {
   if (saved[k] === undefined) delete process.env[k]; else process.env[k] = saved[k];
  }
  await rm(root, { recursive: true, force: true });
 });
 const id = '11111111-2222-3333-4444-555555555555';
 const bin = join(root, 'mock-codex');
 process.env.BYTE_BRIDGE_HOME = join(root, 'hub');
 process.env.CODEX_HOME = join(root, 'codex');
 process.env.BYTE_BRIDGE_CODEX_BIN = bin;
 openStore(await ensureHubRoot()).close();
 for (const suffix of ['', '.', '.bad']) {
  await writeFile(bin, '#!/bin/sh\necho "Queued message item for thread ' + id + suffix + '"\n');
  await chmod(bin, 0o700);
  const result = await say(id, 'test', {waitMs: 0, queueOnly: true});
  assert.equal(result.state, suffix === '.bad' ? 'uncertain' : 'queued');
  assert.equal(result.thread, id);
 }
});
