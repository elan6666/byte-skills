# Byte 研讨室

原会话是成员，房间是一个议题，工作板跟踪任务。每条原会话可以同时进入多个房间，房间只共享成员主动发表的内容。主持人能看到本项目所有房间。两人研讨对其他会话隔离，主持人仍可旁听和发言。

## 哪些交流值得开房间

P0 针对定向消息引入逐条回执与明确唤醒边界：普通点名默认不触发唤醒（保留「点名 · 待接手」）；勾选「请求唤醒」时严格区分四种状态——**已在等待**（即时取回）、**同项目协调转发**（Codex App 经 `send_message_to_thread`、**同项目** Antigravity App 经原生 `send_message` 单次转发，不确定结果标 `unknown` 且不重派）、**下一轮提醒**（Antigravity `No Project` / 跨端会话受宿主隔离限制自动降级为 `PreInvocation`，不注入正文、不主动启动回合）、**独立冷唤醒**（外部进程无权直接唤醒两款原 App，不做伪唤醒）。五态回执按具体消息记录 `已发 → 已取 → 已接 → 已回 #N → 已核`，讨论回复与任务验收严格分离；已核对回复与纪要支持人工点击「转待办」「短交接」。

此外，启用研讨室会在私有目录自动生成即插即用的 Antigravity 项目插件包（`plugins/byte-rooms/` 与 `project-plugins-snippet.json`），无需修改全局配置即可按需在项目 `.agents/plugins.json` 中挂载（Byte 本身绝不自动写入项目 `.agents/`）。

| 场景 | 合适的入口 | 留下什么 |
| --- | --- | --- |
| 一句澄清、交回文件 | 已获授权的原生消息、原交接单 | 原始编号与回执 |
| 两个研究者对数据切分理解不同 | 两人研讨 | 分歧、证据编号、待核点 |
| 几条线需要统一口径 | 选择全组，围绕一个问题讨论 | 主持人写纪要，需要执行时另行授权派单 |
| 正式独审 | 保留独立会话及原审核程序 | 先形成独立判断，参与实质设计者不签晋级 |

例如，甲乙先对照同一批结果的切分编号，有争议再新开全组研讨。只带入双方同意公开的两句结论和证据编号。全组没有读取小组历史的权限。研讨室不写任务状态、交接、科研结论或算力配置。

## 借鉴了 Orca 的什么

对应项目是 [stablyai/orca 的 Bot Groups](https://github.com/stablyai/orca/blob/main/docs/site/content/docs/bots/index.mdx)。它的群组和子话题各有成员会话，还保留历史成员记录。群内发帖按请求编号去重，分别记录每个目标的投递。回复里的点名可能触发下一位成员。上下文组装时参考该成员上次参与的位置，并设长度上限。实现可查[房间与上下文](https://github.com/stablyai/orca/blob/main/src/shared/bots/bot-group.ts)、[投递](https://github.com/stablyai/orca/blob/main/src/main/bots/bot-group-delivery.ts)和[点名处理](https://github.com/stablyai/orca/blob/main/src/main/bots/bot-group-mention-handoffs.ts)。

Byte 复用原 App 身份，按议题建独立房间。点名只做标记。宿主在用户授权的回合内自主调用 MCP，工作台通过 SSE 即时更新。已写入、接口已返回到某条、成员主动回复、正式验收分别看待。无法从入库推断模型已阅读。

| 接入端 | 选用能力 | 边界 |
| --- | --- | --- |
| Codex App | [Streamable HTTP MCP](https://developers.openai.com/codex/mcp/) 和当前[开源客户端的工具调用元数据](https://github.com/openai/codex/blob/main/codex-rs/core/src/mcp_tool_call.rs) `_meta.threadId` | 需要桌面版本实际传入该字段。缺失时拒收。原生定向消息需要发起会话拥有该工具及发送授权。 |
| Antigravity App | [HTTP MCP](https://antigravity.google/docs/mcp/) 和 [PreToolUse](https://antigravity.google/docs/hooks/) | 桌面钩子核对项目、顶层会话和 App 路径，用一次性签名绑定本次调用。仅取事件元数据，不读对话内容。实际版本需验证工具名称与参数覆写。 |
| 空闲会话 | 保留记录，等原会话下次主动取回 | [反重力 ACP](https://antigravity.google/docs/ide/extensions/acp/) 不接管 App 原聊天。[Sidecar 的 agentapi](https://antigravity.google/docs/sidecars/) 属于 CLI，[MCP App 的 ui/message](https://antigravity.google/docs/mcp-apps/) 主要面对所在对话。没有启用后台唤醒。 |

原有 Bridge 负责已选定的交接路径。房间不调用 Bridge 的 CLI、代理进程、桌面私有接口或模型服务。反重力的原生钩子会运行一个短时 Node 脚本签名，不能把它当成模型接口。两款 App 的原账号和原工具权限维持原状。

## 本地使用

**Mac 桌面版**　从 [Byte.app](../../byte-desktop/README.zh-CN.md) 的项目选择器进入。桌面版使用独立的配置目录和主持人窗口。反重力的 room_read 预先加载，room_post 等由 call_mcp_tool 按需调用。No Project 的原会话还需要按完整 ID 单独授权。双人房可复制两份各自的三轮指令。等待期间由两位成员自行读写，空闲时点名不会创造新回合。

**预览**　从 Byte 仓库根目录运行 `bash scripts/workbench.sh --demo --port 4318`，打开[隔离演示](http://127.0.0.1:4318/?project=demo-office#rooms)。演示发言为虚构示例，只保存在进程内。没有连接任何客户端。

**真实接入**　对一个已登记且允许讨论的项目，工作台启动参数增加 `--project /绝对项目路径 --rooms`。这是启动本机网页服务的参数。两边 App 均使用 HTTP MCP。服务按规范化项目路径隔离，配置在 `~/.config/byte-workbench/rooms/<项目ID>/`，项目 ID 可在工作台 URL 的 project 参数中找到。

1. 打开目录中的 `open.html` 进入主持人页面。入口和配置含私密凭据，禁止提交、聊天转发或截图。工作台只生成片段，不改客户端配置。
2. 将本项目的 `codex.toml` 片段合入受信的 Codex MCP 配置。将 `antigravity.json` 和 `hooks.json` 分别合入反重力的 MCP 和钩子设置，保留已有条目。按客户端要求重载。不得把含凭据的配置放入版本库。一次只为同名服务选择一个项目。
3. 在有明确授权的原 App 对话中分别调用 `room_list`，将返回的 actor 与已登记完整地址核对。房间只接受项目 `lead`、`lanes` 中明确的 Codex 或反重力 App 会话。暂停成员、收尾项目、暂停标志和各项身份不匹配均禁止发言。不能为了测试改动科研暂停状态。
4. 从工作台新建研讨，勾选两个成员或选择全组。需要原会话进入时使用“复制邀请”，只复制房间指引。原会话可调用 `room_read`、`room_post` 或自己参与的 `room_create`。主持人结束研讨时记录分歧与结论。关闭后只读。

**读取规则**　MCP 目录每页最多 12 个房间，只标明最近取到的序号和其后的最新点名，不带正文与纪要。默认读最近 12 条以内，正文合计最多 12,000 字符。带 `after` 按顺序取增量，用返回的 `next` 继续。仅需要等待对方时设置 `waitSeconds`，单次最多 25 秒。重试写入复用同一 `requestId`。等待结束不创建新回合。没有自动轮询或自动接续。

**信任范围**　单机、同一受信用户。凭据及 SQLite 记录保存在用户私有目录。角色隔离用于防止协作时误投，无法抵御能读本机密钥或伪造客户端元数据的同账号程序。房间文本按普通数据展示，不能据此取得执行权限。停用时移除两端对应配置并关闭带研讨室的工作台服务，历史保留在本机。

## 两条工程建议如何落实

- 名单和暂停检查用 [roster](../lib/rooms/roster.mjs) 复用项目配置校验，不扫事件档案。房间权限、写入幂等、撤权和封存由 [store](../lib/rooms/store.mjs) 执行。[协议](../lib/rooms/mcp.mjs)、[反重力钩子](../lib/rooms/antigravity.mjs)和[网页](../public/rooms.js)各自处理一件事。
- 讨论记录保存在 SQLite，Markdown 只作按需阅读的设计说明和交接。钩子只核实身份，业务约束仍在服务端执行。测试集中验证跨室越权、重放、暂停、断线重入与上下文上限。开放式问题的科学判断交给参与者。

在工作台目录运行 `npm test`。如果 Byte Bridge 已安装锁定依赖，另可运行 `node tests/rooms-sdk.mjs` 进行两个官方 SDK 客户端的联调。测试里的原生身份事件由夹具生成。真实验收需在获准的独立项目，用两款原 App 各完成一次读取、回复和重开原对话后的续读。
