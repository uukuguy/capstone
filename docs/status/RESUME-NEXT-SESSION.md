# Live Session Checkpoint

> Updated: 2026-12-12 11:21 CST. R2 经 PR #652 合入 d2f81c8f。R3 已完成本地代码检查，合入后重建 local-dev 复测。

[统一清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) · [评审](../reviews/2026-12-12-capstone-design-code-and-strategy-review.md) · [部署](VERSION-CONTROL.md)

- 真实模型会话 thr_9b9805b69d8ccd1fa8ce 通过工具执行、刷新恢复与文件摘要核验。
- 网关会话 thr_d263aa2827bd35264163 取数成功，单条轨迹缺失实例身份。R3 已修复冻结绑定的读取，需创建新会话复测。禁止用当前连接回填历史身份。实际分类工具仅声明通用 data，不能保证全集完整。
- [R3 后端接入](../guides/reviewed-retrieval.md)在内存和 PostgreSQL 验证了 14 项。R4 需取得授权脱敏样本与人工签认，旧技术记录只用于对照。

## 12 月 11 日交付

- PR #647 合入 `51f1d4b4`。工具结果在截取前提取失败原因。用真实历史记录回放已确认，目录搜索工具行显示「字典类型、关键词或分页超出范围」及请求号。源端回执未指出具体越界参数。macOS 定向 CI 通过。本地截图在 `runs/tool-failure-replay-20261211/catalog-failure.png`。[PR #647](https://github.com/uukuguy/capstone/pull/647)
- PR #648 合入 `ef61e075`，记录修复、部署和验证结果。项目全景图已核对，`local-dev` 连到实际部署提交。[版本台账](VERSION-CONTROL.md) · [项目全景](PROJECT-OVERVIEW.html)

## 12 月 11 日交接时的状态

- 交接前 `dev` 与本地 `origin/dev` 记录均为 `ef61e075`，工作树干净。本轮两个交付分支已关闭。项目路线为 `managed`，当前无进行中的工作包。[规范工作清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)
- 本次复核确认 `local-dev` 就绪，App、后端和执行器均报告 `51f1d4b4`。API 和 Worker 共用镜像 `af43d81c34fc`。
- 上次验收记录显示 `dky3-dev`、`dky3-canary` 和 `dky3-stable` 均运行 `3ad95e65`，内网默认模型为 Qwen4 8016。本轮未部署 PR #647 到内网，也未从当前机器复核三条泳道。版本台账中的 `dky3` 记录仍待同步。

## 下一步

1. 延续已有计划，在独立的 `capstone-supervision` 仓库确认当前 Capstone 依赖版本，对照 `../capstone-supervision/docs/handoffs/capstone-platform-capabilities-integration-guide.md` 从 Phase A 核对底座升级和快轨接入。
2. 若下一轮处理内网错误提示，先回读 `dky3` 三条泳道的版本和就绪状态，再确定修复部署范围。验证时用失败记录核对工具行原因及请求号。

## 恢复要点

- 历史回执可能截在 MCP 文本块内。恢复时只显示仍可读的失败原因和请求号。原因缺失时，界面说明记录未提供具体原因。
- 修改 `general-pi` 的运行模块时，检查 Dockerfile 的显式复制清单和构建期导入检查。清理 worktree 前先核对容器挂载。

```sh
git status --short --branch
git log --oneline -5
curl -fsS http://127.0.0.1:8767/health/ready
curl -fsS http://127.0.0.1:8767/api/v1/deployment-version
curl -fsS http://127.0.0.1:5174/__capstone-build
```
