# 国调总线预计算特征服务接入实施计划

- **对应规约**：`docs/superpowers/specs/2026-12-24-national-precomputed-features-design.md`
- **工作分支**：`feat/national-precomputed-features-1224`
- **执行原则**：先形式化规约与单测，再实现适配器与前端标签；全程不修改 `capability-agent-kernel`。

## Task 1：Lean 4 与 TLA+ 形式化策略及回放门禁
- 新增 `tools/harness_verification/NationalFeaturesPolicy.lean`（7 个策略函数 + 完整定理 + `#print axioms` + `main` 输出决策表）。
- 新增 `tools/harness_verification/national_features_check.py`：验证定理、执行故障变异拒绝、生成：
  - `packages/capstone-agent/src/capstone_agent/national_features_policy_generated.py`
  - `packages/capstone-agent/src/capstone_agent/resources/national-features-policy-generated.mjs`
- 新增 `tools/harness_verification/NationalFeatures.tla`、`NationalFeatures.cfg` 与 `national_features_replay.py`（6 个单点故障 NF1–NF6，并接入 `tools/harness_verification/check.py`）。

## Task 2：阶段 1 & 2 数据网关适配器机械门禁（Node/JS）
- 新增 `packages/capstone-agent/src/capstone_agent/resources/national-features-adapter.mjs`：
  - 基于 `WeakMap(gateway)` 的 `(grant, catalog.revision, instance_id)` 会话/网关隔离状态管理；
  - 日特征 `coverage` / `extrema_semantics` / `source_extrema` 毫秒→北京时间确定性转换、并列时刻保留、线路双端独立、母线无电量、多日均值警示；
  - `feature_window_empty` 空窗保护与 `source_feature_*` / 超时 / 限流同批次熔断（拦截重试、换源、并发、分钟回退）；
  - 月特征 `query_national_month_features` 目录动态存在性门禁、参数卫生校验（禁 `interval`/`timeSpace`、校验已完成北京自然月 `YYYY-MM`）、禁止本地时间转毫秒、`bucket_duration_verified`/`month_coverage_verified` 未核实强制提示。
- 集成到 `general-data-gateway.mjs`（调用前门禁、`validateGatewayBatch` 串行门禁、`decisionContext` 投影）与 `tool-result-context.mjs`（`PREVIEW_PRIORITY_KEYS` 与 `resolutionPreview`）。
- 新增 `packages/capstone-agent/tests/test_national_features_adapter.mjs` 覆盖场景 V2–V6 与会话隔离。

## Task 3：阶段 3 SGAI 算例联动、质量标签与前端展示
- 更新 `gateway_model_artifact.py`：`PUBLIC_QUALITY_KEYS` 增加 `injection_verified`、`thermal_rating_verified`；`stage_national_case` 支持 `require_real_power_flow_ready=True` 门禁。
- 更新 `grid_case_catalog.py` 与 `grid_case_execution.py`：透传 `injection_verified` / `thermal_rating_verified`，计算 `overload_claim_allowed`，新增 `match_feature_timestamp_to_cases` 精确时刻对齐与候选分钟差输出。
- 更新 `packages/capstone-app/src/threadHttpTransport.ts` 与 `GridCaseWorkspace.tsx`：透传并展示 `injection_verified` / `thermal_rating_verified` 质量标签（无过载结论警示）。
- 新增 Python 测试 `packages/capstone-agent/tests/test_national_features_case_linkage.py` 并扩展 `GridCaseWorkspace.test.tsx` / `threadHttpTransport.test.ts`。

## Task 4：全套聚焦验证、local-dev 实网联调与收口合入
- 运行 Lean 4 校验、TLA+ `check.py`、Node 测试、Python `pytest` 与前端 Vitest。
- 重建 `local-dev`（`make capstone-local-rebuild`），对已连通网关验证工具目录兼容（含旧网关无月特征工具检查）及安徽电网 `2026-12-18` 调度负荷日峰谷实网验证。
- 提 PR 合入 `dev`，同步更新 `VERSION-CONTROL.md`、`PROJECT-OVERVIEW.html`（Playwright 校验）、`RESUME-NEXT-SESSION.md` 与 `JOURNAL.md`。
