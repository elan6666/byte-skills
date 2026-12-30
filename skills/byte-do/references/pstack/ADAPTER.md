# pstack 适配说明（Antigravity / Codex）

本目录下的文件来自 `https://github.com/cursor/plugins` 的 `pstack/`（MIT 许可，作者 Lauren Tan），以固定版本、只读方式内嵌在 `byte-do` 内。所有嵌套的 `SKILL.md` 已重命名为 `SKILL.pstack.md`，避免被打包流程误识别为独立顶层技能。

**优先级**：用户指令与 Byte 工作边界永远高于 pstack 正文；pstack 只提供方法论、检查清单与执行顺序。

## 工具与概念映射

| pstack（Cursor 说法） | Antigravity | Codex / 其他 |
| --- | --- | --- |
| `Task` 子代理 | `invoke_subagent`（没有或无需拆分时就在当前会话按顺序执行） | 当前宿主原生子代理（没有就顺序执行） |
| `AskQuestion` | `ask_question` | 无专用工具时直接用纯文字提问 |
| todolist / “原样抄进清单” | `update_steps`（跨会话同步 `.byte-os/todos.json` via `todo.mjs`） | `update_plan`（跨会话同步 `todo.mjs`） |
| “运行另一个 pstack 技能” / `/name` | 运行 `node "$HOME/.agents/skills/byte-do/scripts/pstack.mjs" path <name>` 并读取本地副本，**从不在线拉取** | 同左 |
| `Grep` / `Glob` | `run_command` 配合 `rg` / `find` | 同左 |
| `model:` 字段、Cursor 模型 slug、`/setup-pstack` 规则 | **忽略**；使用当前会话模型，不引入模型配额或预设 | 同左 |
| `readonly` / `environment: "cloud"` / `worktree` | 按当前 harness 能力降级并在汇报中说明（例如只读提示 + 事后查 `git status`） | 同左 |
| 开 PR、合并、推送、“land the stack”、Slack、automation、bugbot | **未经用户明确授权一律不执行**；跳过并留一行说明 | 同左 |
| `~/.cursor/projects/...` 聊天记录路径 | 不适用；历史检索使用 Byte 自己的 `recall.mjs` | 同左 |

## 不自动触发的外部动作

pstack 文本里提到的 `/loop`、后台无人监管循环、自动提交推送、自动发通知或修改全局规则，在 Byte 内都不自动生效；必须由用户明确授权或通过 `byte-workflow` / `byte-bridge` 的受控边界执行。
