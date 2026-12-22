import { createHash, randomBytes } from 'node:crypto';
import { chmodSync, closeSync, existsSync, lstatSync, openSync } from 'node:fs';
import { join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { setTimeout as delay } from 'node:timers/promises';
import { z } from 'zod';
import { ensureHubRoot } from '../core/hub.js';
import { privateDirectory } from '../core/private-paths.js';
const endpoint = z.string().regex(/^(codex|dsh|zcode|antigravity):(app|cli):[A-Za-z0-9._-]{6,160}$/);
const credentials = { session: endpoint, token: z.string().regex(/^[a-f0-9]{64}$/) };
const id = z.string().uuid();
const payload = z.string().trim().min(1).max(16_000);
const waitSeconds = z.number().int().min(0).max(600).default(0);
const commands = {
    bind: z.strictObject({ session: endpoint, lifetime_seconds: z.number().int().min(60).max(86400).default(86400) }),
    post: z.strictObject({ ...credentials, to: endpoint, id, text: payload }),
    wait: z.strictObject({ ...credentials, seconds: waitSeconds, id: id.optional() }),
    reply: z.strictObject({ ...credentials, id, text: payload }),
    receipt: z.strictObject({ ...credentials, id, seconds: waitSeconds }),
    detach: z.strictObject(credentials),
};
function sha(s) { return createHash('sha256').update(s).digest('hex'); }
async function openInbox() {
    const root = await ensureHubRoot();
    const path = join(privateDirectory(root, ['.session-bridge']), 'inbox.sqlite');
    if (!existsSync(path)) {
        try {
            closeSync(openSync(path, 'wx', 0o600));
        }
        catch (error) {
            if (error.code !== 'EEXIST')
                throw error;
        }
    }
    const info = lstatSync(path);
    if (!info.isFile() || info.isSymbolicLink() || (process.getuid && info.uid !== process.getuid()))
        throw new Error('Unsafe inbox database');
    chmodSync(path, 0o600);
    const db = new DatabaseSync(path);
    try {
        db.exec(`PRAGMA busy_timeout=5000; PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS endpoints(session TEXT PRIMARY KEY, token TEXT NOT NULL, expires INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS messages(
      id TEXT PRIMARY KEY, sender TEXT NOT NULL, sender_token TEXT NOT NULL,
      recipient TEXT NOT NULL, recipient_token TEXT NOT NULL, body TEXT NOT NULL,
      created INTEGER NOT NULL, claimed INTEGER, reply TEXT
    );
    CREATE INDEX IF NOT EXISTS unclaimed ON messages(recipient,recipient_token,claimed,created);`);
        return db;
    }
    catch (error) {
        db.close();
        throw error;
    }
}
function mutate(db, f) {
    db.exec('BEGIN IMMEDIATE');
    try {
        const result = f();
        db.exec('COMMIT');
        return result;
    }
    catch (error) {
        db.exec('ROLLBACK');
        throw error;
    }
}
async function poll(seconds, read) {
    const until = Date.now() + seconds * 1000;
    for (;;) {
        const result = read();
        if (result !== undefined || Date.now() >= until)
            return result;
        await delay(Math.min(750, Math.max(0, until - Date.now())));
    }
}
function check(db, session, token) {
    const digest = sha(token);
    if (!db.prepare('SELECT 1 FROM endpoints WHERE session=? AND token=? AND expires>?').get(session, digest, Date.now()))
        throw new Error('Inbox binding is unavailable or credentials do not match this session');
    return digest;
}
export async function inboxCommand(argv, io) {
    const [command, ...flags] = argv;
    if (!command || !(command in commands) || !Object.hasOwn(commands, command) || !flags.includes('--stdin') || flags.some(f => f !== '--stdin' && f !== '--json')) {
        io.stderr('Usage: byte-bridge inbox bind|post|wait|reply|receipt|detach --stdin\n');
        return 4;
    }
    const input = JSON.parse(io.stdin);
    const print = (value) => io.stdout(JSON.stringify(value) + '\n');
    const db = await openInbox();
    try {
        if (command === 'bind') {
            const p = commands.bind.parse(input), token = randomBytes(32).toString('hex'), expires = Date.now() + 1000 * p.lifetime_seconds;
            mutate(db, () => {
                const row = db.prepare('SELECT expires FROM endpoints WHERE session=?').get(p.session);
                if (row && Number(row.expires) > Date.now())
                    throw new Error('This exact endpoint has a live inbox; use its current credentials');
                db.prepare('INSERT OR REPLACE INTO endpoints VALUES (?,?,?)').run(p.session, sha(token), expires);
            });
            print({ state: 'bound', session: p.session, token, expires_at: new Date(expires).toISOString(), evidence: 'operator_selected' });
            return 0;
        }
        if (command === 'post') {
            const p = commands.post.parse(input);
            const result = mutate(db, () => {
                const sender = check(db, p.session, p.token);
                const prior = db.prepare('SELECT sender,sender_token,recipient,body,claimed,reply FROM messages WHERE id=?').get(p.id);
                if (prior) {
                    if (prior.sender !== p.session || prior.sender_token !== sender || prior.recipient !== p.to || prior.body !== p.text)
                        throw new Error('Delivery ID already has a different immutable request');
                    return prior.reply !== null ? 'completed' : prior.claimed !== null ? 'received' : 'queued';
                }
                const peer = db.prepare('SELECT token FROM endpoints WHERE session=? AND expires>?').get(p.to, Date.now());
                if (!peer)
                    throw new Error('The exact receiving session has no active inbox');
                db.prepare('INSERT INTO messages(id,sender,sender_token,recipient,recipient_token,body,created) VALUES (?,?,?,?,?,?,?)').run(p.id, p.session, sender, p.to, String(peer.token), p.text, Date.now());
                return 'queued';
            });
            print({ state: result, delivery: p.id, to: p.to });
            return 0;
        }
        if (command === 'wait') {
            const p = commands.wait.parse(input);
            const match = p.id ? ' AND id=?' : '';
            const filter = p.id ? [p.id] : [];
            const row = await poll(p.seconds, () => {
                const token = check(db, p.session, p.token);
                const ready = db.prepare('SELECT 1 FROM messages WHERE recipient=? AND recipient_token=? AND claimed IS NULL' + match + ' LIMIT 1').get(p.session, token, ...filter);
                if (!ready)
                    return undefined;
                return mutate(db, () => db.prepare(`UPDATE messages SET claimed=? WHERE id=(
      SELECT id FROM messages WHERE recipient=? AND recipient_token=? AND claimed IS NULL${match} ORDER BY created,rowid LIMIT 1
     ) RETURNING id AS delivery,sender,recipient AS target,body AS external_data`).get(Date.now(), p.session, check(db, p.session, p.token), ...filter));
            });
            print(row ? { state: 'received', ...row } : { state: 'waiting' });
            return row ? 0 : 3;
        }
        if (command === 'reply') {
            const p = commands.reply.parse(input);
            mutate(db, () => {
                const row = db.prepare('SELECT reply FROM messages WHERE id=? AND recipient=? AND recipient_token=? AND claimed IS NOT NULL').get(p.id, p.session, check(db, p.session, p.token));
                if (!row || (row.reply !== null && row.reply !== p.text))
                    throw new Error('Missing receipt or a different reply already exists for this delivery');
                if (row.reply === null)
                    db.prepare('UPDATE messages SET reply=? WHERE id=?').run(p.text, p.id);
            });
            print({ state: 'completed', delivery: p.id });
            return 0;
        }
        if (command === 'receipt') {
            const p = commands.receipt.parse(input);
            const read = () => {
                const row = db.prepare('SELECT recipient AS target,claimed,reply FROM messages WHERE id=? AND sender=? AND sender_token=?').get(p.id, p.session, check(db, p.session, p.token));
                if (!row)
                    throw new Error('No delivery with that ID belongs to this sender');
                return row;
            };
            const row = (await poll(p.seconds, () => { const value = read(); return value.reply !== null ? value : undefined; })) ?? read();
            print({ delivery: p.id, target: row.target, state: row.reply !== null ? 'completed' : row.claimed !== null ? 'received' : 'queued', reply: row.reply });
            return 0;
        }
        const p = commands.detach.parse(input);
        mutate(db, () => db.prepare('UPDATE endpoints SET expires=? WHERE session=? AND token=?').run(Date.now(), p.session, check(db, p.session, p.token)));
        print({ state: 'detached', session: p.session });
        return 0;
    }
    finally {
        db.close();
    }
}
//# sourceMappingURL=inbox.js.map