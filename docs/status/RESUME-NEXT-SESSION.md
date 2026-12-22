# Live Session Checkpoint

> 2026-12-22 · dev 主线收口

## 当前任务

主工作区已切回 dev。#816 合入开发环境源码，功能基准为 `332b52559`。管理员访问已单独部署到稳定版并经 #814 回流。见[分支与环境记录](../reviews/2026-12-22-dev-alignment.md)。暂停场站离线验收与制品设计，恢复时先统一逐轮主表、辅助文件和会话版本的关系。

## 新版推理执行链

[指令级架构](../superpowers/specs/2026-12-21-harness-instruction-architecture.md)、[会话级设计](../superpowers/specs/2026-12-21-harness-session-architecture.md)及[统一控制与验证架构](../superpowers/specs/2026-12-21-harness-task-contract.md)按 #811 集成。#812 修正测试类型。详见[验证与部署记录](../reviews/2026-12-22-harness-verification.md)。

- local-dev 和 dky3-dev 使用 `c29c0417e`。浏览器与三项版本回执一致。前一版 `7003682a6` 已替换。两轮 WAMS 任务、读取与发布回放、内网重启及实际任务通过。
- 运行目录 `.worktrees/harness-dev-1222` 依赖 `.worktrees/delivery-1221` 的本机运行资源。保留两个检出和数据。独立验证 Compose 项目 `capstone-reasoning-1222` 和测试中继已停。原工作区 `.observations/`、未提交文件和 stash 对象 `05a69773a42a7fda5a231c1aad0196d4cfe5f5d3` 保留。
- [原始对照](../reviews/2026-12-21-reasoning-chain.md)的先前追问超时由新链两轮回放覆盖。安徽对照与制品类型诊断保持独立，未随开发版变更试用环境。
