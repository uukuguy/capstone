# Live Session Checkpoint

> Updated: 2026-12-18 14:46 CST. **Session remains active — not a final handoff.**

- managed / shared-agent。PR #741–#745 已合入 dev。本机运行 5a9daef59。见[设计](../superpowers/specs/2026-12-18-agent-turns.md)与[逐次结果](../reviews/2026-12-18-gateway-observations.md)。
- 最后三次分别为 90.93 秒完成、39.72 秒取消、75.31 秒返回但缺少明确的分区回执。停止额外付费重跑。检查 stable1、stable2、stable3。
- 已撤回探索期滚动摘录。保留按值读取、缺口后的单轮精简和回读恢复。129 项定向 Node 测试通过。原题性能目标未验收。未发布到内网或云端。
- 下一步先用已有回执定位目录调用重复、工具自动追加及缓存失效。不要无界重跑真实会话。保留分母口径，禁止以目录查不到推断物理缺表。
- 诊断在 runs/atlas-1218/。用 `python3 runs/atlas-1218/turn-metrics.py stable1` 只读核对请求。远端 Python 类型错误单独跟踪。
