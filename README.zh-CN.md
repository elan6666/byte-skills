# Byte Skills

让多个 Agent 分工协作，按可复用的流程推进，每次交接都有证据可验。

[快速开始](#快速开始) · [本地演示](#byte-workbench) · [实际案例](#example) · [English](README.md)

[![Byte Skills 与工作台协作图，使用内置示例数据](assets/byte-workbench-hero.webp)](#byte-workbench)

## 快速开始

准备好 Git、Bash 和 Python 3，然后运行：

```bash
git clone https://github.com/elan6666/byte-skills.git
cd byte-skills
./install.sh
```

刷新客户端的技能列表，然后在 Codex 里试一句：

```text
$byte-do 实现这个改动，运行相关检查，把结果和证据给我看。
```

默认安装到 `~/.agents/skills`。只有客户端需要独立副本时才指定其他目录。若两个目录指向同一份技能，保留现有链接，避免重复安装。

<details>
<summary>其他客户端、跨会话协作与项目级安装</summary>

- 用 `./install.sh --all --bridge` 一键同步到 `~/.agents/skills`、`~/.codex/skills` 与 `~/.gemini/config/skills`（若存在）并安装 Bridge 运行时；后续重装即使未加 `--bridge` 也会自动保活既有 Bridge 依赖。
- 用 `./install.sh --target PATH` 指定自定义技能目录。重装会替换同名 Byte 技能目录，请先备份本地定制。
- 跨会话派单使用 `./install.sh --bridge`。Bridge 需要 Node.js 24.15–24.x。见[连接指南](skills/byte-bridge/references/setup.md)和[客户端兼容表](packages/byte-bridge/docs/support.md)。
- 只给当前 Codex 项目安装时，在项目目录运行 `npx skills@1.7.4 add elan6666/byte-skills --skill '*' --agent codex --yes --copy`。需要 Bridge 时再运行 `python3 .agents/skills/byte-bridge/scripts/bridge.py bootstrap`。
- 用 `./install.sh --all --check` 检查已安装内容是否与当前检出版本一致。

</details>

## 选一个入口（5 大 Super-Skills 联动架构）

直接说目标和约束即可。当前模型依据实际任务和证据自主选择、组合、创造、替换或跳过方法。默认入口 `byte-reframe:adaptive` 不按提示词分档，旧 `--task` 文本参数会被忽略。`pstack.mjs route` 提供目录，`--use NAME` 可多次指定已选条目。[项目挂载配置](skills/byte-reframe/scripts/skill_hooks.py)保留明确指定的格式和禁用选项。

| 入口 | 什么时候用 |
| --- | --- |
| [`byte-do`](skills/byte-do/SKILL.md) | 超级入口与模式路由（`Plan` / `Brainstorm` / `Research` / `Build` / `Review` / `Status`），合并并透出 `resolvedSkillHooks`、前置 Reframe 与 `pstack` 方法包。 |
| [`byte-reframe`](skills/byte-reframe/SKILL.md) | 按需质疑前提、重构问题、比较替代方案、寻找决定性证据。 |
| [`byte-bridge`](skills/byte-bridge/SKILL.md) | 跨会话消息桥与高频率自主研讨室（`seminar_ctl.py` 自动挂入 Reframe 与领域技能，闭会自主拍板并自动入账 7 列决策台账）。 |
| [`byte-workflow`](skills/byte-workflow/SKILL.md) | 可复用工作流、断线恢复、0-Token 事件守望（`zero_token_watch.py`）、多卡 GPU/Colab 池调度与 7 列决策账本（`decision_log.py`）。 |
| [`byte-evolve`](skills/byte-evolve/SKILL.md) | 记录实际效果、核实跨任务收益、检查影响范围和技能联动。 |

[任务中的学习](skills/byte-evolve/references/learning.md)按可比场景记录方法组合的实测改善、无明显变化和退步。安装技能后，可用 `python3 -B scripts/learning_defaults.py install codex antigravity claude` 将默认行为接入所选客户端。按需删去不用的客户端，`check` 可验证，`remove` 可撤销。日常小任务无需写日志。学习发生在方法和技能层面，不训练模型，不新增后台服务。

团队协作时，总控派发有明确范围的任务，执行会话交回结果和证据，总控在既有授权边界内自主抉择收敛后推进下游工作。[多智能体协同指南](skills/byte-bridge/references/multi-agent-thinking.md) · [工作流格式与命令](skills/byte-workflow/references/format.md)

## 随模型能力升级维护 Byte

保留领域知识、项目协议、权限、资源边界、跨会话归属和结果证据。让客户端负责当前任务的持续执行。已在使用 Persistent 时，同一阶段无需再启动 Goal、Stop hook 或模型定时检查。外部作业可用[脚本](skills/byte-workflow/references/zero-token-loop.md)观察，先验证返回路径，再承诺无人值守。新配置默认关闭周期复盘。

在模型或客户端升级后，用过去出过错的任务比较原生执行和启用 Byte 的结果。重点看交付质量、越权或重复操作、恢复可靠性，以及时间和用量。如果原生执行已达到相同要求，就删除重复指令。仍有缺口时，把约束放在负责该行为的最小范围内。能用程序核对的条件优先写成测试。详见 [Byte Evolve](skills/byte-evolve/SKILL.md)。

## Byte Workbench

在同一页查看像素工位、交接状态、任务证据与可选算力读数。封面使用旧版演示数据。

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
