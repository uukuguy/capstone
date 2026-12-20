# Live Session Checkpoint

> Updated: 2026-12-20 19:58 CST. **Session remains active — not a final handoff.**

三区日常部署使用[统一发布入口](../../deploy/intranet/README.md#routine-dky3-rollout)。三端仍为 `f03f6990b`。已读回稳定版常驻 Worker 的成功事件。发布流程的重建和回退仅做隔离测试。按授权先后在灰度和稳定版各完成一次独立验证，两端历史及执行记录均能读回步骤和回答。浏览器停在登录页。

变更执行器配置会改变任务身份。先确认通道空闲，执行器就绪后重启 Worker 和 API。运行 `--runtime-project` 检查并验证任务。已保留 stable 拒收的原记录，未重放。

三区开发版、灰度版和稳定版均已更新到 `f03f6990b`。三端执行器均启用 `CAPSTONE_AUTONOMOUS_WORK=1`。5176 实测先验后有四条步骤。见[上线核验](../reviews/2026-12-20-dky3-user.md)。注意 `/data` 容量。开发线独立移植 `2e9ac8a82`。本机 5174 使用独立检出 `.worktrees/local-dev-333316b6c`，保留该目录。截图和对照日志在 `.worktrees/direct-input-1220/runs/`。执行中消息使用现有队列，原生工作仍会对在途操作做版本隔离。文字停止由模型解释，停止按钮发出取消命令。
直接发送已通过 [#800](https://github.com/uukuguy/capstone/pull/800) 合入 dev `9dc1e0f7b`。网关相关的工作分支改动仍独立。

## 现场状态

- managed · shared-agent。工作分支 `fix/work-wake-activation-limits-20261219` 目标 dev。仅核验与控制记录通过 [#799](https://github.com/uukuguy/capstone/pull/799) 合入 dev `987679a28`。
- 此前 local-dev 和 dky3-dev 从 `7f2ed3b09` 单独切换至 `333316b6c`。两端三区试用自动初始化通过，见[验证记录](../reviews/2026-12-20-dky3-dev.md)。工作分支 `9213b1749` 含尚未部署的多轮候选 `4a788ff7a`，不得将它当作运行版本。工作区经验各自保留。多轮结果、制品和恢复问题待独立复查。
- 初次实测记录在 `runs/atlas-333316b6c/`。三区后续切换记录在 `runs/dky3-f03f6990b/`。

## 待用户确认方向后再继续的工作

1. 先用已保存轨迹复现连续错误参数调用。直接生成 PPTX 的第二次尝试在 144 次工具调用时已人工停止。避免在没有停止条件时重复在线试验。
2. 检查引用制品的版本与范围读取准入，保持来源隔离。复核保存后预览、转换菜单遮挡、模型流失败后的接回，以及 limited 与回答措辞不一致。
3. 聚焦复测后再评审功能分支。早期交接见 `c2e43ace2`。正式研究资料见[形式化验证摘要](../superpowers/specs/2026-12-20-verified-agent-execution.md)和[十三项详论](../superpowers/specs/2026-12-20-verified-agent-execution-discussion.md)，未进入实施。
