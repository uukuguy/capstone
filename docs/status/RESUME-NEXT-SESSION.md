# Live Session Checkpoint

> Updated 2026-12-18 CST. Session active.

- 跨修订长任务已完成合成数据对照。运行 `python3 -m tools.experiments.state_loop.replay_continuity` 核对八条记录的修订、读取顺序和结果。尚未接入产品。

- managed / shared-agent。PR #747 已回退历史试验。local-dev 保持 254278dc6。#748 为研究，#749 为只读回放。后续未改正式入口或部署。
- [独立工作状态实验](../reviews/2026-12-18-state-loop.md)已完成。16 项本地测试通过。运行 `python3 -m tools.experiments.state_loop.replay` 可离线恢复历史选择。原始诊断在 runs/atlas-1218/loop-*。
- 安徽原题的冻结回执短任务中，依赖图加历史组最快。库存逐步组提前结束。保留失败案例。待办是固定选择做长任务的中断、更正和反证检验，再开放自主决策。勿将历史数据当作实时证据。
