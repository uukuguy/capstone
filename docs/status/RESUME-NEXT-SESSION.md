# Live Session Checkpoint

> Updated 2026-12-18 CST. Session active.

- 当前研究为独立工作状态循环。可运行 `python3 -m tools.experiments.state_loop.replay`。16 项本地测试通过。未接入产品。短任务中保留对话历史的依赖图表现最好。下一步候选为跨修订的长期任务，勿将历史数据作为实时证据。

- managed / shared-agent。PR #747 合入 dev 为 254278dc6。local-dev 已重建，非文档树与 6c9ad31e2 一致。未变更云端或 demo。
- 保留[原题记录](../reviews/2026-12-18-gateway-observations.md)和 runs/atlas-1218/。已停止重复试跑。基线 Node 描述断言 1 项失败，远端已有 143 个 Python 类型错误。
- [研究复盘](../reviews/2026-12-18-agent-execution-research.md)与[提案](../superpowers/specs/2026-12-18-decision-execution.md)已区分已验证行为和待验假设。新方案未实施。
- [只读回放](../reviews/2026-12-18-decision-replay.md)与真实模型小样完成。111 项 Node 通过，含修正旧断言。可选组合没有减少往返。交付选择在合成正例由三轮降至两轮。下一步核实真实授权、扫描边界和版本。暂不变更运行时或上下文。
