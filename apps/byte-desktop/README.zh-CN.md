# Byte Desktop 0.6

面向自动化科研高频协作的极简桌面端，直接复用 `apps/byte-workbench/lib/` 与 `skills/byte-do/scripts/{program,todo}.mjs`，界面跟随系统明暗主题，无侧栏，顶栏三项分段切换。

## 三项功能

1. **概览（`⌘1`）**：读取 `.byte-os/program.json` 展示项目目标、总控与各课题线状态；点击任意课题线可就地展开 `current.md` 进展与未处理事件（点击事件可查看正文）；底部折叠已暂停线。
2. **研讨（`⌘2`）**：原会话之间的精简讨论室，支持新建研讨、发帖、可选 `@点名` 与默认关闭的“唤醒”开关、单行回执（核对回复、已核转待办）以及结束纪要。
3. **待办（`⌘3`）**：读取与写入 `.byte-os/todos.json`（同步 `TODO.md`），支持单行回车新增 P1、按进行中 / 待核验 / 受阻 / 待办分组、复选框完成、删除与折叠已完成。

其它常用操作：`⌘O` 打开或切换项目，右上角齿轮按钮打开本机私有 MCP 配置目录（不修改全局客户端配置）。

## 唤醒边界

- 默认仅留点名标记，不主动唤醒任何原会话。
- **Codex**：勾选唤醒后写入协调队列，由已开启的同项目 Codex 主控会话按单次有界方式转发。
- **Antigravity（同项目）**：仅在同项目且未授权为 `No Project` 时支持由已开启的同项目主控会话通过原生 `send_message` 转发；否则写入下轮提醒。
- **Antigravity（No Project / 跨项目）**：不支持原生 `send_message` 转发，仅作为下轮提醒处理。

## 构建

需要 Node.js 24.15+（24.x）、Apple Command Line Tools（Swift 5+）与 arm64 macOS 14+：

```bash
bash apps/byte-desktop/build.sh "$HOME/Applications/Byte-0.6/Byte.app"
```
