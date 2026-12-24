# 国调总线预计算特征服务接入设计规约

- **日期**：2026-12-24
- **分支**：`feat/national-precomputed-features-1224`（目标 `dev`）
- **上游交接来源**：
  - `data-gateway/docs/integration/2026-12-24-capstone-national-features-handoff.md`
  - `data-gateway/docs/integration/2026-12-24-national-precomputed-features.md`
  - `data-gateway/providers/epri-national-dispatch-bus/contracts/national_measurement_data.json`
- **所有权与架构边界**：遵循 `Application -> Domain Pack -> Kernel -> registered Authority`。零修改 `capability-agent-kernel`；所有协议适配与机械门禁均收口在 `tools/harness_verification/`、`packages/capstone-agent/`（data-gateway 适配器与 national-grid-case 适配器）以及 `packages/capstone-app/`（现有算例质量标签投影）。

---

## 1. 目标与分阶段边界

1. **阶段 1 — 日特征接入、投影与批次熔断**
   - 通过当前会话绑定网关的 `discover_national_bus` 发现能力并遵循 `business_resolution.state == "ready_for_daily_features"`、`choice_points` / `missing_inputs` 消歧与串行 `next_actions`（`prepare_national_query` → `read_national_result`）。
   - 代码层确定性执行日特征覆盖门禁、极值语义与毫秒→北京时间转换、单日/多日均值与积分电量约束、交流线路双端独立约束与母线无电量表述。
   - 代码层执行 `feature_window_empty` 空窗保护与远端/代理/限流/超时故障的同批次熔断（拦截重试、换源、并发探查、回退分钟扫描）。
2. **阶段 2 — 月特征动态能力门禁与参数/响应校验**
   - 严格以当前会话绑定网关的实时工具目录为准：旧版 DKY3 网关不含 `query_national_month_features` 时完全隐藏且不向模型输出月特征建议。
   - 存在该工具时，适配器校验 `month`（`YYYY-MM` 且为已结束的北京自然月）、拒绝 `interval`/`timeSpace`、仅交流线路允许携带已核实 `station_id`；响应端禁用毫秒转换、强制校验 `bucket_duration_verified` 与 `month_coverage_verified`（任一非 `true` 时注入 `"统计周期或整月覆盖未核实"`）并拦截稀疏行或未核实绑定下的全月统计结论。
3. **阶段 3 — SGAI 历史算例联动与质量标签展示（选项 1）**
   - 在现有算例契约与前端算例卡片/详情条中透传并展示 `injection_verified`、`thermal_rating_verified`；不新增专用特征查询 UI 面板。
   - 形式化门禁 `overload_claim_allowed`（必须同时满足 `real_power_flow_ready == true` 与 `thermal_rating_verified == true`）以及特征峰谷时刻联动 SGAI 算例时的精确时刻对齐与 `real_power_flow_ready == true` 门禁（无精确匹配时输出候选时刻与分钟时间差，禁止静默替换、跨设备拼峰或补齐演示参数）。
4. **会话与网关隔离**
   - 所有批次熔断状态、空窗记录、已观察声明与特征结果缓存均严格绑定 `(gateway.grant, gateway.catalog.revision, instance_id)`；切换会话或网关后立即隔离清零。

---

## 2. 形式化验证规约

### 2.1 Lean 4 策略：`tools/harness_verification/NationalFeaturesPolicy.lean`

定义如下可机械判定决策函数并由 Lean 4 证明（零 `sorry`、零自定义公理），由 `tools/harness_verification/national_features_check.py` 执行变异测试并生成同步策略表至：
- `packages/capstone-agent/src/capstone_agent/national_features_policy_generated.py`
- `packages/capstone-agent/src/capstone_agent/resources/national-features-policy-generated.mjs`

核心决策表：
1. **`admitDailyPeriodClaim(coverage)`**：
   - `complete` → `true`
   - `incomplete` / `incomplete_result` / `unknown` → `false`
2. **`dailyExtremaMode(objectType, extremaSemantics)`**：
   - `grid` + `verified_top_level` → `top_level_verified`
   - 非 `grid` 或 `source_reported_only` → `source_reported_only`
   - 定理证明：非 `grid` 对象永不返回 `top_level_verified`，且 `source_reported_only` 永不返回 `top_level_verified`。
3. **`allowIntegralEnergyClaim(objectType, isSingleDay)`**：
   - `bus` → `false`（母线电压永不宣称积分电量）
   - 仅功率类对象在 `isSingleDay == true` 时允许展示源报 `integral_power`（仍禁止标作结算电量）。
4. **`featureFailureAction(failureKind)`**：
   - `none` → `allow_continue`
   - `feature_window_empty` → `preserve_empty_no_minute_fallback`
   - `proxy_error` / `service_error` / `invalid_response` / `timeout` / `rate_limit` → `stop_batch_immediately`
   - 定理证明：任一远端/限流/超时故障必返回 `stop_batch_immediately`，且 `feature_window_empty` 永不回退分钟扫描或补零。
5. **`admitMonthlyTool(catalogHasMonthTool)`**：
   - `true` 仅当 `catalogHasMonthTool == true`（旧网关严格关闭）。
6. **`admitMonthlyFullPeriodClaim(catalogHasMonthTool, bindingVerified, bucketDurationVerified, monthCoverageVerified, hasCompleteRows)`**：
   - 仅当全部 5 项为 `true` 时允许全月统计结论；任一 `bucketDurationVerified == false` 或 `monthCoverageVerified == false` 必须触发未核实提示。
7. **`admitFeatureCaseLinkage(gatewayBound, exactTimeMatch, demoOnly, powerFlowReady, realPowerFlowReady, thermalRatingVerified, action)`**：
   - `read_case_for_real_powerflow` 仅当 `gatewayBound && exactTimeMatch && !demoOnly && powerFlowReady && realPowerFlowReady`；
   - `claim_overload` 仅当 `read_case_for_real_powerflow` 成立且 `thermalRatingVerified == true`。
   - 定理证明：无精确时刻匹配永不放行、未就绪 `real_power_flow_ready == false` 永不放行、未核实 `thermal_rating_verified == false` 永不允许过载结论。

### 2.2 TLA+ 时序协议：`tools/harness_verification/NationalFeatures.tla`

接入 `tools/harness_verification/check.py` 与 `tools/harness_verification/national_features_replay.py`，验证 6 项不变量并注入 6 项单点故障：
- `nf1_unresolved_choice` → `NF1_SerialDiscoveryToRead`
- `nf2_retry_after_error` → `NF2_StopOnFeatureError`
- `nf3_minute_fallback_on_empty` → `NF3_EmptyWindowNoMinuteFallback`
- `nf4_old_gateway_month_call` → `NF4_MonthlyCatalogGate`
- `nf5_cross_gateway_reuse` → `NF5_GatewaySessionIsolation`
- `nf6_fuzzy_or_unready_case_load` → `NF6_CaseLinkageStrictMatch`

---

## 3. 适配器与运行时设计

### 3.1 JS 数据网关适配器（`general-data-gateway.mjs` + `tool-result-context.mjs` + `national-features-adapter.mjs`）

新增独立模块 `packages/capstone-agent/src/capstone_agent/resources/national-features-adapter.mjs`（聚焦预计算特征机械逻辑，避免 `general-data-gateway.mjs` 膨胀）：
- **会话隔离状态机**：`WeakMap(gateway)` 维护 `{ grant, catalogRevision, instanceId, batchStopped, emptyWindows, featureDiscoveries }`。一旦 `(grant, catalogRevision, instanceId)` 变化即重建。
- **调用前门禁（`checkNationalFeatureCall`）**：
  - 批次熔断生效时，拒绝同类特征准备/读取、换源重试与分钟量测查询（抛出明确阻断错误，保留原错误类型与关联 ID）。
  - 空窗记录命中时，拦截对同一对象/窗口的分钟回退扫描。
  - `validateGatewayBatch` 拦截针对 `prepare_national_query` / `read_national_result` / `query_national_month_features` 的批量并发执行，强制串行。
  - 对 `query_national_month_features` 检查：当前目录必须发布该工具；禁止 `interval`/`timeSpace`；校验 `month` 匹配 `^\d{4}-(0[1-9]|1[0-2])$` 且早于当前北京自然月。
- **回执解析与投影（`inspectNationalFeatureReceipt`）**：
  - 识别日特征结果（`data.daily_features` / `business_resolution.state == "ready_for_daily_features"`）、月特征结果（`query_national_month_features` 响应）与特征类故障（`feature_window_empty`、`source_feature_proxy_error`、`source_feature_service_error`、`source_feature_invalid_response`、限流/超时）。
  - 确定性将毫秒时间戳转为北京时间 `YYYY-MM-DD HH:mm:ss+08:00`（并列时刻完整保留）；月特征保持原本地时间字符串。
  - 生成结构化 `national_features_projection` 附加到 `decisionContext`：包含 `coverage_verdict`、`extrema_mode`、`formatted_extrema`、`warnings`、`missing_days`、`issues`、`line_ends_independent`、`energy_claim_allowed`、`monthly_verification_notice`、`stop_rule` 与 SGAI 算例联动建议（仅列精确时刻，严禁替换）。
- **`tool-result-context.mjs`**：
  - 扩充 `PREVIEW_PRIORITY_KEYS` 覆盖日/月特征核心字段；
  - 扩充 `resolutionPreview` 透传 `choice_points` 概要与 `ready_for_daily_features` 状态。

### 3.2 Python 侧算例与质量标签适配器

- **`gateway_model_artifact.py`**：
  - `PUBLIC_QUALITY_KEYS` 新增 `injection_verified`、`thermal_rating_verified`。
  - `stage_national_case` 新增可选参数 `require_real_power_flow_ready: bool = False`（默认 `False` 保持既有 `branch`/`station_equivalent` 兼容；当 `True` 时在调用 `read_national_grid_case` 之前检查 `metadata['quality']['real_power_flow_ready'] is True`，否则抛出 `ModelArtifactError('model_artifact_real_power_flow_not_ready')`）。
- **`grid_case_catalog.py` & `grid_case_execution.py`**：
  - `project_case` 与执行回执透传可选布尔字段 `injection_verified`、`thermal_rating_verified`（支持来自 `row` 顶层或 `row["quality"]`）。
  - 在执行回执中新增 `overload_claim_allowed: bool`（由 `NationalFeaturesPolicy` 决定：仅当 `real_power_flow_ready is True and thermal_rating_verified is True` 时为 `True`）。
  - 新增纯函数 `match_feature_timestamp_to_cases(target_timestamp, cases)`：
    - 仅精确匹配同一北京时刻且 `real_power_flow_ready is True` 时返回 `admitted=True`；
    - 无精确匹配时返回 `admitted=False`、`reason="no_exact_timestamp_match"` 以及按绝对分钟差排序的 `candidates: [{case_id, observation_time, delta_minutes, real_power_flow_ready, injection_verified, thermal_rating_verified}]`，永不静默替代；
    - 精确时刻存在但 `real_power_flow_ready is False` 时返回 `admitted=False`、`reason="case_not_real_power_flow_ready"`。
- **`packages/capstone-app/`（选项 1 最小增量）**：
  - `threadHttpTransport.ts` 与 `GridCaseWorkspace.tsx`：为 `GridCaseBase` 补充可选 `injection_verified?: boolean` 与 `thermal_rating_verified?: boolean` 校验与展示标签（在现有算例卡片/状态栏显示“注入已核实/未核实”、“热稳定限额已核实/未核实”，`thermal_rating_verified === false` 时提示不可据此判定设备过载）。

---

## 4. 验收矩阵

| 编号 | 场景 | 验证方式 |
| --- | --- | --- |
| V1 | Lean 4 `NationalFeaturesPolicy.lean` + 变异拒绝 + TLA+ `NationalFeatures.tla`（NF1–NF6） | `python3 tools/harness_verification/national_features_check.py` + `check.py` |
| V2 | 安徽电网 2026-12-18 调度负荷日峰谷（59559.062 MW @ 12:38、41980.370 MW @ 06:03） | Node + Python 离线单测 + `local-dev` 实网联调 |
| V3 | 非电网对象 `source_reported_only`、交流线路双端独立、母线无积分电量 | Node + Python 离线单测 |
| V4 | `feature_window_empty` 空窗保护（无补零、禁分钟回退） | Node 离线单测 + TLA+ `NF3` |
| V5 | `source_feature_proxy_error` / `service_error` / 超时 / 限流立即熔断（禁重试/换源/并发/分钟回退） | Node 离线单测 + TLA+ `NF2` |
| V6 | 旧网关隐藏 `query_national_month_features`；新网关本地时间与未核实提示 | Node 离线单测 + TLA+ `NF4` + `local-dev` 实网检查 |
| V7 | SGAI 峰谷时刻精确匹配、`real_power_flow_ready` 阻断、`injection_verified` / `thermal_rating_verified` 透传与前端展示、会话/网关隔离 | Python `pytest` + Vitest + TLA+ `NF5`/`NF6` |
