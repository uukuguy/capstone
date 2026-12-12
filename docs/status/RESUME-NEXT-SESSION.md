# Live Session Checkpoint

> Updated: 2026-12-12 16:06 CST. Session remains active.

C4 PR #665 已合入 `ec54c921`。164 项本地回归、macOS App 1942 项及构建 4m26s 通过。local-dev 已规范重建，API 和三个 Worker 使用 `ca60d5c5ef2c`。

[工作台副驾](../RUNBOOK.md#嵌入式副驾和重复取数)可查看主任务进度，在当前注册模型定位结果线路，确认后把补充指令追加到主会话草稿。简报只保留为开发用例。

主工作区 `runs/copilot-scenes/` 保存真实模型结果、任务文件和截图。5174 隔离实页使用专用测试会话转发实际事件，未覆盖账户登录。云端、内网和 demo 未更新。后续按[统一清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)核对新需求。

`fix/copilot-action-recovery` 在侧栏提供手动线路选择。165 项回归和 5197 实页通过。待合入后重建并核对手动和模型两条路径。
