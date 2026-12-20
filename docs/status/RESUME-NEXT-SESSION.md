# Live Session Checkpoint

> Updated: 2026-12-20 16:20 CST. **Session remains active — not a final handoff.**

## 现场状态

- managed · shared-agent。工作分支 `fix/work-wake-activation-limits-20261219` 目标 dev。仅核对报告与控制记录通过 [#798](https://github.com/uukuguy/capstone/pull/798) 合入 dev `701f925c9`。功能未合入。
- 当前 local-dev 与 dky3-dev 运行中的 API、Worker、执行器均为 `7f2ed3b09`。工作分支候选 `4a788ff7a` 未切换。用户要求先核对部署与初始化，暂停底层改动与切换。见[三区对照与暂停位置](../reviews/2026-12-20-dky3-dev.md)。同版同模型的两端先验、回答选项和带入历史不同。不得用任一单轮代替多轮验证。制品和恢复问题仍待复查。
- 本地后端构建标签与运行容器不同，勿直接重放切换脚本。核对记录在 `runs/atlas-7f2ed3b09/` 和 `runs/atlas-4a788ff7a/`，未更新 canary、stable 或云端。

## 待用户确认方向后再继续的工作

1. 先用已保存轨迹复现连续错误参数调用。直接生成 PPTX 的第二次尝试在 144 次工具调用时已人工停止。避免在没有停止条件时重复在线试验。
2. 检查引用制品的版本与范围读取准入，保持来源隔离。复核保存后预览、转换菜单遮挡、模型流失败后的接回，以及 limited 与回答措辞不一致。
3. 聚焦复测后再评审功能分支。早期交接见 `c2e43ace2`。正式研究资料见[形式化验证摘要](../superpowers/specs/2026-12-20-verified-agent-execution.md)和[十三项详论](../superpowers/specs/2026-12-20-verified-agent-execution-discussion.md)，未进入实施。
