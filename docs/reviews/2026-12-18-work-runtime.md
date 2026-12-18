# 自主工作内核验证

2026-12-18 · shared-agent · [架构与验收基线](../superpowers/specs/2026-12-18-autonomous-reasoning.md)

本轮把 A 至 E 的通用机制从隔离实验推进到正式 Kernel 包。原生入口接入和业务质量对照单独验收。

## 实现和可恢复边界

- [工作图](../../packages/capability-agent-kernel/src/capability_agent/runtime/work_graph.py)接收问题、目标、约束、概念、假设、决策和承诺。宿主用授权目录检查行动和输入。修改必须匹配旧版本。依赖变更只使实际后继失效。先后顺序及行动目的独立记录。例如一个问题可引用为解决该问题而取得的回执，引用不会造成执行环。
- [状态调度](../../packages/capability-agent-kernel/src/capability_agent/runtime/work_runtime.py)从来源和工作修订编译视图。问题、承诺、反证、执行限制及当前段结果有独立位置。可展开已折叠的成功项。登记模型请求和读取身份后才返回执行资格。模型选取检查与条件路径。宿主校验输入、调度就绪行动、合并等价可复用读取。宿主交付接口仅供持有明确完成契约的应用使用。
- [事件和快照](../../packages/capability-agent-kernel/src/capability_agent/runtime/work_journal.py)按工作空间与工作身份隔离，格式为 capstone-work/1。执行器专用 SQLite 文件保留带摘要的增量事件和可重建快照。新建文件，不迁移或替换历史任务。回退入口时保留文件。尚无跨节点复制能力。宿主负责用户准入、权限重验和工作交接。存储层不把调用方文本解释为许可。
- 未确定状态只等待原请求或明确核对。调用资格有版本保护。用户更正使旧响应无法覆盖新范围。模型决定时，无关返回可继续入账，同目标新材料要求重判。没有宣称跨外部服务的恰好一次。

## 八项验收进度

| 项 | 当前证据 | 仍需核对 |
| --- | --- | --- |
| 1 无历史恢复 | 独立进程从事件和快照接回。正式 SDK 仅提供当前指令、获准资料和状态视图，可回读原件 | 跨宿主复制及迁移 |
| 2 修订计划 | 有效前置可保留，旧判断可按水位查阅。实模试验 p42 按反证修正结案数 | 开放任务主动修订率 |
| 3 自主提问 | 实模 p38 自建两个问题并关联读取。早期可见[认知实验](2026-12-18-cognition.md) | 业务实测常缺结构化问题 |
| 4 单次决策驱动多步 | 一次决策驱动 40 次依赖读取，逐次重新打开存储。实模 p38 一次选择后连续读取四页 | 开放业务长链稳定性及成本 |
| 5 按需唤醒 | 已选条件分支自动推进。同目标不完整输入合并。池内登记请求水位。冲突可先于慢分支唤醒 | 实际业务仍有多轮探索 |
| 6 局部纠偏 | H3 同一尝试改日期，重用两份已核对目录。旧结果不能覆盖新范围。H4 真实确认后查指定日期 | 多次更正及异步迟到的实模覆盖 |
| 7 长期连续性 | G10 本机重建后跨小时、跨日、新会话按原工作接续。重新准入原件。拒绝撤权、改版及错配交接 | 持续租约、跨节点交接 |
| 8 未编排业务 | 本机双省目录和单日有数题有正确交付。见[业务对照及失败记录](2026-12-18-work-validation.md) | 口径、时间、成本和稳定性未达默认门槛 |

## 复核

```sh
uv run --project packages/capability-agent-kernel pytest -q packages/capability-agent-kernel/tests/runtime/test_work_*.py packages/capability-agent-kernel/tests/test_boundaries.py
uv run --project packages/pandapower-application pyright packages/capability-agent-kernel/src/capability_agent/runtime/work_*.py
```

40 项测试、内核应用 371 项和路由 153 项通过。本次核验未访问内网或启动正式模型请求。此前 #756 的全项目类型检查报 143 项，本轮改动文件类型检查通过。
