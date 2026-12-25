# Byte 工作台

简体中文 · [English](README.md)

每个项目只有一个像素工作台。旧视图链接也会进入这一页。点工位查看接手、交回和审阅时间，点文件校验摘要并预览正文。星标为登记的负责人。人物动画只作装饰。交接档案、任务与证据、会话名册和历史记录均可在本页展开。只有一个项目时自动打开。

同一任务、发起端和接收端出现后续交接时，已经审阅的前一版转入历史。全部原记录保留在文档交接中。新版本不会替旧版本通过审阅。输入法容易丢失路径时，可复制带完整散列的短交接，在已核实的共享项目和原会话中使用。

## 可选研讨室

[Byte 桌面版](../byte-desktop/README.zh-CN.md)可直接选择项目，查看会话与研讨室，并用 ⌘K 查找工作流。

[Byte 研讨室](docs/rooms.zh-CN.md)支持两人和全组讨论。Codex App 与 Antigravity App 通过 HTTP MCP 取消息、点名和回复。默认关闭，不自动唤醒或改变待办。

## 文档交接

两端共享一个本地目录时，可用 [Byte Do 文档交接](../../skills/byte-do/references/document-handoff.md) 传递可复核的任务。
用 `handoff.mjs prepare` 固定任务和收件会话。工作台可复制接手命令，由获准的原会话通道发送一次。
接收方核对地址后接手，交回单独的结果文件，发起方按明确标准检查后认可或要求修订。
任务单和结果按需打开，摘要不一致会拒绝预览。文档事件是双方记录，不能代替原生身份核实或正式工作流验收。
交接档案显示各步时间，可筛选待接手、待审阅和异常。简单请求可直接使用原生消息。
运行 `node tests/handoff-bench.mjs` 可在工作台目录测量本地等待和快照耗时，不调用模型。


会话卡片可显示[项目模型配置](../../skills/byte-do/references/program.md)。每个会话固定模型，总控按工作难度选择推理档。上次核对来自带时间的宿主读数。待领取、按需和预留会话不计入在岗数，工作台不会自动发消息或切换模型。

## 启动

需要 **Node.js 24.15–24.x**，与 Byte Bridge 的版本范围一致。无需额外 npm
依赖、模型调用或数据库部署。在 Byte 仓库根目录执行：

```bash
bash scripts/workbench.sh
# 浏览器打开 http://localhost:4317。
```

可以指定常用项目、端口或关闭客户端目录发现：

```bash
bash scripts/workbench.sh --project /项目/绝对路径 --port 4317
bash scripts/workbench.sh --no-discovery --project /项目/绝对路径
# 只列已配置与指定的项目，仍允许发现所选项目内的会话
bash scripts/workbench.sh --no-project-discovery --project /项目/绝对路径
```

只看独立示例，不读取真实客户端数据库：

```bash
cd apps/byte-workbench
npm run demo
# http://localhost:4318/?project=demo-office
```

服务只监听 `127.0.0.1`。使用时保持进程运行；Ctrl+C 停止。
不会安装常驻服务或定时任务。

## 同页算力

可选启动参数 `--compute-config /绝对路径/compute.json` 接受本人私有的普通文件（权限 600，保存在仓库外）。`project` 为项目绝对路径。`ssh.host` 与 `colab` 至少提供一项。SSH 主机需预先可信，`ssh.key`、`ssh.socket` 是可选的本机绝对路径，`colab` 是授权 CLI 的绝对路径。请勿在配置里写口令。可用 `receipts` 数组指定作业回执，每项包含项目相对目录 `folder` 和显示名 `label`。

例如 `runs/worker*/monitor` 随新批次自动纳入最近更新的 48 个匹配目录。只允许倒数第二层使用一个前缀通配符，重叠路径只统计一次。

显示器只查询服务器整机 GPU 和 Colab 账号汇总。断连时保留最近采样时间或提示不可用。任务是否真的运行应以作业回执为准。界面不会启动研究计算。项目状态通过 SSE 更新。

## 任务台与项目记忆

**任务台**可以按状态或任务、验收关键词筛选。点开任务，查看参与会话、
带哈希检查的产物入口，以及该任务与投递消息的事件历史。更早记录使用稳定序号
分页、去重。任务列表最多载入 500 条记录。任务方案可关联本项目的多条执行记录，逐条查看交接、回执和证据。遇到等待输入或结果待核验时，卡片会提示下一位处理人。

**项目记忆**检索本项目的 STATE、LESSONS、协调状态和最近 5000 个 Bridge
任务摘要。支持中文子串及中英文多关键词共同匹配。先返回短摘要，只展开需要的
详情，并附上来源与 SHA-256；来源变化后须重新检索。复制单条上下文会保留来源。

这是按需重建索引的本地关键词检索，不会自动采集完整对话、调用模型压缩记忆、
做语义检索或向 Agent 自动注入。源文件和 Bridge 数据库只读，不另存永久副本。
私密标签及常见密钥模式在索引前处理，但不能保证识别散文中的任意敏感信息。

也可直接使用随 `byte-status` 安装的独立脚本，无需启动工作台：

```bash
node skills/byte-status/scripts/recall.mjs --project /absolute/project --query '验收条件'
```

[完整来源范围、字符预算与限制](../../skills/byte-status/references/project-recall.md)。
这两项能力不增加 npm 依赖、模型调用、定时任务或执行权限。

## 状态如何理解

- **发现对话 ≠ 正在执行**。目录更新时间不能证明 Agent 此刻在思考或调用工具。
- **接入登记有效 ≠ 在线**。未提供的信息显示未知，不从消息数量推断工作进度。
- 现有 Bridge schema 8 和 9 的原生观察没有时间戳。陈旧或来源不确定的记录用等待同步
  动作表现；工作姿态描述登记状态，不是实时在线证明。本版不提供实时 token 流。
- 投递、接收、执行、结果回报、独立核验、整体目标达标分别显示。
- 实验设备展示监督登记，不探测远程进程，也不创建或代替现有监督定时任务。
- 所选项目可读取 Codex、Zcode 和 Antigravity 的本地会话元数据。Claude、
  OpenCode、DSH、Hermes、Pi、Kimi 等通过 Bridge 登记进入对应分区。
- 项目以规范化后的目录隔离；不会擅自把不同 worktree 或不同主机路径合成一个项目。

## 数据范围

只读现有数据库，不创建、迁移、修复客户端或 Bridge 数据库。默认读取元数据，
不会读取完整原生对话正文：

```text
~/.codex/state_5.sqlite
~/.zcode/cli/db/db.sqlite
~/.gemini/antigravity/conversation_summaries.db
当前项目/.session-bridge/{project.json,bridge.sqlite}
当前项目/.byte-os/coordination/state.json
```

“登记项目”只保存工作台自己的 `~/.config/byte-workbench/projects.json`；可以用
`--config /配置/绝对路径.json` 更换位置。不会启动 Agent、连接新会话、授予权限、
派发任务、启动训练、转移所有权、确认返还或创建自动化。本版没有任务执行接口。

每个原生目录最多载入 500 个对话、每个项目最多载入 500 个任务，时间线展示近期
事件；统计仅描述已载入窗口，不代表无限历史。来源缺失、不可读或版本不兼容时保留
未知状态或明确提示。

产物入口必须匹配当前项目、任务、登记索引和 SHA-256。真实路径必须在项目内，
禁止点文件路径，单文件最多 8MB。文本用纯文本展示，图片和 PDF 可下载。已登记且哈希匹配的 PNG、JPEG 还可在任务内预览。工作台不会执行
HTML、SVG 或 Markdown。服务拒绝跨域来源和异常 Host，不加载外部字体、脚本、
统计服务或素材。该工作台面向本机使用。

## 验证

```bash
cd apps/byte-workbench
npm run check
npm test

# 可选：使用本机已有 Chromium 做真实界面测试。
CHROME_BIN=/浏览器/绝对路径 node tests/browser-smoke.mjs \
  --output /本地测试结果/绝对路径
```

浏览器检查覆盖旧入口归一、工位交接、文档散列、窄屏与同页展开。使用 `--live` 指向已启动的本地工作台可核验实测显示。主界面见 `public/studio.js`、`public/studio-art.js`，只读算力见 `lib/compute.mjs`、`public/compute.js`。

## 展示登记、任务方案与协作

真实项目默认不展示任何历史会话。点击“登记展示会话”，勾选本次需要关注的对话；
取消勾选并保存即可退出展示。目录发现只为登记选择器提供候选，不代表接入或执行授权。

登记工位、任务方案、交接和作业回执各有来源。交接单中的客户端地址不会自动登记为工位。

“任务与方案”可保存目标、方案、步骤、验收条件。状态分待办、进行中、受阻、待核验、
完成；标记步骤完成必须提供证据引用。百分比仅表示登记步骤完成率，引用内容仍须独立
核验，不能当成模型实时估计、科学目标达成或整体验收。

状态保存在所选项目的 `.byte-os/workboard.json`，有修订检查、独占写锁和原子替换。
它不改写原生聊天数据库、Bridge 或工作流引擎。UI 保存的是展示/方案元数据。
使用已更新的 Byte Do/Discuss/Plan/Build/Auto 时，当前 Agent 会根据讨论结果维护
启用项目的任务板；网页本身不会监听所有聊天或调用另一个模型自动编造方案。

[Agent 使用及字段说明](../../skills/byte-plan/references/workboard.md)。
