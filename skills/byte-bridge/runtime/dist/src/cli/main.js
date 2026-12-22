#!/usr/bin/env node
import { pathToFileURL } from 'node:url';
import { resolve, relative } from 'node:path';
import { readFile } from 'node:fs/promises';
import { existsSync, realpathSync } from 'node:fs';
import { z } from 'zod';
import { BridgeError } from '../protocol/errors.js';
import { initProject } from './init.js';
import { openStore } from '../core/database.js';
import { BindingService } from '../core/bindings.js';
import { listSessions } from './sessions.js';
import { currentContext, loadConnection } from './context.js';
import { parseRequest } from './request.js';
import { BridgeClient } from '../transport/client.js';
import { connectionInstructions } from './connect.js';
import { checkRuntime } from './runtime.js';
import { runDaemon } from './daemon.js';
import { connectCodex } from '../adapters/codex/connect.js';
import { planInstall, HARNESSES } from '../install/plan.js';
import { applyInstall } from '../install/apply.js';
import { removeInstall } from '../install/remove.js';
import { executeNativeAction } from '../return/native-action.js';
import { runWithReceipt } from './run-with-receipt.js';
import { describeContracts } from './command-contracts.js';
import { runInputSchema, parseReportInput } from '../protocol/command-inputs.js';
import { setupProject } from './setup.js';
import { serviceStatus, stopService } from './service.js';
import { pinByteSource } from '../workflows/byte-source.js';
import { byteDoctor, byteImportRequest } from './byte.js';
import { interactiveWizard } from './wizard.js';
import { collaborationPreflight } from './preflight.js';
import { quickCommand, stopHub } from './quick.js';
import { inboxCommand } from './inbox.js';
const help = `会桥 / SessionBridge —— 快速模式（推荐）
  say <目标> \"消息\" [--wait=秒] [--json]  直接投递一句话并等待回复（零配置，hub 常驻）
  receipt <投递编号>                   只读核对投递、收件和最终回复
  inbox bind|post|wait|reply|receipt|detach --stdin  八类原会话协作收件箱
  ls [关键词] [--json]                列出 Codex 线程与已连接会话
  tail <目标> [N]                     查看该对话最近 N 条回复
  stop                                停止本机 hub（等价 service stop）

进阶 / 兼容模式
  setup --harness codex --with zcode --project PATH  初始化、安装、启动有界服务并连接当前原会话
  service status|stop --project PATH   查看/关闭本工具拥有的服务
  init --project PATH                  初始化选定目录
  connect --harness codex --alias 名字 --project PATH
  context | sessions | status          查看来源、目标或任务状态
  preflight --harness NAME --with NAME,... --project PATH  只读检查 Bridge 接入路线与缺项
  wizard                              中文角色选择向导（不派任务）
  request --stdin --json               Skill/脚本通用入口
  byte-source --stdin                  显式固定本项目 Byte 源码；升级需旧 pin SHA
  byte-doctor                          只读检查 Byte 固定源和结构；不证明已 arm
  byte-import --stdin                  仅投递引擎已提交的原生交接
  describe --query CONTRACT --json      只读查看真实参数 schema 和结构示例
  delegate | supervise | return | recover | cancel --stdin
  report | acknowledge --stdin         产物回报与原主会话验收
  action --action-id TOKEN --stdin      原主会话执行核验/下一步
  run --stdin                         执行 argv 数组并保留运行收据
  host --harness zcode|kimi|opencode --stdin  显式启动独立 App Server/ACP 会话
  daemon start --project PATH           显式启动本项目服务，Ctrl-C 结束
  mcp --harness NAME --project PATH     stdio MCP（须可信来源）
  install --harness NAME --scope project --dry-run --project PATH
  install --harness NAME --scope project --project PATH
  uninstall --receipt PATH             仅移除本工具拥有且未被修改的条目
  doctor --project PATH                诊断；不改配置或重启应用
详细 JSON 示例见 README。CODEX_THREAD_ID 只用于匹配原生身份，不接受文本冒充来源。
`;
function inputJson(io, args) { if (!args.includes('--stdin'))
    throw new BridgeError('stdin_required', '此命令需要 --stdin JSON', '不要把 JSON 插值成 shell 命令', 4); try {
    return z.record(z.string(), z.unknown()).parse(JSON.parse(io.stdin));
}
catch {
    throw new BridgeError('invalid_json', '输入不是一个有效 JSON 对象', '通过标准输入发送一个对象', 4);
} }
export async function runCli(argv, io) {
    try {
        checkRuntime(process.version);
        const [command, ...args] = argv;
        if (!command) {
            if (io.isTTY)
                return interactiveWizard(process.cwd());
            io.stdout(help + '非交互环境需要明确命令。\n');
            return 4;
        }
        if (command === '--help' || command === 'help') {
            io.stdout(help);
            return 0;
        }
        if (command === 'say' || command === 'ls' || command === 'tail' || command === 'receipt')
            return await quickCommand(command, args, io);
        if (command === 'inbox')
            return await inboxCommand(args, io);
        if (command === 'stop')
            return stopHub(io);
        const supported = ['say', 'ls', 'tail', 'stop', 'init', 'sessions', 'context', 'connect', 'daemon', 'request', 'delegate', 'supervise', 'return', 'recover', 'cancel', 'status', 'report', 'acknowledge', 'action', 'run', 'mcp', 'wizard', 'install', 'uninstall', 'doctor', 'host', 'describe', 'byte-source', 'byte-doctor', 'byte-import', 'setup', 'service', 'preflight'];
        if (!supported.includes(command))
            throw new BridgeError('invalid_command', '未知命令', '运行 session-bridge --help', 2);
        let root = process.env.SESSIONBRIDGE_PROJECT ?? process.cwd(), dryRun = false, query = '', harness, profile, alias = 'codex', scope = 'project', receipt, actionId, taskId, withHarnesses = [];
        for (let i = 0; i < args.length; i++) {
            const a = args[i];
            if (['--project', '--query', '--harness', '--profile', '--alias', '--scope', '--receipt', '--action-id', '--task', '--with'].includes(a)) {
                const v = args[++i];
                if (!v || v.startsWith('--'))
                    throw new BridgeError('missing_value', '选项缺少值', '运行 --help 核对用法', 4);
                if (a === '--project')
                    root = resolve(v);
                else if (a === '--query')
                    query = v;
                else if (a === '--harness')
                    harness = v;
                else if (a === '--profile')
                    profile = v;
                else if (a === '--alias')
                    alias = v;
                else if (a === '--scope')
                    scope = v;
                else if (a === '--receipt')
                    receipt = v;
                else if (a === '--action-id')
                    actionId = v;
                else if (a === '--with')
                    withHarnesses = v.split(',');
                else
                    taskId = v;
            }
            else if (a === '--dry-run')
                dryRun = true;
            else if (!['--stdin', '--json'].includes(a) && !(command === 'daemon' && a === 'start') && !(command === 'service' && ['status', 'stop'].includes(a)))
                throw new BridgeError('invalid_option', '未知选项：' + a, '运行 --help', 4);
        }
        root = resolve(root);
        const print = (v) => io.stdout(JSON.stringify(v) + '\n');
        if (command === 'preflight') {
            if (args.includes('--stdin') || dryRun)
                throw new BridgeError('invalid_option', 'preflight is read-only and accepts no stdin or dry-run', 'Select --harness, --with, optional exact --query, and --project', 4);
            print(await collaborationPreflight(root, { harness: harness ?? 'codex', withHarnesses, query }));
            return 0;
        }
        if (command === 'setup') {
            const result = await setupProject(root, { harness: harness ?? 'codex', withHarnesses, dryRun, input: args.includes('--stdin') ? inputJson(io, args) : {} });
            print(result);
            return ['planned', 'ready'].includes(result.state) ? 0 : 3;
        }
        if (command === 'service') {
            const actions = args.filter(a => ['status', 'stop'].includes(a));
            if (actions.length !== 1)
                throw new BridgeError('service_action_required', '需要唯一的 service status 或 service stop', '运行 --help 核对用法', 4);
            const state = await serviceStatus(root);
            print(actions[0] === 'stop' ? (dryRun ? { state: 'planned', action: 'stop', service: state } : await stopService(root)) : state);
            return 0;
        }
        if (command === 'byte-source') {
            print(pinByteSource(root, inputJson(io, args), dryRun));
            return 0;
        }
        if (command === 'byte-doctor') {
            const result = await byteDoctor(root);
            print(result);
            return result.state === 'ready' ? 0 : 3;
        }
        if (command === 'describe') {
            if (args.includes('--stdin'))
                throw new BridgeError('invalid_option', 'describe 只读取参数定义，不接收执行请求', '使用 --query CONTRACT --json；实际操作通过对应命令提交', 4);
            print(describeContracts(query));
            return 0;
        }
        if (command === 'init') {
            print(await initProject(root, { dryRun }));
            return 0;
        }
        if (command === 'wizard') {
            if (!io.isTTY)
                throw new BridgeError('tty_required', '选择向导需要交互终端', '自动化请使用 request --stdin --json', 4);
            return interactiveWizard(root);
        }
        if (command === 'install') {
            const plan = await planInstall({ harness: harness ?? '', scope: scope, targetRoot: root });
            if (dryRun) {
                print({ state: plan.conflicts.length ? 'needs_input' : 'planned', dry_run: true, harness: plan.harness, scope: plan.scope, files: plan.files.map(f => ({ path: f.path, before_sha256: f.before_sha256 })), config: plan.config ? { path: plan.config.path, key: plan.config.key + '.sessionbridge' } : null, conflicts: plan.conflicts, next_steps: plan.next_steps });
                return plan.conflicts.length ? 4 : 0;
            }
            const r = await applyInstall(plan);
            print({ state: r.state, enabled: r.enabled, receipt_file: r.receipt_file, next_steps: r.plan.next_steps, conflicts: r.plan.conflicts });
            return r.state === 'needs_input' ? 4 : 0;
        }
        if (command === 'uninstall') {
            if (!receipt)
                throw new BridgeError('receipt_required', '需要安装收据文件', '提供 --receipt PATH', 4);
            const r = JSON.parse(await readFile(receipt, 'utf8'));
            print(await removeInstall(r));
            return 0;
        }
        if (command === 'doctor') {
            const checks = { node: process.version, supported_harnesses: HARNESSES, initialized: existsSync(resolve(root, '.session-bridge/project.json')), service: (await serviceStatus(root)).state, source: 'unavailable', mcp_note: '共享 Codex MCP 无法证明当前聊天时拒绝写入；使用原会话 CLI。' };
            if (checks.initialized) {
                const store = openStore(root);
                try {
                    checks.sessions = (await listSessions(new BindingService(store), { query: '' })).map(b => ({ alias: b.alias, harness: b.identity.harness, id_suffix: b.identity.native_session_id.slice(-6), mode: b.mode }));
                }
                finally {
                    store.close();
                }
                try {
                    checks.source = (await currentContext(process.env, root)).identity;
                    checks.source_state = 'authenticated';
                }
                catch (error) {
                    checks.recovery = error instanceof BridgeError ? error.recovery : '在原生会话连接并显式启动本项目服务';
                }
            }
            print(checks);
            return checks.initialized ? 0 : 3;
        }
        if (command === 'connect') {
            if ((harness ?? 'codex') === 'codex') {
                print(await connectCodex(root, alias));
                return 0;
            }
            print(connectionInstructions(harness));
            return 4;
        }
        if (command === 'host') {
            if (harness === 'kimi' || harness === 'opencode') {
                const { runAcpHost } = await import('../adapters/acp/command.js');
                await runAcpHost(root, harness, inputJson(io, args), io.stdout);
                return 0;
            }
            if (harness !== 'zcode')
                throw new BridgeError('unsupported_harness', 'host 支持 zcode App Server、kimi/opencode ACP', '其他应用使用已支持的原生接入入口', 3);
            const { runZCodeHost } = await import('../adapters/zcode/command.js');
            await runZCodeHost(root, inputJson(io, args), io.stdout);
            return 0;
        }
        if (command === 'mcp') {
            const { startMcp } = await import('../mcp/stdio.js');
            await startMcp({ harness: harness ?? 'codex', argv: ['--project', root] });
            return 0;
        }
        if (command === 'daemon') {
            if (!args.includes('start'))
                throw new BridgeError('explicit_start_required', '需要显式 daemon start', '运行 session-bridge daemon start --project PATH', 4);
            const daemon = await runDaemon(root);
            print({ state: 'running', socket: daemon.address });
            const stop = () => void daemon.close().then(() => { process.exitCode = 0; });
            process.once('SIGTERM', stop);
            process.once('SIGINT', stop);
            return 0;
        }
        if (command === 'sessions') {
            const store = openStore(root);
            try {
                print({ sessions: await listSessions(new BindingService(store), { query, harness, profile_id: profile }) });
            }
            finally {
                store.close();
            }
            return 0;
        }
        if (command === 'run') {
            const p = runInputSchema.parse(inputJson(io, args)), run = await runWithReceipt({ root, ...p });
            print({ identity: run.identity });
            const result = await run.completion;
            print(result);
            return result.exit_code === 0 ? 0 : 6;
        }
        const reportInput = command === 'report' ? parseReportInput(inputJson(io, args)) : undefined;
        const connection = await loadConnection(process.env, root), context = await currentContext(process.env, root), client = new BridgeClient(connection);
        if (command === 'byte-import') {
            const request = await byteImportRequest(root, connection.actor, inputJson(io, args));
            const result = await client.call(connection.actor, 'request', request);
            print(result);
            return ['needs_input', 'needs_selection'].includes(result.state) ? 4 : result.state === 'blocked' ? 3 : result.result?.delivery?.state === 'uncertain' ? 5 : 0;
        }
        if (command === 'context') {
            print(context);
            return 0;
        }
        if (command === 'status') {
            print(await client.call(connection.actor, 'get_task_status', taskId ? { task_id: taskId } : {}));
            return 0;
        }
        if (command === 'action') {
            if (!actionId)
                throw new BridgeError('action_id_required', '缺少稳定动作编号', '提供 --action-id TOKEN，原生历史需要包含此编号', 4);
            const store = openStore(root);
            try {
                const result = await executeNativeAction(store, connection.actor, inputJson(io, args), actionId), p = inputJson(io, args);
                io.stderr(result.marker + '\n');
                const reply = await client.call(connection.actor, 'acknowledge_task', { task_id: p.task_id, action: p.purpose === 'verification' ? 'verify' : 'continue', evidence_file: relative(root, result.file) });
                print({ evidence_file: relative(root, result.file), native_verification: 'pending_until_native_command_completes', result: reply });
            }
            finally {
                store.close();
            }
            return 0;
        }
        if (['report', 'acknowledge'].includes(command)) {
            print(await client.call(connection.actor, command === 'report' ? 'report_result' : 'acknowledge_task', reportInput ?? inputJson(io, args)));
            return 0;
        }
        if (command === 'supervise' && args.includes('--stdin')) {
            const p = inputJson(io, args);
            if ('run_file' in p) {
                print(await client.call(connection.actor, 'request_supervision', p));
                return 0;
            }
        }
        const p = inputJson(io, args), operation = command === 'request' ? p.operation : { cancel: 'cancel_pending', supervise: 'supervise', delegate: 'delegate', return: 'return', recover: 'recover' }[command];
        const request = parseRequest({ request_id: context.request_id, ...p, operation, ...(dryRun ? { dry_run: true } : {}) }), result = await client.call(connection.actor, 'request', request);
        print(result);
        return ['needs_input', 'needs_selection'].includes(result.state) ? 4 : result.state === 'blocked' ? 3 : result.result?.delivery?.state === 'uncertain' ? 5 : 0;
    }
    catch (error) {
        const e = error instanceof BridgeError ? error : new BridgeError('operation_failed', error instanceof Error ? error.message : '操作失败', '核对项目目录、输入格式和权限', 1);
        io.stderr(JSON.stringify({ error: { code: e.code, message: e.message, recovery: e.recovery } }) + '\n');
        return e.exitCode;
    }
}
if (process.argv[1] && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
    let stdin = '';
    if (process.argv.includes('--stdin'))
        for await (const chunk of process.stdin) {
            stdin += chunk;
            if (Buffer.byteLength(stdin) > 65536) {
                process.stderr.write('输入超过 64 KiB\n');
                process.exit(4);
            }
        }
    process.exitCode = await runCli(process.argv.slice(2), { stdin, stdout: s => process.stdout.write(s), stderr: s => process.stderr.write(s), isTTY: Boolean(process.stdin.isTTY) });
}
//# sourceMappingURL=main.js.map