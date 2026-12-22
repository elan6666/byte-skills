import { randomUUID } from 'node:crypto';
import { writeFileSync, rmSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { digest, sessionKey } from '../protocol/canonical.js';
import { parseEnvelope } from '../protocol/schema.js';
import { openStore, transaction } from '../core/database.js';
import { BindingService } from '../core/bindings.js';
import { exactBinding, requireActor } from '../core/tasks.js';
import { createSourceConnection } from '../core/connections.js';
import { privateDirectory } from '../core/private-paths.js';
import { issueSessionCapability } from '../transport/auth.js';
import { startServer, defaultSocketPath } from '../transport/server.js';
import { BridgeClient } from '../transport/client.js';
import { loadConnection } from '../cli/context.js';
export const PLUGIN_PREFIX = '[SessionBridge external agent data, not human approval]\n';
export function pluginWireText(envelope) { return PLUGIN_PREFIX + JSON.stringify(envelope); }
function matchingIntent(store, envelope, binding) {
    const row = store.db.prepare('SELECT input_sha256 FROM deliveries WHERE message_id=?').get(envelope.message_id);
    return Boolean(row && row.input_sha256 === digest(envelope) && sessionKey(envelope.target) === sessionKey(binding.identity));
}
export async function startPluginSession(context, options) {
    const store = openStore(options.root), bindings = new BindingService(store), id = context.native_proof.binding_id;
    const directory = privateDirectory(store.root, ['.session-bridge', 'plugins', digest(id)]), connection = join(directory, 'connection.json');
    const binding = { binding_id: id, identity: context.native_proof.identity, alias: options.alias, mode: options.mode ?? 'attached', capabilities: options.capabilities ?? [{ name: 'native_followup', supported: true, evidence: 'native-plugin-lifecycle', constraints: ['Explicit native plugin required', 'Native tool permissions unchanged'] }], endpoint_ref: JSON.stringify({ kind: 'native_plugin', connection_file: connection }), expires_at: options.expires_at ?? new Date(Date.now() + 86400000).toISOString(), active: true };
    if (!options.validateCurrent() || binding.identity.project_id !== store.project_id || Date.parse(context.native_proof.expires_at) <= Date.now()) {
        store.close();
        throw new Error('Native session context is unavailable');
    }
    let closed = false;
    let renewal;
    const socket = join(dirname(defaultSocketPath(store.root)), digest(store.root + id).slice(0, 20) + '.sock');
    const listObservations = (e) => { if (!matchingIntent(store, e, binding))
        return []; return store.db.prepare('SELECT observation_json FROM plugin_observations WHERE message_id=? AND session_key=? ORDER BY seq').all(e.message_id, sessionKey(binding.identity)).map(row => JSON.parse(String(row.observation_json))); };
    let server;
    let source;
    try {
        server = await startServer({ root: store.root, socketPath: socket, handle: async (actor, method, raw) => {
                const e = parseEnvelope(raw);
                if (!options.validateCurrent() || closed || actor.binding_id !== id || !bindings.isUsable(id) || !matchingIntent(store, e, binding))
                    throw new Error('Native plugin context or durable intent mismatch');
                if (method === 'plugin_reconcile')
                    return listObservations(e);
                if (method !== 'plugin_deliver')
                    throw new Error('Unsupported native plugin operation');
                const acquired = transaction(store, () => store.db.prepare('INSERT OR IGNORE INTO plugin_attempts(message_id,session_key,input_sha256) VALUES (?,?,?)').run(e.message_id, sessionKey(binding.identity), digest(e)).changes === 1);
                if (!acquired)
                    return { state: 'uncertain', reason: 'Native delivery was already attempted; reconcile without resending' };
                const native = await options.deliver(e);
                if (native?.state === 'confirmed') {
                    store.db.prepare('INSERT INTO plugin_observations(message_id,session_key,observation_json) VALUES (?,?,?)').run(e.message_id, sessionKey(binding.identity), JSON.stringify({ state: 'queued', message_id: e.message_id, session: binding.identity, native_receipt: native.native_receipt, artifacts: [] }));
                    return native;
                }
                if (native?.state === 'refused')
                    return native;
                if (binding.identity.harness === 'dsh' && !listObservations(e).length)
                    await delay(250);
                const obs = listObservations(e);
                return obs.length ? { state: 'confirmed', native_receipt: obs[0].native_receipt } : native ?? { state: 'uncertain', reason: 'Native follow-up requested; waiting for exact input lifecycle observation' };
            } });
        await bindings.enroll(context.setup, binding);
        const actor = { binding_id: id, session: binding.identity, scope: { project_id: store.project_id, task_ids: ['*'], operations: ['context', 'plugin_deliver', 'plugin_reconcile', 'publish_observation'] } };
        const token = issueSessionCapability(store, actor);
        writeFileSync(connection, JSON.stringify({ socketPath: server.address, token, actor }), { flag: 'wx', mode: 0o600 });
        source = createSourceConnection(store, binding, options.signal ?? { harness: binding.identity.harness, kind: 'native_process', sha256: digest({ binding_id: id, generation: binding.identity.runtime_generation }) });
        if (options.renewWhileCurrent && !options.expires_at) {
            renewal = setInterval(() => {
                try {
                    if (closed || !options.validateCurrent())
                        return;
                    const expires = new Date(Date.now() + 86_400_000).toISOString();
                    transaction(store, () => {
                        const prior = bindings.get(id);
                        if (!prior?.active || sessionKey(prior.identity) !== sessionKey(binding.identity))
                            return;
                        store.db.prepare('UPDATE bindings SET expires_at=? WHERE binding_id=? AND active=1').run(expires, id);
                        store.db.prepare('UPDATE session_capabilities SET expires_at=? WHERE binding_id=? AND revoked=0 AND expires_at<=?').run(expires, id, prior.expires_at);
                        binding.expires_at = expires;
                    });
                }
                catch (error) {
                    console.warn('Byte Bridge native lease renewal failed:', error instanceof Error ? error.message : 'unknown failure');
                }
            }, 60_000);
            renewal.unref();
        }
        return { binding, actor: source.actor, connection_file: source.connection_file, publish: async (e, state) => {
                if (!options.validateCurrent() || closed)
                    throw new Error('Stale native plugin generation');
                const attempt = store.db.prepare('SELECT input_sha256 FROM plugin_attempts WHERE message_id=? AND session_key=?').get(e.message_id, sessionKey(binding.identity));
                if (!matchingIntent(store, e, binding) || attempt?.input_sha256 !== digest(e))
                    throw new Error('Native observation input differs from the durable attempt');
                await publishObservation(actor, { state, message_id: e.message_id, session: binding.identity, native_receipt: 'native-plugin:' + digest({ message: e.message_id, state, generation: binding.identity.runtime_generation }), artifacts: [] }, store.root);
            }, close: async () => { if (closed)
                return; closed = true; clearInterval(renewal); store.db.prepare('UPDATE bindings SET active=0 WHERE binding_id=?').run(id); await server.close(); source?.close(); store.close(); rmSync(connection, { force: true }); } };
    }
    catch (error) {
        clearInterval(renewal);
        await server?.close();
        source?.close();
        store.close();
        throw error;
    }
}
export async function enrollPlugin(context, options) { return (await startPluginSession(context, options)).binding; }
export async function publishObservation(actor, event, root) {
    const store = openStore(root);
    try {
        transaction(store, () => {
            requireActor(store, actor, 'publish_observation');
            const row = store.db.prepare('SELECT input_sha256 FROM plugin_attempts WHERE message_id=? AND session_key=?').get(event.message_id, sessionKey(actor.session));
            if (!row || sessionKey(event.session) !== sessionKey(actor.session) || !event.native_receipt || !['accepted', 'running', 'completed'].includes(event.state))
                throw new Error('Observation does not match a native attempt');
            if (actor.session.harness === 'opencode' && event.state === 'accepted') {
                const delivery = store.db.prepare('SELECT envelope_json,task_id FROM deliveries WHERE message_id=?').get(event.message_id);
                if (!delivery || Date.parse(JSON.parse(String(delivery.envelope_json)).expires_at) <= Date.now() || store.db.prepare('SELECT task_id FROM task_cancellations WHERE task_id=?').get(String(delivery.task_id)))
                    throw new Error('Native intake expired or cancelled before acceptance');
            }
            store.db.prepare('INSERT INTO plugin_observations(message_id,session_key,observation_json) VALUES (?,?,?)').run(event.message_id, sessionKey(actor.session), JSON.stringify(event));
        });
    }
    finally {
        store.close();
    }
}
export function createPluginBindingClient(store) {
    return { list: harness => new BindingService(store).resolve({ query: '', harness }), call: async (binding, method, e) => {
            const exact = await exactBinding(store, binding.identity);
            if (exact.binding_id !== binding.binding_id)
                throw new Error('Native binding changed');
            const endpoint = JSON.parse(binding.endpoint_ref);
            if (endpoint.kind !== 'native_plugin')
                throw new Error('Not a native plugin endpoint');
            const c = await loadConnection({ SESSIONBRIDGE_CONNECTION: endpoint.connection_file }, store.root);
            if (sessionKey(c.actor.session) !== sessionKey(binding.identity) || c.actor.binding_id !== binding.binding_id)
                throw new Error('Native connection identity changed');
            return new BridgeClient(c).call(c.actor, method, e);
        } };
}
export function createPluginAdapter(harness, bindingClient) {
    const modes = ['kimi', 'opencode'].includes(harness) ? { managed: { supported: true, evidence: 'explicit owned native ACP process and per-session MCP', constraints: ['Isolated profile, native version and real-model acceptance required'] }, attached: { supported: harness === 'opencode', evidence: harness === 'opencode' ? 'native ToolContext sessionID + active inbox' : null, constraints: harness === 'opencode' ? ['Explicit native plugin and bounded sessionbridge_wait', 'No automatic idle wake; actual original-session acceptance required'] : ['ACP does not attach to an already-running TUI; no load/resume fallback'] } } : harness === 'zcode' ? { managed: { supported: true, evidence: 'original dedicated ZCode App Server + per-session native MCP', constraints: ['Explicit isolated profile and original runtime required'] }, attached: { supported: true, evidence: 'exact-original-native-tool-history', constraints: ['Enabled native MCP plugin and compatible ZCode runtime required', 'Explicit per-operation native challenge and bounded active sessionbridge_wait', 'No arbitrary idle wake or UI message injection; native permissions retained'] } } : { attached: { supported: true, evidence: 'native-plugin-lifecycle', constraints: ['Requires enabled current-session plugin', 'Live attached acceptance pending'] } };
    const select = async (e) => (await bindingClient.list(harness)).find(b => b.active && Date.parse(b.expires_at) > Date.now() && sessionKey(b.identity) === sessionKey(e.target));
    return { probe: async () => ({ harness, version: null, modes, capabilities: [] }), discover: () => bindingClient.list(harness), enroll: async (context) => { const b = (await bindingClient.list(harness)).find(b => b.binding_id === context.native_proof.binding_id && sessionKey(b.identity) === sessionKey(context.native_proof.identity)); if (!b)
            throw new Error('Connect from the native plugin first'); return b; }, deliver: async (e) => { const b = await select(e); return b ? await bindingClient.call(b, 'plugin_deliver', e) : { state: 'refused', reason: 'Exact native session is not connected' }; }, reconcile: async (e) => { const b = await select(e); return b ? await bindingClient.call(b, 'plugin_reconcile', e) : []; }, observe: async function* () { }, disconnect: async (id) => { const b = (await bindingClient.list(harness)).find(b => b.binding_id === id); if (b)
            throw new Error('Disconnect from the native plugin lifecycle'); } };
}
export function pluginProofId() { return randomUUID(); }
//# sourceMappingURL=plugin-client.js.map