# Project TodoList（跨对话 / 跨 Harness 待办与原生同步）

项目级待办统一保存在项目根目录的 `.byte-os/todos.json`（主真相源，带文件锁与 `revision` 乐观锁防并发覆盖），并自动原子镜像为易读的 `.byte-os/TODO.md`。

## 1. 通用 CLI（Antigravity / Codex / Claude / 终端共用）

```bash
# 查看项目活跃待办（默认 Markdown，可加 --json / --all / --group / --owner）
node "$HOME/.agents/skills/byte-do/scripts/todo.mjs" list

# 新增待办
node "$HOME/.agents/skills/byte-do/scripts/todo.mjs" add \
  --title "完成 R6.3-pre2 并送审" --priority P0 --group 课题1 --owner 思考1 --source antigravity

# 更新状态 / 优先级 / 备注 / 证据
node "$HOME/.agents/skills/byte-do/scripts/todo.mjs" update --id T-001 --status doing --note "GPU 1 运行中"
node "$HOME/.agents/skills/byte-do/scripts/todo.mjs" done --id T-001 --evidence "research/ag-26.md"
```

## 2. 双向接入 Harness 原生 Todo List（Antigravity & Codex）

- **项目 Todo → 原生 UI**：
  - **Antigravity**：导出严格合规的 `update_steps` 载荷（最多 12 步，状态映射 `todo→pending / doing,review→in_progress / blocked→failed / done→done`），由当前对话直接调用原生 `update_steps`：
    ```bash
    node "$HOME/.agents/skills/byte-do/scripts/todo.mjs" export --harness antigravity
    ```
  - **Codex**：导出严格合规的 `update_plan` 载荷（状态映射 `todo,blocked→pending / doing,review→in_progress / done→completed`），由当前对话直接调用原生 `update_plan`：
    ```bash
    node "$HOME/.agents/skills/byte-do/scripts/todo.mjs" export --harness codex
    ```
- **原生 UI → 项目 Todo & Byte 控制台（纯只读采集，不修改任何客户端数据库）**：
  - 扫描当前项目下 Antigravity（`transcript.jsonl` 最新 `update_steps`）与 Codex（`state_5.sqlite` + `rollout_path` 最新 `update_plan` / `update_up_next`）的原生待办：
    ```bash
    node "$HOME/.agents/skills/byte-do/scripts/todo.mjs" native
    ```
  - 按 `nativeRef` 去重导入并同步状态到 `.byte-os/todos.json`：
    ```bash
    node "$HOME/.agents/skills/byte-do/scripts/todo.mjs" import-native --session antigravity:<id>
    ```

## 3. Byte 控制台同页双向联动

启动 `bash <byte-skills-repo>/scripts/workbench.sh --project <项目绝对路径>` 后，首页即默认展开 **「项目待办（跨对话 / 跨 Harness）」** 面板：
- 支持回车快速添加、勾选完成、切状态/优先级、编辑备注与筛选（通过 SSE 与所有 Agent 实时双向同步）；
- 自动展示「原生 Harness 待办快照」，支持一键 **「收入项目待办」** 与复制 **「同步反重力 steps / 同步 Codex plan」** 载荷。
