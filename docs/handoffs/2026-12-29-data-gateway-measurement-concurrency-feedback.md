# Capstone -> data-gateway 长量测并发回源与恢复协同说明

2026-12-29 · 提供方 Capstone · 接收方 data-gateway · 状态为跨仓运行观测记录与接口建议（未修改 `../data-gateway`）

对照部署版本：
- Capstone：`364ba07a7`（已部署至 `dky3-dev` `:5176`）
- data-gateway：`1.1.0-20261228-sanqu-trial-r42`（运行于 `dky3` `:18007`）

## 1. 观测现象（已脱敏）

在长窗口（30 天 × 1 分钟采样 = 120 分片 / 43,200 点）双指标并列取数场景中：
- 第 1 个量测任务先通过后台持续拉取（约 1 分片/秒），最终完整完成 `120/120` 分片、`43,200` 点、`state="succeeded"`（托管等待 1 次调用约 110s 结算，无多余轮询）。
- 当第 1 个任务仍在后台回源期间，第 2 个长量测任务的 `prepare_national_measurement_query`（`max_initial_calls=10`、`background_if_incomplete=true`）同步拉取了前 7 个分片（`shard 0..6` 均返回 `200`、`361` 条记录），在第 8 个分片（`shard_index=7`）触发上游桥接失败：
  ```json
  {
    "reason": "BridgeError",
    "stage": "source_fetch",
    "source_access_attempted": true,
    "source_outcome": "unknown",
    "remote_cancellation_confirmed": false,
    "explicit_retry_required": true,
    "shard_index": 7
  }
  ```
- 第 2 个任务随后直接进入 `state="failed"`，仅保留已提交的 `2,520` 点，并要求显式重试才能从断点续跑。

## 2. Capstone 侧已落地的缓解措施

- **同任务回源错峰门控**：`data_gateway_relay.py` 在同任务已有活跃托管等待的长量测任务时，对并行到达的同步回源 `prepare_national_measurement_query` 自动等待前一个任务释放后再发出，降低桥接并发冲突概率。
- **失败任务断点续跑提示**：当响应包含 `state="failed"` 且 `failure.explicit_retry_required=true` 与 `job_id`/`job_ref` 时，`general-data-gateway.mjs` 附加结构化 `recoverable_job` 提示，引导模型按原 `job_id` 调用 `fetch_national_measurements(..., retry_failed=true, background=true)` 断点续跑。

## 3. 建议在 data-gateway 侧协同优化的 3 项

### 3.1 桥接层统一并发限流与只读分片受控退避重连

- **问题**：跨任务或跨会话同时向同一上游桥接发起多路量测 RPC 时，仍可能触发瞬态 `BridgeError`，且一旦出现即导致整个 120 分片任务置为 `failed`。
- **建议**：
  1. 在桥接调用入口维护统一的并发上限/排队（避免多后台任务与同步 `prepare` 同时打满上游桥接）；
  2. 对**幂等只读**历史量测分片查询，发生明确的瞬态连接断连时支持有限次退避重连（区分未知副作用请求与只读分片读）；
  3. 仍需人工/模型确认续跑的失败回执中，建议在 `provenance.next_actions` 显式提供 `fetch_national_measurements(job_id=..., retry_failed=true, background=true)` 标准续跑动作，并保留 `completed_shards` / `point_count` / `shard_index`。

### 3.2 `get_national_measurement_query` 支持精简轮询载荷

- **建议**：新增可选参数 `include_attempts=false`（或在默认轮询态下只返回最近 3 条尝试记录与总数），从源头减少 `recent_attempts` 数组带来的网络传输与序列化开销（Capstone 侧目前已在预览层做折叠兜底）。

### 3.3 长期评估长窗口分钟量测的分片吞吐

- 当前 30 天 × 1 分钟固定拆分为 120 个分片（约 110–120s/序列）。如上游桥接与源服务允许，建议评估单分片时间跨度放大或安全的分片级并发，降低长周期派生分析的端到端等待时长。

### 3.4 宽表绑定未命中错误文案补充边界说明

- `resolve_gateway_metric_query` 返回 `dictionary_binding_unresolved`（`No verified wide-table route for this metric`）时，建议在提示中明确“仅代表未命中预计算宽表绑定，不代表量测总线无数据；可先核对指标目录与量测方法，再直接调用总线量测查询接口”，减少调用方误判为源端无权限或无数据。

### 3.5 动作指引、错误可见性、权限标注与先验作用域一致性（整体代码审计补充）

- **`provenance.next_actions` 一致性**：
  - `prepare_national_measurement_query` / `fetch_national_measurements` 返回活跃任务（`running`/`queued`/`paused` 且 `background_running=true`）时，建议固定提供 `provenance.next_actions[0]` 指向 `get_national_measurement_query({"job_id": "...", "wait_seconds": 15})`；
  - `state="failed"` 且 `explicit_retry_required=true` 时，建议返回 `next_actions[0]` 指向 `fetch_national_measurements({"job_id": "...", "retry_failed": true, "background": true})`，并保留 `completed_shards` / `point_count` / `shard_index`。
- **顶层可执行错误摘要**：建议在 `gaps[0].message` 顶层直接给出简明可执行原因（如缺失参数 `method`、`windows` 子项字段错误、`metric_not_declared_for_object_type`），避免被笼统的“国调查询失败”模板遮盖而仅留在 `gaps[].scope.detail`。
- **准确的工具 `annotations.readOnlyHint`**：建议对纯只读/幂等的发现与采样工具（如 `discover_national_measurements`、`sample_national_measurement_windows` 及状态读取工具）准确声明 `readOnlyHint: true`，便于调用方区分只读观测与任务变更操作。
- **统一的先验作用域元数据**：建议 `gateway://instance-profile/v1` 与工具回执 `provenance` 一致返回 `source_instance`、`catalog_revision`、`schema_fingerprint`，并确保 `gateway://instance-profile/v1` 在大批量量测任务期间仍可在 1s 内响应。

### 3.6 后台量测任务并发上限错误掩码问题（`background_workers`）

- **现象**：当上游 `fetch_national_measurements(..., background=true)` 已有 2 个活跃后台任务时，`epri_national_dispatch_bus/measurements.py` 抛出 `ValueError('Two background jobs already active')`，但 MCP 回执将其统一掩码为 `status: "error"`、`gaps[0].reason: "invalid_query"`（同时 `provenance.source_access_attempted: false`、`source_requests: 0`）。调用方难以区分“参数非法”与“后台槽位已满可退避重试”。
- **建议**：将该条件返回为可区分、可重试的错误码（例如 `reason: "background_worker_limit"`），并在 `gaps[0].scope` 中附带 `max_background_workers` 与当前活跃后台任务数，避免被归类为不可重试的 `invalid_query`。
