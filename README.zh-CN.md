# Byte Skills

让多个 Agent 分工协作，按可复用的流程推进，每次交接都有证据可验。

[快速开始](#快速开始) · [本地演示](#byte-workbench) · [实际案例](#example) · [English](README.md)

[![Byte Skills 与工作台协作图，使用内置示例数据](assets/byte-workbench-hero.webp)](#byte-workbench)

## 快速开始

准备好 Git、Bash 和 Python 3，然后运行：

```bash
git clone https://github.com/elan6666/byte-skills.git
cd byte-skills
./install.sh --all
```

刷新客户端的技能列表，然后在 Codex 里试一句：

```text
$byte-do 实现这个改动，运行相关检查，把结果和证据给我看。
```

安装脚本会把 Byte 技能放进 `~/.agents/skills` 和 `~/.codex/skills`。不同客户端的调用方式可能不同。

<details>
<summary>其他客户端、跨会话协作与项目级安装</summary>

- 用 `./install.sh --target PATH` 指定技能目录。重装会替换同名 Byte 技能目录，请先备份本地定制。
- 跨会话派单使用 `./install.sh --all --bridge`。Bridge 需要 Node.js 24.15–24.x。见[连接指南](skills/byte-bridge/references/setup.md)和[客户端兼容表](packages/byte-bridge/docs/support.md)。
- 只给当前 Codex 项目安装时，在项目目录运行 `npx skills@1.7.4 add elan6666/byte-skills --skill '*' --agent codex --yes --copy`。需要 Bridge 时再运行 `python3 .agents/skills/byte-bridge/scripts/bridge.py bootstrap`。
- 用 `./install.sh --all --check` 检查已安装内容是否与当前检出版本一致。

</details>

## 选一个入口

| 入口 | 什么时候用 |
| --- | --- |
| [`byte-do`](skills/byte-do/SKILL.md) | 直接描述任务，由 Byte 选择相关技能和检查。 |
| [`byte-auto`](skills/byte-auto/SKILL.md) | 把已授权的任务推进到实现、验证和验收。 |
| [`byte-team`](skills/byte-team/SKILL.md) | 定义总控和执行岗位，绑定各自的会话，安排跨工作流的共享任务。 |
| [`byte-workflow`](skills/byte-workflow/SKILL.md) | 保存可复用的步骤、分支和验收条件，随时查当前步骤。 |
| [`byte-bridge`](skills/byte-bridge/SKILL.md) | 给其他会话或客户端派单，收回结果和证据。 |
| [`byte-evolve`](skills/byte-evolve/SKILL.md) | 把已确认的偏好和经验写回岗位说明、项目规范或技能。 |

团队协作时，总控派发有明确范围的任务，执行会话交回结果和证据，总控独立核验后推进下游工作。[团队队列指南](skills/byte-plan/references/team-queue.md) · [工作流格式与命令](skills/byte-workflow/references/format.md)

<details>
<summary>更多技能</summary>

- 讨论、发散和调研：[discuss](skills/byte-discuss/SKILL.md)、[brainstorm](skills/byte-brainstorm/SKILL.md)、[research](skills/byte-research/SKILL.md)。
- 规划、实现和审查：[plan](skills/byte-plan/SKILL.md)、[build](skills/byte-build/SKILL.md)、[review](skills/byte-review/SKILL.md)。
- 查进度、交接和监督：[status](skills/byte-status/SKILL.md)、[relay](skills/byte-relay/SKILL.md)、[design-supervise](skills/byte-design-supervise/SKILL.md)。
- 记录暂缓的想法：[future](skills/byte-future/SKILL.md)。

</details>

## Byte Workbench

在本地工作台看任务看板、协作图和像素办公室。封面是工作台内置演示的界面，使用示例数据。

```bash
cd apps/byte-workbench
npm run demo
```

打开 [localhost:4318 演示页](http://localhost:4318/?project=demo-office)。需要 Node.js 24.15–24.x，无需调用模型。[接入自己的项目](apps/byte-workbench/README.zh-CN.md)。

<a id="example"></a>

## 实际案例

- [双会话交接](examples/bridge-smoke.zh-CN.md)展示执行会话接单、总控独立验收，以及原会话继续推进。
- [研究工作流](examples/gradpert.zh-CN.md)展示一次消融方案从设计到实现和就绪检查。

[全部案例](examples/README.md) · [Bridge 源码与开发文档](packages/byte-bridge/README.zh-CN.md) · [MIT 许可证](LICENSE)
