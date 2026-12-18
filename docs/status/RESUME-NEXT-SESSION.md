# Live Session Checkpoint

> Updated 2026-12-18 CST. Session active.

- 独立电网实验已完成。case9、case14 共 12 次正式对照。模型选择目标，宿主按已接受范围调度、核验证据并支持确定性投影。没有更换正式入口。

- managed / shared-agent。[独立自主循环](../reviews/2026-12-18-state-loop.md)和[跨修订长任务](../reviews/2026-12-18-long-work.md)均为隔离研究。产品入口和 local-dev 254278dc6 未变，未更新云端或 demo。
- `python3 -m tools.experiments.state_loop.replay_continuity` 可离线核对八条轨迹的派发顺序和裁决。26 项本地测试通过。真实模型使用合成观察。原始诊断在 runs/atlas-1218/long-*。
- 已确认引用存在与依据可见是不同条件。结果索引在当前图上减少请求。候选后续为第二领域、多跳依赖、主路径无冲突及异步恢复。在真实来源授权和证据契约验证前保留产品行为。
