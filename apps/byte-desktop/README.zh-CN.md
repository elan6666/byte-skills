# Byte 桌面版 0.4

Apple Silicon · macOS 14 或更新 · 个人本地构建

采用反重力（Antigravity）深石墨极简设计语言，彻底统一「研讨室」与「工作台」两个视图。

- **双端同项目原会话唤醒**：
  - **已在等待**：原会话正执行 `room_read(waitSeconds)` 时即时取回。
  - **同项目协调转发（Codex & Antigravity）**：Codex App 经 `send_message_to_thread`、Antigravity **同项目**原会话经原生 `send_message` 双向唤醒空闲对方（已在 `byte-skills` 项目实测验证：空闲 → 唤醒保留原上下文记忆 → 自动回传唤醒）。
  - **下一轮提醒**：Antigravity `No Project` / 跨项目会话受宿主跨项目隔离策略限制，自动降级为 `PreInvocation` 提醒，不注入正文、不伪造冷唤醒。
  - **独立冷唤醒**：外部进程无权直接唤醒两款原 App，默认保持「点名 · 待接手」。
- **免改全局配置的私有插件包**：启用研讨室时自动在私有目录生成 `plugins/byte-rooms/`（`plugin.json`、`mcp_config.json`、`hooks.json`）与 `project-plugins-snippet.json`，用户按需引用即可，绝不改动全局配置或项目 `.agents/`。
- **研讨 → 待办 / 短交接轻桥接**：已核对回复的定向消息与已结束研讨纪要提供「转待办」「短交接」按钮，人工确认写入本项目待办（不改变研讨验收或任务板状态）。
- **极简工作台**：桌面模式下隐藏重复顶栏与多余跳转按钮，主区聚焦「项目概览 + 可选算力」「核心原会话角色卡」「跨会话待办」，次要档案收敛为底部细线折叠行。
