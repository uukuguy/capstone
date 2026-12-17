# Capstone -> data-gateway 第 2 轮联合观测与交接单

2026-12-17 · 提供方 Capstone · 接收方 data-gateway · 状态为跨仓运行观测记录与接口建议（未修改 `../data-gateway`）

对照部署版本：
- Capstone：`8f92fde334eae53878a60d4c2ce02d764eb4a202`（含 [PR #733](https://github.com/uukuguy/capstone/pull/733) 预览重数组折叠与 `agent_tools_execute` 顶层键报错修复，已部署至 `dky3-dev` `:5176`；对比轨迹来自上一版 `169ab34a9`）
- data-gateway：`data-gateway:1.1.0-20261217-sanqu-trial-r2-amd64`（运行于 `dky3` `:18007`）

## 1. 观测证据对比

在相同指令与模型（`Qwen4-35B-A3B`）下对比两轮运行轨迹：

| 指标 | 优化前（`thr_8fc1d2814517a2e018e4`） | 第 2 轮网关后（`thr_ad9d103a3dc630bfec40`） | 变化 |
| --- | --- | --- | --- |
| 总耗时 | `132.24s` | `183.46s` | `+51.22s` |
| 顶层工具耗时 | `27.93s`（31 次） | `22.34s`（42 次） | `-5.59s` |
| LLM 轮数 / 累计耗时 | `23` 轮 / `105.90s` | `33` 轮 / `153.64s` | `+10` 轮 / `+47.74s` |

已验证在 `data-gateway` 侧生效的改进：
- `sample_national_measurement_windows` 支持 `data_source_ids` 批量单次试查（`dky3-dev` 事件 `160–162`，耗时 `0.61s`）。
- `prepare_national_measurement_query` 返回 `state="succeeded"` 与全天聚合结果后，Capstone 未再发起冗余 `fetch` / `get` 轮询。

## 2. 仍需在 data-gateway 侧收敛的 4 项问题

### 2.1 查询类工具的 `readOnlyHint` 与并发写锁

- 实测 `gateway_call_trace` 显示（`thr_ad9d103a3dc630bfec40` 事件 `162`、`222`、`236`、`326`）：`sample_national_measurement_windows` 与 `prepare_national_measurement_query` 的 `read_only_verified` 仍为 `false`。
- 当多个只读取数/试查动作同批下发时，中继仍会因非只读声明施加串行写锁。
- 建议：确认不修改外部数据源的前提下，将非写源查询与试查工具从 `MUTATIONS` 移除并声明 `readOnlyHint=True`（以及匹配 `idempotentHint`）。

### 2.2 `sample_national_measurement_windows` 默认响应载荷过大

- 实测单次双数据源试查（`data_source_ids=["0021340000","0021990100"]`，每源 60 点）在 `windows[*].result.points` 内嵌了全量原始数据点，导致工具返回突破上层 `6000` 字符上下文阈值，迫使模型额外花费 **3 轮 `agent_observation_read`** 才读出 `aggregates`。
- Capstone 侧已在预览裁剪阶段（见 `tool-result-context.mjs`）优先保留 `by_data_source[*].{data_source_id, non_empty, total_points, aggregates}`；`data-gateway` 侧建议同步收敛默认返回（例如多源试查默认 `inline_limit<=3` 或省略原始 `points`，仅按需展开）。

### 2.3 `table_object_conflict`（如 `51032001`）的 `next_actions` 与宽表提示误导

- 在 `thr_ad9d103a3dc630bfec40` 中，模型按冲突提示加载了结构化查询工具并执行 `SG_CON_PWRGRID_H1_MEA_2026` 查询，拿到 `reported_count: 0`（5 轮、约 `27s`）后才退回目录找到同表可用替代指标（`21032001`）。
- 建议：当已知指标不存在于推荐历史表或存在不可跨表直接量测的冲突时，收敛或移除无效 `prepare_national_query` 建议；在冲突说明中直接附带显式 `next_actions: []`（或目录中已核实的同表替代候选说明），避免引导无效宽表探测轮次。

### 2.4 可选后续：通用多序列对齐统计能力

- 对按分钟/按时间戳对齐求复合比例峰值（如多个指标并集求和或比值极值，且各自峰值不同步）的问题，单指标聚合无法替代逐点计算，仍需读取各序列完整点集。
- 若此类跨指标对齐计算后续成为高频需求，可在 `data-gateway` 评估是否提供通用服务端多序列派生聚合接口（避免将数 MB 原始序列回传至客户端沙箱计算）。
