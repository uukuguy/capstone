# Live Session Checkpoint

> Updated: 2026-12-20 15:00 CST. **Session remains active — not a final handoff.**

## 现场状态

- managed · shared-agent。工作分支 `fix/work-wake-activation-limits-20261219` 目标 dev。仅部署记录和控制图经 [#797](https://github.com/uukuguy/capstone/pull/797) 合入 dev `81c06c483`。产品代码尚未合入。
- local-dev 与 [dky3-dev](http://192.168.72.66:5176/) 运行 `f6581d0f2`。三区四个服务健康，数据库新增认知表及索引，保留原数据与对象存储。旧版 `f907dc53d` 可回退。未切换 canary、stable 或云端。
- [实测报告](../reviews/2026-12-20-dky3-dev.md)记录六轮网关回放、明确口径与简写的差别、制品测试及恢复边界。本机 `runs/dky3-f6581d0f2/` 保留预检、首次回退、修复、最终切换和下载核对记录。不要重放已经完成的部署。

## 下一步

1. 先用已保存轨迹复现连续错误参数调用。直接生成 PPTX 的第二次尝试在 144 次工具调用时已人工停止。避免在没有停止条件时重复在线试验。
2. 检查引用制品的版本与范围读取准入，保持来源隔离。复核保存后预览、转换菜单遮挡、模型流失败后的接回，以及 limited 与回答措辞不一致。
3. 聚焦复测后再评审功能分支。早期交接见 `c2e43ace2`。正式研究资料见[形式化验证摘要](../superpowers/specs/2026-12-20-verified-agent-execution.md)和[十三项详论](../superpowers/specs/2026-12-20-verified-agent-execution-discussion.md)，未进入实施。
