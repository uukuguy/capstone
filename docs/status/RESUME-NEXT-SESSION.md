# Next-Session Handoff

> Updated: 2026-12-24 23:12 CST

内网暂未连通，已全部收口离线阶段五项交付（Kernel 零改动）：PR #851（`48d819b53`）Sample 02 多区域需求交付与 `object_id` 源编号拦截；PR #853（`7920d760a`）根治历史案例 `d55705` 轮询风暴与 6 组历史候选回归；PR #855（`407126bbc`）全 9 项 Lean 门禁、Node 699/699 全绿与通用离线量测回放评测框架；`local-dev`（`:5174` / `:8767`）已离线重建至 `b56b4cd19`（8/8 健康）；PR #858（`63a8f01c1`）落地电网振荡传播推演 P0 离线基准（14 定理 Lean + 6 反例 TLA+ + RK4 摇摆求解 + 零漂移静态布局 + 零外联 HTML/UTF-8 ZIP 打包回读）。内网泳道暂未变更（`dky3-dev`/`dky3-canary` `3f95aec16`、`dky3-stable` `e812f6d2f`）。

## 一、当前状态

- `dev` 与 `origin/dev` 已同步至最新代码基准 `63a8f01c1`（PR #858；含 PR #840–#857）。
- `dky3-dev`（`:5176`）与 `dky3-canary`（`:5175`）已同源部署运行 `3f95aec16`（后端 `9cd5be336cfd`、执行器 `6ebcb2fdb924`、App `63dec54507f6` / `d4936f060190`），均通过 `canary_compatibility_guard`、两次重启、浏览器版本核对（`Verified dky3-dev · 3f95aec16` / `Verified dky3-canary · 3f95aec16`）及真实 Atlas 网关探针与历史回读（`attempt_81532a59fdb711b4` / `attempt_02320a079f232c20`）。`dky3-stable`（`:5173`）维持 `e812f6d2f` 未动。
- `local-dev`（`:5174`）已重建运行 `b56b4cd19`（后端共享镜像 `d8155007e68d`、执行器 `5862238f3f36`，8/8 健康，预置 SGAI 算例 `['SGAI-AH4']`，容器内 PR #851/#853 运行时门禁与 Chrome 实页版本/鉴权核验通过）。
- 实战样本库进展：
  1. **样本 01（S01，`runs/dky3-1223/README.md`）**：**已完成执行链形式化收口与 Round 9 双轨 8/8 轮次盲测验证**（见 `runs/dky3-1223/validation-r9/REPORT.md`）：8/8 轮次全部 `attempt_completed`（0 超时、0 崩溃）、8/8 通过 TLC（`rc=0`，含 513 事件长迹）；Track A 线路有功 119/122（97.5%）`<0.1 MW`，Track B 第 5 轮自主解析 GBK XML `.g` 图产出 104 站/123 对主交付卡 `grid_topology_final.json`（`role=primary`，0 份 CSV 污染）。
  2. **样本 02（S02，`runs/dky3-offline/02/README.md`）**：离线验包通过（5,328 点），**已完成 Section 3 全部安全性质的 Lean 4 + TLA+ 形式化证明、`object_id_is_not_measurement_source` 适配器拦截落地及 3,791 事件离线回放审计（`runs/dky3-offline/02/FORMAL-AUDIT.md`）**；待内网连通后执行双场模型盲测。
  3. **11 组历史候选库（`runs/dky3-offline-history/README.md`）**：离线验包通过（11 案例、84 次执行、89,475 事件、1,060 文件引用、457 去重对象、0 缺失），**已完成全量摸底并将识别出的全部 6 项离线回归缺口（`d55705` / `245ae0` / `d22671` / `e7b549` / `dbebe5` / `c84109`）收口合入 `dev`**（见 `runs/dky3-offline-history/TRIAGE-MATRIX.md`）。

## 二、部署基准

| 环境 | 源码版本 | 状态 |
|---|---|---|
| local-dev | `b56b4cd19` | 已重建同源验证（后端 `d8155007e68d`、执行器 `5862238f3f36`，8/8 健康，App 锁定于 `.capstone-agent/local-dev-app`） |
| dky3-dev | `3f95aec16` | 已升级同源验证（后端 `9cd5be336cfd`、执行器 `6ebcb2fdb924`、App `63dec54507f6`，回退 `runtime.env.before-4a04addb48084cd7bc8c62295bb034c3`） |
| dky3-canary | `3f95aec16` | 已升级同源验证（共用后端/执行器、App `d4936f060190`，回退 `runtime.env.before-d95abb3ec408411ab82ed04a28cd7247`） |
| dky3-stable | `e812f6d2f` | 保持原状未动 |

## 三、本次完成

- **PR #858（`63a8f01c1`）**：电网振荡传播推演 P0 离线基准（Kernel 零改动，零省份/样本硬编码）：
  - **Lean 4 + TLA+ 形式化门禁**：新增 `OscillationPolicy.lean` + `oscillation_policy_check.py`（14 定理/0 公理/14 故障变异拒绝/569 决策，接入 `Makefile` `check-harness-lean` 达 10 项 Lean 门禁）与 `OscillationDelivery.tla`（`OD1`–`OD6` 6/6 故障反例与 Python 策略回放接入 `check.py`，全部 8 个 TLA+ 模型 + `WorkTrace` 零错通过）。
  - **纯离线计算、静态站名布局与确定性打包**：新增 `tools/grid_oscillation/`（`model_bundle.py` / `swing_solver.py` / `static_layout.py` / `delivery_packager.py`），实现并列双回与独立邻站分离、显式扰动源消歧、RK4 线性化摇摆方程与半步收敛/衰减门禁、非连通站保持 `unknown_uncomputed` 禁补零、固定视角时间无关站名布局及零外联独立 HTML + UTF-8 ZIP 打包与 SHA-256 双向回读验证；合成单测与 `test_image_layer_order.py` 13/13 通过，Chrome 1380×850 实测 201 帧布局改变 0 次、0 报错。
- **PR #855（`407126bbc`）**：全 9 项 Lean 门禁接入、3 项遗留测试回归修复与通用离线量测回放评测框架（Kernel 零改动）：
  - **Lean 门禁合流**：将 `national_features_check.py` 与 `requirement_delivery_check.py` 接入 `Makefile` `check-harness-lean`；全量 9/9 Lean 门禁实测通过（201 条定理、200 组故障变异拒绝）。
  - **测试基线清零**：修复 `investigation-skills.test.mjs`（补齐 `capstone-artifacts`）、`general-sdk-graph-errors.test.mjs`（对齐多槽位产物清单文案）与 `test_native_owned_execution.py`（断言 `authority_inactive` 终态契约 `status='failed'` / `native_execution_interrupted`）；全部 Node fixture 测试 **699/699 全绿**。
  - **通用离线量测回放与盲测评测**：新增 `tools/offline_replay/measurement_adapter.py` 与 `evaluator.py`（零样本硬编码），直接复用 `measurement_source_error` 与 `RequirementDelivery` 策略，保留 MW 符号与北京时间、按 `job_id` 恢复待返回任务并禁止对 `empty_unverified`/未覆盖窗口补零；`test_offline_measurement_replay.py` 合成单测及 Sample 02 快照冒烟（5,328 点 / 62 已核实序列 / 65 任务 / pending 任务恢复 96 点）与 `test_native_owned_execution.py` 共 **19/19 通过**，`test_image_layer_order.py` **8/8 通过**。
- **PR #853（`7920d760a`）**：根治 `d55705` 恢复轮询风暴并补齐 11 组历史候选库全部 6 项离线形式化回归（Kernel 零改动）：
  - **真实生产缺陷修复（`d55705` 23,880 次事件风暴）**：`native_owner_recovery.py` 将永久性 `native_result_retention_expired` 立即置为 `ineligible`；`thread_service.py` 增设 `MAX_NATIVE_DELIVERY_RECOVERY_CHECKS = 30` 上限门禁并在达限时经 Lean 策略 `admit_recovery_poll` 自动翻转为 `ineligible`，彻底杜绝死任务每 60 秒无限写库。
  - **形式化扩展与全覆盖回归**：`RequirementDelivery.lean` 扩展至 17 定理 / 16 变异拒绝 / 154 判定（新增 `permanentExpiryNeverRepolled`、`checkLimitStopsPolling`、`cancelledRefNeverRevivedBySameDigest`、`differentObjectNeverReusesData`、`affectedScopeInvalidatedAndUnaffectedPreserved`）；新增 `test_historical_candidate_regressions.py` 全覆盖 `d55705`、`245ae0`（409 取消资源不凭同摘要复活）、`d22671`（正文异常保留已发布图表）、`e7b549`（换厂防跨站沿用）、`dbebe5`（改指标局部失效保无关项）与 `c84109`（多省防截断与 `continue` 保进度），pytest 49 passed（0 failed）、Lean 17/17、TLA+ 6/6 回放全绿。
- **PR #851（`48d819b53`）**：Sample 02 多区域需求交付与源绑定形式化闭环（纯离线，Kernel 零改动）：
  - **Lean 4 + TLA+ 形式化门禁**：新增 `RequirementDelivery.lean`（12 定理 / 11 变异拒绝 / 126 判定）与 `RequirementDelivery.tla`（RD1–RD6，30 状态，6/6 故障反例回放接入 `check.py`），严格覆盖 A/B/C 最小脱敏反例、重复发布不得抵消缺件、输入 CSV 不计交付、未知可见性不得标记交付、下载摘要与业务因果分离，以及 4 项单变量变异拒绝。
  - **数据网关硬拦截**：在 `data_gateway_mcp.py`（`declared_object_ids` + `measurement_source_error`）、`data_gateway_relay.py`（单调用与批量预检）及 `general-data-gateway.mjs` 落地 `object_id_is_not_measurement_source`，根治 Sample 02 事件 1739–2765 将对象编号误作量测数据源的问题。
  - **全套离线验证与摸底**：`tools/harness_verification/check.py` 全 7 个 TLA+ 模型 + `WorkTrace` 全部零错通过，pytest 160/160、Node 21/21 全绿；产出 `runs/dky3-offline/02/FORMAL-AUDIT.md`（核对事件 3458/3542、3459/3543、3688/3779 三组重复发布摘要）与 `runs/dky3-offline-history/TRIAGE-MATRIX.md`（11 案例形式化覆盖与待补强清单）。
- **PR #849（`3f95aec16`）**：国调总线预计算特征服务形式化接入（阶段 1–3，Kernel 零改动）：
  - **形式化验证**：新增 `NationalFeaturesPolicy.lean`（12 定理 / 12 变异拒绝 / 218 决策）与 `NationalFeatures.tla`（NF1–NF6，182 状态，6/6 故障反例回放接入 `check.py`）。
  - **阶段 1–2 数据网关机械门禁**：在 `national-features-adapter.mjs` / `general-data-gateway.mjs` / `tool-result-context.mjs` 落地日特征覆盖/极值/毫秒→北京时间转换/`source_reported_only` 标注/交流线路双端独立/母线禁电量、`feature_window_empty` 空窗禁分钟回退、远端/限流/超时同批次熔断（`WeakMap(gateway)` 会话隔离）及 `query_national_month_features` 按目录动态显隐与未核实提示。
  - **阶段 3 SGAI 算例联动与质量标签**：在 `gateway_model_artifact.py` / `grid_case_catalog.py` / `grid_case_execution.py` / `GridCaseWorkspace.tsx` 透传展示 `injection_verified` 与 `thermal_rating_verified`，落地峰谷精确时刻匹配（无匹配展示候选分钟差、禁止静默替换）、`require_real_power_flow_ready` 门禁与过载结论门禁。
  - **验证与部署**：pytest 257+85、Node 103+42、Vitest 57/57、`tsc && vite build` 全绿；`local-dev`、`dky3-dev` 与 `dky3-canary` 均已升级并通过重启、浏览器版本与 Atlas 探针验证。

- **PR #845（`ae5b8ee91`）**：S01 盲测收口的形式化控制链修复（Kernel 零改动，零样本硬编码）：
  - **`Reader.lean` 新增 6 条定理（累计 72 条发布定理、75 组守卫变异拦截）**：`RepairRoute` 三分支（3 定理，区分 `toolOnly`/`directTextOnly`/`workOrDirectText`，根治本地 `bash` 完成后误导重算）与 `allowOpenToolLoader`（3 定理，静默发现未检索外部目录前收紧 `agent_tool_load` 至未激活本地工具，空转从 20 次归零）。
  - **提交门禁、指纹与长输出预览**：`_enforce_commit_gate` 补充防重算诊断并由 `_presentation_admitted` 拦截伪造 `TOOL(...)` 文本；`workMenu.published` 绑定 `gatewayActive`；`NativeMaterials.available()` 16 项窗口按 `attached -> 原始上传 -> 历史产物` 排序并引导解压入 `./tmp/`；`native-work.mjs` 对 `agent_resource_read`/`bash` 字符串整数做安全整数指纹规范化消除 AJV 强转 `InvalidPlan` 崩溃；`tool-result-context.mjs` 零增量预算保留首尾预览；`trace_check.py` TLC 超时升至 600s。
  - **验证回执**：Lean `reader_check.py` 72 定理/75 变异通过、pytest 509/509、Node 173/173；S01 Round 9 双轨 8/8 轮次完成且 8/8 TLC `rc=0`。

- **PR #840（`af06add11`）**：多节点 SGAI 预置算例清理与数据网关 IEEE 级真实算例交接：
  - `deploy/stage_sgai_presets.py` 增加 `--min-buses 4` 与 `station_equivalent` 自动分页发现，移除 6 个 2 节点局部单线实验（`SGAI-L01`–`L06`），仅保留 `SGAI-AH4`（4 节点/6 线路收敛）。
  - 发布 [docs/handoffs/2026-12-24-data-gateway-ieee-scale-sgai-cases.md](../handoffs/2026-12-24-data-gateway-ieee-scale-sgai-cases.md)。
- **PR #841（`b789f3a4a`）**：S01 实战驱动的通用执行链形式化修复（Kernel 零改动，零 S01 硬编码）：
  - **`Reader.lean` 新增 10 条定理（共 66 条发布定理、69 组故障变异拦截）**：
    - `MaterialBindMode`（4 定理 / `MATERIAL_BINDING_ROUTES`）：支持字面变量、精确 `resource_id`、动态 `CAPSTONE_INPUT_` 遍历与任务 `resources/` 扫描，保持无关命令零绑定并与已打开资源严格交集。
    - `allowWorkDeliver`（3 定理 / `ALLOW_WORK_DELIVER`）：统一 `projectWorkTools` 与 `decisionBrief` 修复提示门控，彻底消除 `draft='advance'` 时提示与 Schema 冲突。
    - `allowWorkChanges`（3 定理 / `ALLOW_WORK_CHANGES`）：纯本地文件精简模式隐藏网关图变更字段 `changes`（消除 35B 模型连续误传 `op`/`reason` 触发 `held` 的根因）。
  - **多主交付卡、只读目录契约与非表格时序门控**：`compactWork` 注入 `.capstone-products.json` 多 `slot` 主卡契约；`file_access` 显式声明 `read_only: true` 与未打开文件并行打开说明；非表格文件（`.zip`/`.json`/`.g`）隐藏 `agent_series_analyze` 防止失败探针污染 `bind_report`；AJV 校验错误剥离 `Received arguments:` 避免草稿泄漏并列出违规键名与允许键名。
  - **TLC `trace_check.py` 修复**：最终状态数正则锚定 `0 states left on queue.` 汇总行，并将 Java 堆由 `-Xmx512m` 升至 `-Xmx2g`。
  - **门禁与实测证据**：`make check-harness-lean` 7/7 全绿、pytest 24/24 + `test_native_work.py` 回归全绿、Node 97/97 全绿；S01 Track A（`thr_4446b7bdc837a91218b5`）自主产出两份 `role=primary` 独立 `slot` JSON 交付卡并验证 HTTP 下载 SHA-256 一致（电压 104/104 覆盖、96/104 站 `<0.01 kV`，有功 125/126 覆盖、11/126 `<0.1 MW`；TLC 61 & 288 事件 `rc=0`）；Track B（`thr_ee79b06ee2485d9244f3`）第 1 轮精准去重 104 站且前 5 轮全部通过 TLC（`rc=0`），第 6 轮在可写工作区解码 `structure_utf8.xml` 与中间 JSON 后于 1800s 时限超时。

## 四、下一阶段

1. **待内网连通后**：
   - 将最新 `dev`（含 PR #851 Sample 02 门禁与 PR #853 `d55705` 轮询风暴修复）按需滚动更新至 `local-dev` 及 `dky3-dev` / `dky3-canary`；
   - 在 `dky3-dev` / `dky3-canary` 实测国调预计算特征值安徽 2026-12-18 59559.062 MW / 12:38 场景与旧网关按月工具自动隐藏；
   - 开展 Sample 02 双场真实模型盲测。

## 五、必须延续的架构原则

- 状态机负责执行主线，按需唤醒模型；发现失误漏洞优先以 Lean 4 / TLA+ 形式化验证固化不变量。
- 严格遵守盲测纪律：绝不向被测会话注入解题脚本、校核答案、参考 SHA-256 或人工提示，生产代码绝不硬编码样本文件名或参考值。
- 保持四层归属边界（`Application -> Domain Pack -> Kernel -> Authority`），优先在应用/执行链层解决，避免非必要改动 `capability-agent-kernel`。

## 六、恢复入口

```bash
git status -sb
git log -5 --oneline
curl -fsS http://127.0.0.1:5174/api/v1/deployment-version
```

保留 `.observations/`、`runs/dky3-1223/`、`runs/dky3-offline/`、`runs/dky3-offline-history/` 及 `.grid-agent/acceptance/station-ranking-v1/` 离线验收资料。
