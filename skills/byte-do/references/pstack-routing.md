# pstack 方法库路由指南

`byte-do` 内嵌了固定版本的 `pstack` 方法库（来源 `cursor/plugins/pstack`，MIT 许可，校验信息见 [UPSTREAM.json](pstack/UPSTREAM.json)）。使用前请先读 [ADAPTER.md](pstack/ADAPTER.md) 完成工具与边界映射。

## 快速命令

```bash
# 按任务文本自动推荐前 3 个最匹配条目（不联网）
node "$HOME/.agents/skills/byte-do/scripts/pstack.mjs" route "<任务描述>"

# 按 byte-do 模式列出可用条目
node "$HOME/.agents/skills/byte-do/scripts/pstack.mjs" list --mode research

# 打印某条目的本地绝对路径
node "$HOME/.agents/skills/byte-do/scripts/pstack.mjs" path benchmark-checklist

# 校验内嵌副本完整性（含确认无 SKILL.md 残留）
node "$HOME/.agents/skills/byte-do/scripts/pstack.mjs" verify

# 仅显式调用时检查上游是否有新提交（绝不自动拉取覆盖）
node "$HOME/.agents/skills/byte-do/scripts/pstack.mjs" check-update
```

## 按 Byte 模式路由

| Byte 模式 | 优先读取的 pstack 条目 | 适用时机 |
| --- | --- | --- |
| **Plan（规划）** | `poteto-mode`、`architect`、`figure-it-out`、`playbook-multi-phase-plan`、`playbook-autonomous-run` | 选定 playbook 并把步骤原样抄进 `update_steps`/`update_plan` 与 `todo.mjs`；先定核心接口与可验证单元 |
| **Brainstorm（头脑风暴）** | `sharpen`、`reframe`、`arena`、`playbook-prototype`、`principle-exhaust-the-design-space` | 把模糊想法用专业术语重写、做深问题、或并行出 2–3 套竞争方案 |
| **Research（研究）** | `principle-explain-the-number`、`benchmark-checklist`、`principle-attack-the-premise`、`playbook-hillclimb`、`playbook-perf-issue`、`playbook-runtime-forensics`、`playbook-investigation` | 核查任何性能/实验数字、两次同前提修复失败后检验前提、单指标循环爬坡 |
| **Build（实现）** | `playbook-feature`、`playbook-bug-fix`、`playbook-refactoring`、`tdd`、`blast-radius`、`principle-prove-it-works`、`create-verification-skill`、`maintain-verification-skill`、`typescript-best-practices` | 按数据结构实现、复现修根因、查 diff 之外的影响面、实跑证明有效 |
| **Review（审查）** | `interrogate`、`arena`、`swarm`、`unslop`、`technical-writing`、`principle-minimize-reader-load` | 只保留实跑证明成立的缺陷、并行审查汇总、去 AI 腔与文档规范检查 |
| **Status / 理解（状态与问答）** | `ketchup`、`how`、`why`、`teach`、`bro`、`playbook-session-pickup`、`playbook-pause-safely` | 汇报“自上次消息以来改了什么 + 待拍板清单”；解释代码怎么运作/为什么这么设计/说人话 |
| **Evolve（自进化）** | `correct`、`reflect`、`no-prose`、`playbook-authoring-a-skill`、`playbook-eval`、`principle-encode-lessons-in-structure` | 重复错误按 架构→类型→lint→测试→文档 下沉固化；技能改动做盲测评估 |

## 优先级与边界

1. **用户指令与 Byte 边界 > pstack 正文**。
2. 遇到 Cursor 专有模型名、`model:` 字段、`/setup-pstack` 规则或配额建议，一律忽略，使用当前会话模型。
3. 未经用户明确授权，绝不执行 pstack 提及的开 PR、合并、推送、“land the stack”、Slack、bugbot 或无人监管循环。
4. 仓库未安装到全局目录时，把上述 `$HOME/.agents/skills/byte-do/...` 换成当前仓库路径 `skills/byte-do/...`。
