import { test } from 'node:test';
import assert from 'node:assert/strict';
import { once } from 'node:events';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { randomBytes } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import {
  existsSync,
  realpathSync,
  mkdtempSync,
  mkdirSync,
  writeFileSync,
  rmSync,
  readdirSync,
} from 'node:fs';
import { fileURLToPath } from 'node:url';
import { catalog } from './actions.mjs';
import { createWorkbench } from '../byte-workbench/server.mjs';
import { roomConfig } from '../byte-workbench/lib/rooms/config.mjs';
import { verifyStamp } from '../byte-workbench/lib/rooms/antigravity.mjs';

test('every Byte skill has exactly one workflow entry', () => {
  const root = fileURLToPath(new URL('../../skills', import.meta.url));
  const skills = readdirSync(root).filter(
    (name) => name.startsWith('byte-') && existsSync(join(root, name, 'SKILL.md')),
  );
  assert.deepEqual(catalog.map(([name]) => 'byte-' + name).sort(), skills.sort());
  assert.ok(catalog.every((item) => item.length === 4 && item.every((field) => field.trim())));
});

async function setup(t) {
  const home = realpathSync(mkdtempSync(join(tmpdir(), 'byte-desktop-')));
  const root = join(home, 'shared');
  mkdirSync(join(root, '.byte-os'), { recursive: true });
  const id = 'antigravity:app:peer';
  const save = (status) =>
    writeFileSync(
      join(root, '.byte-os/program.json'),
      JSON.stringify({
        version: 1,
        status,
        lead: 'codex:app:main',
        objective: 'offline',
        policy: 'policy.md',
        lanes: [
          {
            owner: id,
            id: 'other',
            dir: 'notes',
            handoff: 'test',
            title: 'Observer',
            requestSha256: '0'.repeat(64),
          },
        ],
      }),
    );
  save('active');
  const secret = randomBytes(32).toString('hex');
  const server = createWorkbench({
    home,
    roots: [root],
    discover: false,
    config: join(home, 'test.json'),
    rooms: true,
    desktop: { secret, dataHome: home },
  });
  t.after(async () => {
    await server.closeWorkbench();
    rmSync(home, { recursive: true, force: true });
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const origin = 'http://127.0.0.1:' + server.address().port;
  const config = roomConfig(home, root);
  const headers = { cookie: 'byteDesktop=' + secret, origin };
  const post = (params, auth = true) =>
    fetch(origin + '/api/rooms?project=' + config.id, {
      headers: {
        ...headers,
        'Content-Type': 'application/json',
        ...(auth ? { Authorization: 'Bearer ' + config.keys.operator } : {}),
      },
      method: 'POST',
      body: JSON.stringify(params),
    });
  return { id, home, config, origin, headers, post, save };
}

test('desktop UI requires a private cookie and project changes require native selection', async (t) => {
  const { origin, headers, post } = await setup(t);
  for (const path of ['/', '/api/projects', '/api/rooms']) {
    assert.equal((await fetch(origin + path)).status, 403);
    assert.equal((await fetch(origin + path, { headers: { cookie: 'byteDesktop=wrong' } })).status, 403);
  }
  assert.equal((await fetch(origin + '/api/projects', { headers })).status, 200);
  assert.equal((await fetch(origin + '/api/projects', { method: 'POST', headers })).status, 403);
  assert.equal((await post({ op: 'list' }, false)).status, 403);
});

test('No Project requires opt-in for one exact original App conversation, respects pause and can be revoked', async (t) => {
  const { id, home, post, config, save } = await setup(t);
  const set = (member, enable) => post({ op: 'noProject', member, enable });
  const state = async () => (await (await post({ op: 'list' })).json()).people.find((p) => p.id === id);
  function hook(peer = 'peer', extra = {}) {
    const event = {
      hookEventName: 'PreToolUse',
      toolCall: { name: 'mcp_byte_rooms_room_list', args: {} },
      conversationId: peer,
      workspacePaths: [],
      rootConversationId: peer,
      transcriptPath: join(
        home,
        '.gemini/antigravity/brain',
        peer,
        '.system_generated/logs/transcript_full.jsonl',
      ),
      ...extra,
    };
    const child = spawnSync(
      process.execPath,
      [
        fileURLToPath(new URL('../byte-workbench/lib/rooms/antigravity.mjs', import.meta.url)),
        join(config.dir, 'hook-key.json'),
      ],
      { input: JSON.stringify(event), env: { ...process.env, HOME: home }, encoding: 'utf8' },
    );
    assert.equal(child.status, 0);
    return JSON.parse(child.stdout);
  }
  assert.equal(hook().decision, 'deny');
  assert.equal((await state()).noProject, false);
  assert.equal((await set('codex:app:main', true)).ok, false);
  assert.equal((await set('antigravity:app:other', true)).ok, false);
  assert.equal((await set(id, true)).status, 200);
  assert.equal((await state()).noProject, true);
  const signed = hook();
  assert.equal(verifyStamp(config.keys.key)('room_list', {}, signed.overwrite.stamp), id);
  assert.equal(hook('other').decision, 'deny');
  assert.equal(hook('peer', { workspacePaths: ['/other'] }).decision, 'deny');
  assert.equal(hook('peer', { rootConversationId: 'parent' }).decision, 'deny');
  save('paused');
  assert.equal((await set(id, false)).status, 200);
  assert.equal(hook().decision, 'deny');
  assert.equal((await set(id, true)).ok, false);
});
