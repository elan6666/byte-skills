import { execFile } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, lstatSync, readFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
const run = promisify(execFile);
const helper = fileURLToPath(new URL('../../../../assets/codex-steer.swift', import.meta.url));
const uuid = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/;
// A workspace cannot opt itself in. The private, machine-local allowlist pins
// both the thread and its project. Never execute a helper from the target repo.
export function registeredTitle(root, thread, cwd) {
    const path = join(root, 'codex-steer.json');
    if (!existsSync(path) || !uuid.test(thread) || !cwd)
        return;
    try {
        const file = lstatSync(path);
        if (!file.isFile() || file.uid !== process.getuid?.() || (file.mode & 0o077) || file.size > 65536)
            return;
        const config = JSON.parse(readFileSync(path, 'utf8'));
        const entry = config.threads?.[thread];
        if (config.version !== 1 || entry?.project !== cwd || typeof entry.title !== 'string' || !entry.title.trim())
            return;
        const control = join(cwd, '.byte-os');
        if (existsSync(join(control, 'coordination', 'paused.flag')))
            return;
        const program = JSON.parse(readFileSync(join(control, 'program.json'), 'utf8'));
        if (program.status !== 'active' || !Array.isArray(program.lanes))
            return;
        const lanes = program.lanes.filter((lane) => lane?.owner === 'codex:app:' + thread);
        if (lanes.length !== 1 || lanes[0].title !== entry.title)
            return;
        return entry.title;
    }
    catch {
        return;
    }
}
export async function steerAfterQueue(req, received) {
    if (process.platform !== 'darwin' || process.env.BYTE_BRIDGE_NO_STEER === '1' ||
        req.home !== join(homedir(), '.codex') || req.root !== join(homedir(), '.byte-bridge') ||
        !uuid.test(req.native) || !uuid.test(req.delivery))
        return;
    const title = registeredTitle(req.root, req.thread, req.cwd);
    if (!title)
        return;
    try {
        // Give an idle owner a chance to consume the queue without any navigation.
        await new Promise(resolve => setTimeout(resolve, 450));
        if (received())
            return { action: 'auto_consumed', received: true };
        const hash = createHash('sha256').update(req.wire).digest('hex');
        const { stdout } = await run('/usr/bin/swift', [helper, req.thread, title, req.native, req.delivery, hash], { timeout: 24000, maxBuffer: 4096 });
        const action = stdout.trim();
        if (!/^[a-z_]{1,64}$/.test(action))
            throw new Error('Invalid steering response');
        // A button press or a disappearing queue entry alone is not a transcript receipt.
        for (let i = 0; i < 5; ++i) {
            if (received())
                return { action, received: true };
            if (!['pressed', 'dequeued', 'queue_changed', 'view_changed'].includes(action))
                break;
            await new Promise(resolve => setTimeout(resolve, 300));
        }
        return { action, received: received() };
    }
    catch {
        return { action: 'check_original_receipt', received: false };
    }
}
//# sourceMappingURL=queue-steer.js.map