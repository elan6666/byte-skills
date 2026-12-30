import { createHash, randomUUID } from 'node:crypto';
import { existsSync, readFileSync, readdirSync, lstatSync, realpathSync, openSync, writeFileSync, closeSync, unlinkSync } from 'node:fs';
import { join, resolve, isAbsolute } from 'node:path';
import { z } from 'zod';
import { digest } from '../protocol/canonical.js';
import { BridgeError } from '../protocol/errors.js';
import { privateDirectory } from '../core/private-paths.js';
import { privateWrite } from '../install/apply.js';
const hash = z.string().regex(/^[a-f0-9]{64}$/);
export const byteSourceInputSchema = z.strictObject({ source_root: z.string().min(1), source_commit: z.string().min(1).max(128), python_bin: z.string().min(1), expected_pin_sha256: hash.optional() });
const pinSchema = z.strictObject({ schema_version: z.literal(1), source_root: z.string(), source_commit: z.string(), python_bin: z.string(), python_sha256: hash, files: z.record(z.string(), hash), relay_path: z.string(), engine_path: z.string() });
export const bytesSha = (bytes) => createHash('sha256').update(bytes).digest('hex');
export function byteBlocked(reason) { throw new BridgeError('byte_blocked', reason, 'Explicitly bind/upgrade the project Byte source and reconcile its committed handoff; never fall back to standalone or mutate owner', 3); }
function regular(path) { if (!existsSync(path) || realpathSync(path) !== path || !lstatSync(path).isFile() || lstatSync(path).isSymbolicLink())
    byteBlocked('Pinned Byte source must be a canonical regular file: ' + path); return path; }
function sourceFiles(root) {
    const prefix = existsSync(join(root, 'skills', 'byte-workflow')) ? 'skills/' : '', files = {};
    const relayDir = existsSync(join(root, prefix + 'byte-relay', 'scripts', 'relay_state.py')) ? 'byte-relay' : 'byte-bridge';
    for (const name of [relayDir, 'byte-workflow']) {
        const relative = prefix + name + '/scripts', dir = join(root, relative);
        if (!existsSync(dir) || realpathSync(dir) !== dir)
            byteBlocked('Byte source scripts unavailable: ' + dir);
        for (const file of readdirSync(dir).filter(n => n.endsWith('.py')).sort()) {
            const rel = relative + '/' + file;
            files[rel] = bytesSha(readFileSync(regular(join(root, rel))));
        }
    }
    const relay_path = prefix + relayDir + '/scripts/relay_state.py', engine_path = prefix + 'byte-workflow/scripts/workflow.py';
    if (!files[relay_path] || !files[engine_path])
        byteBlocked('Byte helper and workflow engine are both required');
    return { files, relay_path, engine_path };
}
function pinPath(root) { return join(realpathSync(root), '.session-bridge', 'byte-source.json'); }
export function pinByteSource(root, raw, dryRun = false) {
    const input = byteSourceInputSchema.parse(raw);
    if (!isAbsolute(input.source_root) || !isAbsolute(input.python_bin))
        byteBlocked('Explicit absolute Byte source root and Python binary required');
    const source_root = realpathSync(input.source_root), python_bin = regular(realpathSync(input.python_bin));
    const pin = { schema_version: 1, source_root, source_commit: input.source_commit, python_bin, python_sha256: bytesSha(readFileSync(python_bin)), ...sourceFiles(source_root) }, path = pinPath(root), pin_sha256 = digest(pin);
    const commit = () => {
        if (existsSync(path)) {
            regular(path);
            const old = pinSchema.parse(JSON.parse(readFileSync(path, 'utf8')));
            if (digest(old) === pin_sha256)
                return { state: 'ready', pin_sha256, pin, dry_run: dryRun };
            if (input.expected_pin_sha256 !== digest(old))
                byteBlocked('Byte source pin upgrade requires the exact previous pin SHA');
        }
        else if (input.expected_pin_sha256)
            byteBlocked('Byte source pin does not exist for this upgrade');
        if (!dryRun) {
            if (digest(sourceFiles(source_root)) !== digest({ files: pin.files, relay_path: pin.relay_path, engine_path: pin.engine_path }))
                byteBlocked('Byte source changed during pin preparation');
            privateWrite(path, JSON.stringify(pin, null, 2) + '\n');
        }
        return { state: dryRun ? 'planned' : 'ready', pin_sha256, pin, dry_run: dryRun };
    };
    if (dryRun)
        return commit();
    const lock = join(privateDirectory(root, ['.session-bridge']), 'byte-source.lock'), token = randomUUID();
    let fd;
    try {
        fd = openSync(lock, 'wx', 0o600);
    }
    catch {
        return byteBlocked('Byte source bind/upgrade lock is already in progress; inspect original binder before clearing');
    }
    try {
        writeFileSync(fd, token);
        closeSync(fd);
        return commit();
    }
    finally {
        if (existsSync(lock) && readFileSync(lock, 'utf8') === token)
            unlinkSync(lock);
    }
}
export function readByteSource(root) {
    const path = pinPath(root);
    if (!existsSync(path))
        byteBlocked('Project Byte source pin is missing');
    const pin = pinSchema.parse(JSON.parse(readFileSync(regular(path), 'utf8')));
    if (realpathSync(pin.source_root) !== pin.source_root || realpathSync(pin.python_bin) !== pin.python_bin || bytesSha(readFileSync(regular(pin.python_bin))) !== pin.python_sha256)
        byteBlocked('Pinned Byte source/interpreter identity changed');
    if (digest(sourceFiles(pin.source_root)) !== digest({ files: pin.files, relay_path: pin.relay_path, engine_path: pin.engine_path }))
        byteBlocked('Pinned Byte source changed, added or removed files');
    return pin;
}
export function doctorByteSource(root) { try {
    const pin = readByteSource(root);
    return { state: 'ready', pin_sha256: digest(pin), source_commit: pin.source_commit, source_root: pin.source_root, engine_path: resolve(pin.source_root, pin.engine_path), relay_path: resolve(pin.source_root, pin.relay_path) };
}
catch (error) {
    return { state: 'blocked', reason: error instanceof Error ? error.message : String(error), recovery: 'Explicit byte-source bind or compare-and-swap upgrade required; doctor does not write' };
} }
//# sourceMappingURL=byte-source.js.map