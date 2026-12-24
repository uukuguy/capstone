# 数据网关电网算例接入与状态机可验证执行设计（P0）

后续扩展提案 · [电网振荡传播推演与离线汇报](./2026-12-24-grid-oscillation-report.md)。沿用模型身份与来源回执，另行准入合成场景，保持本设计的专业计算门槛不变。

状态：设计评审稿（2026-12-22）。本设计确立数据网关真实历史电网算例在 Capstone 中的长期专业分析架构，定义 P0（算例发现、类 `IEEE-39` 打开、pandapower 与 PyPSA 计算闭环、形式化可验证控制）的精确边界，并为 P1（拓扑与结果联动）和 P2（扩展专业分析）固化共享状态锚点。本文件不宣称已完成实现或部署验收。

前置基线：
- [框架四层架构](../../architecture/capstone-framework.md)
- [企业资源设计第 9 节](2026-10-15-enterprise-design-final.md)
- [网关模型准入设计](2026-10-26-gateway-authority-admission-design.md)
- [推理执行链重设计](2026-12-21-reasoning-execution.md)
- [任务契约架构基线](2026-12-21-harness-task-contract.md)
- [形式化验证与实现对照](../../../tools/harness_verification/README.md)
- [规范工作清单](../plans/2026-10-16-enterprise-unified-execution.md)

---

## 1. 目标与双方职责边界

将真实历史电网算例建设为 Capstone 的长期专业分析能力，使数据网关（r38 及后续版本）新增的任何电网算例均可自动发现和使用，无需逐个适配。

| 责任方 | 职责范围 | 明确不负责 |
|---|---|---|
| **数据网关（r38+）** | 真实数据、模型构建、历史断面、算例版本（`case_id`、`model_revision`、`artifact_ref`）、能力与质量声明（`case_kind`、`engines`、`demo_only`、`power_flow_ready`、`real_power_flow_ready`、`source_gaps`） | 不负责 Capstone 工作区交互、求解执行、智能体推理与前端可视化 |
| **Capstone** | 算例工作区、宿主制品中转与完整性核验、确定性计算引擎（`grid-simulator`、`pypsa-model-authority`）、专业智能体分析、拓扑与计算结果交互可视化 | 不编造缺失参数或演示参数、不越权修改数据网关质量声明、不硬编码具体电网或算例名单 |

在 Capstone 内部严格维持 `Application -> Domain Pack -> Kernel -> registered Authority` 四层所有权边界：
- **Kernel（`capability-agent-kernel`）** 保持领域中立，只提供既有 `Work`、`WorkJournal`、`read_plan`、修订隔离、回执结算、引用复用与冷恢复能力，不引入任何电网或数据网关语义。
- **Application（`capstone-agent`、`capstone-app`）** 负责会话绑定网关的只读发现/筛选、宿主制品代理、动态算例工作区条目、形式化生成能力表查询及结果/拓扑视图。
- **Domain Pack（`pandapower-domain-pack`、`pypsa-network-modeling-domain-pack`、`pypsa-power-operations-domain-pack`）** 负责专业语义工具声明、结果投影与证据准入。
- **Registered Authority（`grid-simulator`、`pypsa-model-authority`）** 负责凭宿主签发的任务绑定 `input_ref` 做有界纯数据导入、确定性计算与不可变证据持久化。

---

## 2. 已有实现评估与复用基线

归档提交 `618340180`（恢复标签 `archive/20261222/case-workbench`）提供了会话绑定网关只读目录（`grid_case_catalog.py`）、`POST /api/v1/threads/{thread_id}/grid-sources/data-gateway/cases` 与初步面板 `GridCaseWorkspace.tsx`。P0-A 将基于 `dev` 整合并升级该实现，补齐以下缺口：

1. 取消对 `real_power_flow_ready=true` 的硬拒绝，按网关声明区分**拓扑模型**、**局部计算实验**（如单线潮流 `branch`、输电断面复算 `section`）与**完整运行算例**。
2. 补齐按**电网（`grid`）**、**算例类型（`case_kind`）**、**历史时刻（`history_at`）**筛选，不再只做单一类别翻页。
3. 补齐宿主侧 `get_national_grid_case` 与 `read_national_grid_case` 中转，不再仅生成对话草稿。
4. 扩展 [thread_model_workspace.py](../../../packages/capstone-agent/src/capstone_agent/thread_model_workspace.py) 与 [ThreadModelDirectory.tsx](../../../packages/capstone-app/src/ThreadModelDirectory.tsx)，支持像打开 `IEEE-39` 一样在会话内打开真实电网算例。
5. 复用 [gateway_model_artifact.py](../../../packages/capstone-agent/src/capstone_agent/gateway_model_artifact.py) 与 [artifact_import.py](../../../packages/grid-simulator/src/grid_simulator/artifact_import.py) 打通 pandapower 计算闭环，并在 [pypsa-model-authority](../../../packages/pypsa-model-authority/src/pypsa_model_authority/operations.py) 补齐对称的 NetCDF/制品导入与非优化交流潮流能力。

---

## 3. 结合状态机驱动、形式化可验证推理执行链

本设计遵循[推理执行链重设计](2026-12-21-reasoning-execution.md)的核心原则：**状态机负责执行主线，按需唤醒模型；形式化验证负责可判定行为的确定性保证；模型负责业务理解、分析和判断。**

```mermaid
flowchart TD
  U["用户操作 / 自然语言指令"] --> A["应用核验会话网关锁定与工作修订"]
  A --> P["查 GridCasePolicy 生成表判定许可动作"]
  P -->|"禁止（未绑定 / demo_only / 拓扑禁算 / 缺引擎）"| B["确定性阻断：保留已核验事实 + 缺口 + 合法下一步"]
  P -->|"结构化打开 / 计算入口"| RP["应用向 Work 提交 typed read_plan（零模型唤醒）"]
  P -->|"开放分析指令"| J["写入 WorkJournal，待明确判断问题出现时唤醒模型"]
  RP --> R["Reference.lean 判定：recall 复用回执 / refresh 重绑求解"]
  R -->|"命中同版已验回执"| V["直接投影权威结果（不重下、不重算、零唤醒）"]
  R -->|"未命中 / 切换时刻或引擎 / 显式重算"| H["宿主按依赖执行：拉取分片 -> 签发 input_ref -> Authority 导入 -> 求解"]
  H --> E["回执、修订与证据写入 WorkJournal"]
  E -->|"收敛且无需解读"| D["Acceptance / Reader 核验后交付成果 + 依据 + 合法下一步"]
  E -->|"不收敛 / 偏差异常 / 用户需专业解读"| W["带精确状态视图按需唤醒模型"]
  W --> D
```

### 3.1 机械推进与按需唤醒的精确切分
- **零模型唤醒操作**：目录发现、按电网/类型/时刻筛选、打开算例条目、分片拉取与 SHA256 核验、向 `grid-simulator` 或 `pypsa-model-authority` 导入并求解显式选定算例、输电断面成员求和复算、回看已验结果。以上均通过应用受控路由或向 `Work` 提交显式 `read_plan` 完成。
- **按需唤醒模型**：用户提出开放式电网分析问题、比较多个时刻差异、解释潮流不收敛或断面偏差原因、调整运行方式或提出工程建议。模型仅接收与当前未决问题直接相关的已核验事实视图，不得替代宿主校验能力声明或直接操作原始文件。

### 3.2 复用既有形式化验证契约
- **调度与修订隔离（`Control.lean`）**：切换算例、历史时刻或计算引擎单调推进工作修订；旧修订或失权执行者的迟到回执被自动忽略（`staleIgnored`、`unownedIgnored`）。
- **引用复用（`Reference.lean` / `work-reference/3`）**：同一会话内再次查看或引用同一 `(case_id, observation_time, engine, artifact_ref)` 的已验权威结果时直接 `recall`；切换时刻、切换引擎或显式要求重算时必须 `refresh`。
- **交付核验与下一步（`Acceptance.lean`、`Reader.lean`、`HANDOFF.md`）**：
  - 数值型结论（节点电压、支路功率、负载率、网损、断面差值）在 `measurement-delivery/7` 下必须绑定本轮已准入的 Authority `result_ref` / `evidence_ref`；未绑定数值触发复核，不直接宣称完成。
  - 纯拓扑算例、引擎不可用或潮流不收敛时，按受限交付保留已核验事实（拓扑概要、双端量测原值、`NonConvergenceEvidence`）、逐项列明缺口（`everyGapNamed`），并仅提供当前能力表允许的下一步（`nextStepOffered`）。

---

## 4. 新增形式化规格（Lean 4 与 TLA+）

沿用 [tools/harness_verification](../../../tools/harness_verification/README.md) 的离线证明、有限判定表生成与轨迹回放体系。在线请求不调用 Lean 或 TLC。

### 4.1 Lean 4 能力准入规格：`tools/harness_verification/GridCasePolicy.lean`

定义算例动作的纯可判定准入函数 `admitCaseAction`，输入全部来自宿主已核验的会话网关状态、网关目录声明与本地注册表：
- `gateway_bound : Bool`
- `case_kind : CaseKind`（`topology | branch | section | full`）
- `demo_only : Bool`、`power_flow_ready : Bool`、`real_power_flow_ready : Bool`、`allow_demo : Bool`
- `engine_declared : Bool`、`engine_admitted : Bool`
- `action : CaseAction`（`open_topology | run_ac_powerflow | run_section_recalc | claim_full_operating_case`）

必须证明的定理（并配置对应单条件删除的负向故障变体，删除任一前提必须令对应定理失败）：
1. `unboundDenied`：`gateway_bound = false` 时拒绝所有动作。
2. `demoBlockedByDefault`：`demo_only = true` 且 `allow_demo = false` 时拒绝所有导入、计算与真实运行声明。
3. `contradictoryQualityBlocked`：`real_power_flow_ready = true` 且（`power_flow_ready = false` 或 `demo_only = true`）时，拒绝所有计算与交付声明。
4. `topologyCannotSolve`：`case_kind = topology` 或 `power_flow_ready = false` 时，禁止 `run_ac_powerflow` 与 `claim_full_operating_case`；当 `case_kind = topology`（且满足绑定与非未授权演示约束）时允许 `open_topology`。
5. `sectionOnlyRecalc`：`case_kind = section` 时，允许 `run_section_recalc`（仅当网关同时提供关联拓扑视图引用时允许 `open_topology`），禁止 `run_ac_powerflow` 与 `claim_full_operating_case`。
6. `localExperimentNoOverclaim`：`real_power_flow_ready = false` 时，禁止 `claim_full_operating_case`。
7. `engineMustMatchBothSides`：`run_ac_powerflow` 允许当且仅当 `engine_declared = true` 且 `engine_admitted = true` 且质量与类型条件全部成立。

生成产物（由 `tools/harness_verification/grid_case_check.py --write` 生成并由 `make check-harness-lean` 校对）：
- 后端表：`packages/capstone-agent/src/capstone_agent/grid_case_policy_generated.py`
- 前端表：`packages/capstone-app/src/gridCasePolicy.generated.json`（与 `versionPolicy.generated.json` 保持同一生成校验模式）

此设计保证 **Kernel 保持零电网语义**，同时前端按钮可用态、API 路由校验、宿主派发守卫与 Domain Pack 准入共用同一份经 Lean 证明的判定表。

### 4.2 TLA+ 状态机与回放：`tools/harness_verification/GridCase.tla` + `grid_case_replay.py`

在有限状态空间（2 个算例/时刻、2 个引擎、1 次中途切换、1 次迟到回执、1 次可恢复重启、1 次不收敛）内验证六项控制性质，并将 TLC 反例逐步回放到真实 `capstone-agent` + `WorkJournal` + [electricalElementMap.ts](../../../packages/capstone-app/src/electricalElementMap.ts) 接口：
- **GC1（会话网关锁定）**：未绑定或跨实例的拉取/导入请求被拒绝。
- **GC2（能力守卫）**：任意已派发的导入或求解动作均满足 `GridCasePolicy`。
- **GC3（切换零串扰，直通 P1）**：切换算例、历史时刻或引擎推进修订后，旧 `case_id` / 旧 `observation_time` / 旧 `revision` 的迟到回执不得写入当前上下文或叠加到新视图。
- **GC4（机械操作零多余唤醒）**：发现、打开、导入、求解与结果复用链路不得触发无判断需求的模型调用。
- **GC5（权威绑定交付）**：计算结果展示与拓扑叠加必须同时绑定 `case_id`、`observation_time`、`artifact_ref`、`authority_ref`、`run_ref` 且 `solver_status = converged`；未收敛时阻断叠加并保留诊断证据。
- **GC6（重启可恢复与幂等）**：进程重启后从 `WorkJournal` 恢复已签发 `input_ref`、`import_receipt_ref` 与 `result_ref`，不重复拉取同一不可变制品，不丢失已保存成果。

**形式化验证边界声明**：Lean 与 TLA+ 仅覆盖上述可判定控制、准入、修订隔离与绑定性质。潮流数值精度、数据网关原始量测完备性、以及自然语言分析质量由注册 Authority 计算测试、本机 r38 实测联调与业务样本独立验收。

---

## 5. 分阶段组件设计与数据流

### 5.1 P0-A：契约固化、算例发现与「类 IEEE-39」打开

1. **r38 契约固化前置门禁**：
   - 在编写协议解析代码前，先通过一次授权本机 r38 联调导出 `list_national_grid_cases`、`get_national_grid_case`、`read_national_grid_case` 的工具 schema 与脱敏样例（覆盖拓扑模型、单线潮流实验、输电断面复算三类），固化至 `packages/capstone-agent/tests/fixtures/national_grid_cases/`。协议字段解析以实测 schema 为唯一准绳，不臆测未声明字段。
2. **只读发现与筛选（`packages/capstone-agent/src/capstone_agent/grid_case_catalog.py` & [grid_source_http.py](../../../packages/capstone-agent/src/capstone_agent/grid_source_http.py)）**：
   - 仅开放会话绑定路由 `POST /api/v1/threads/{thread_id}/grid-sources/data-gateway/cases`（拒绝无会话全局路由）。
   - 验证工具目录中 `list_national_grid_cases` 的 `readOnlyHint=true`、`destructiveHint=false` 与 `tool_hashes` 后调用。
   - 支持按 `grid`、`case_kind`（`topology` / `branch` / `section` / `full`）、`history_at`（或时间范围）和 `page` 筛选查询，原样投影 `case_id`、`name`、`grid`、`kind`、`observation_time`、`engines`、`demo_only`、`power_flow_ready`、`real_power_flow_ready`、`source_gaps` 及类型化预览字段，并附带由 `grid_case_policy_generated.py` 计算出的 `allowed_actions`。
   - 对无法通过协议校验或质量标记自相矛盾的条目确定性拒收，绝不填充默认或演示参数。
3. **动态算例工作区条目（[thread_model_workspace.py](../../../packages/capstone-agent/src/capstone_agent/thread_model_workspace.py) & [ThreadModelDirectory.tsx](../../../packages/capstone-app/src/ThreadModelDirectory.tsx)）**：
   - 在 `ModelWorkspace` 条目中新增可选字段 `source_case`（schema `capstone-gateway-case-entry/1`），记录 `gateway_connection_id`、`gateway_instance_id`、`case_id`、`grid`、`case_kind`、`observation_time`、`engines`、`quality`、`artifact_ref`（打开后绑定）与 `capability_tier`（`topology_only` / `local_experiment` / `full_operating_case`）。
   - 既有静态注册模型（`IEEE-39`、`PyPSA-39` 等）不带 `source_case`，保持 100% 向后兼容；受相同 `MAX_OPEN_MODELS` 与 `MAX_WORKSPACE_BYTES` 容量契约约束。
   - 用户可在模型目录「真实电网算例」标签页或从[电气模型工作区](../../../packages/capstone-app/src/ElectricalModelWorkspace.tsx)进入 `GridCaseWorkspace`，按电网、算例类型、历史时刻选择算例并一键「打开」，打开后像 `IEEE-39` 一样进入当前会话的已打开模型列表与工作区上下文。

### 5.2 P0-B：宿主制品桥、pandapower 与 PyPSA 计算闭环

1. **宿主制品中转扩展（[gateway_model_artifact.py](../../../packages/capstone-agent/src/capstone_agent/gateway_model_artifact.py)）**：
   - 抽象只读传输适配器，同时兼容既有 `get_network_model_artifact` / `read_network_model_artifact` 与新增 `get_national_grid_case` / `read_national_grid_case`。
   - 分片流式拉取目标引擎制品（pandapower 压缩包或 PyPSA NetCDF/归档），独立强制**传输/存储配额**与**解析处理预算**（符合[企业资源设计第 9 节](2026-10-15-enterprise-design-final.md)）；核对总字节、SHA256、有效期、质量标记与 `gateway-element-map/1`（如随包提供）。
   - 原子写入任务私有的 `0700` 目录 `inputs/objects/` 与 `inputs/grants/`，结合 `application-model-input-binding.json` 签发不可变 `input:sha256:...` grant；不向模型上下文或前端泄露文件路径、原始字节或网关凭据。
2. **pandapower 闭环（`grid-simulator` + `pandapower-domain-pack`）**：
   - 复用既有 `model.artifact.import`（[model.artifact.import.json](../../../packages/grid-simulator/src/grid_simulator/capabilities/definitions/model.artifact.import.json) 与 [artifact_import.py](../../../packages/grid-simulator/src/grid_simulator/artifact_import.py)）准入 `input_ref`，获得 `context_ref`、`revision_ref`、`mapping_ref`、`import_receipt_ref`。
   - 执行既有 `analysis.powerflow.ac.run` 等确定性求解能力，输出权威 `result_ref`、`evidence_ref` 与结果投影（节点电压、支路有功/无功、负载率、网损、局部实验双端量测差值）。
3. **PyPSA 闭环（`pypsa-model-authority` + `pypsa-network-modeling-domain-pack` + `pypsa-power-operations-domain-pack`）**：
   - 在 `packages/pypsa-model-authority/src/pypsa_model_authority/` 新增 `artifact_import.py` 与能力 `model.artifact.import`：
     - 严格镜像 `grid-simulator/artifact_import.py` 的安全模型：核验 `application-model-input-binding.json`、拒收符号链接与超预算对象、校验 SHA256 与三项质量标记（默认 `allow_demo=False`）。
     - 在 [store.py](../../../packages/pypsa-model-authority/src/pypsa_model_authority/store.py) 扩展不可变修订格式 `pypsa-model-revision/1.2`（`source_kind: "granted-gateway-netcdf"`），复用 `pypsa.Network(...)` 安全加载并签发 `model_ref`、`import_receipt_ref` 与质量/映射摘要。
   - 在 `pypsa-network-modeling-domain-pack` 发布 `model.artifact.import` 语义工具；在 `pypsa-power-operations-domain-pack` 增加独立的非优化交流潮流能力 `operations.ac_powerflow`（复用 `power_operations.py` 中的交流潮流校验路径，与 `operations.dispatch` / `operations.congested_opf` 明确分离，不以优化调度冒充潮流求解），输出权威 `result_ref`、`evidence_ref` 与节点/支路指标。
4. **输电断面复算（`section`）闭环**：
   - 按 `GridCasePolicy` 仅开放成员有功求和与上报值比对，由宿主基于网关返回的成员数据执行确定性算术核验，展示成员明细、求和值、上报值与偏差，不强行送入交流潮流引擎。
5. **结果展示与 P1 锚点预留**：
   - 算例工作区与 [ThreadModelPane.tsx](../../../packages/capstone-app/src/ThreadModelPane.tsx) 展示权威计算结果面板，显式标明「算例类别（局部实验 / 完整算例）、历史时刻、引擎版本、`authority_ref`、`run_ref`、收敛状态与来源缺口」。
   - 同步保留 `case_id`、`observation_time`、`model_ref`、`model_revision`、`artifact_ref`、`mapping_ref`、`authority_ref`、`run_ref` 作为 P1 阶段调用 [electricalElementMap.ts](../../../packages/capstone-app/src/electricalElementMap.ts)（`bindElectricalResults`）与 [ElectricalModelWorkspace.tsx](../../../packages/capstone-app/src/ElectricalModelWorkspace.tsx) 联动拓扑的统一绑定键。

---

## 6. 错误处理与安全不变量

| 异常情形 | 确定性行为 | 禁止行为 |
|---|---|---|
| 会话未绑定网关或切换跨实例 | 返回 `409 gateway_bound_instance_unavailable` / 阻断派发 | 不自动回退其他网关实例 |
| `demo_only=true`（且未显式授权）或质量标记冲突 | 返回 `model_artifact_demo_not_authorized` / `model_import_rejected` | 不自动补全演示参数，不将演示模型当作真实运行算例 |
| 纯拓扑算例触发计算 | `GridCasePolicy` 阻断并返回能力缺口与合法下一步（仅看拓扑） | 不构造假负荷/假电源强行求解 |
| 交流潮流不收敛 | 持久化权威 `NonConvergenceEvidence`，阻断结果覆盖层，保留拓扑/量测与诊断建议 | 不返回猜测或部分发散数值作为有效结果 |
| 分片拉取超时、哈希不匹配、归档路径越界或符号链接 | 清理临时 `.part` 文件，返回固定诊断码，保留原有已打开算例状态 | 不泄露上游错误原文或网关凭据，不覆盖已有合法 grant |
| 切换算例 / 历史时刻 / 引擎时旧请求晚到 | 递增 revision 与 `AbortController` 取消在途请求；状态机丢弃旧修订回执 | 旧算例或旧时刻结果不得污染当前上下文 |

---

## 7. 验证与验收矩阵

遵循非发布操作「聚焦本地检查 + 按需轻量化 CI」原则，P0 分四层验证：

1. **形式化验证门禁**：
   - `make check-harness-lean`：校对 `GridCasePolicy.lean` 全部 7 条定理、公理白名单、负向故障变体（每删一条件必失败）以及前后端生成表与可执行规格 100% 一致。
   - `GridCase.tla` + `grid_case_replay.py`：TLC 无故障遍历通过 + 6 类故障注入反例在真实 `capstone-agent` / `WorkJournal` / `electricalElementMap.ts` 上全部被检出。
2. **后端与引擎单元测试**：
   - `packages/capstone-agent/tests/test_grid_cases.py`（基于 r38 脱敏夹具覆盖三类算例、筛选、质量阻断、零唤醒 `read_plan`）。
   - `packages/capstone-agent/tests/test_gateway_model_artifact.py`（`get_national_grid_case` / `read_national_grid_case` 分片、哈希、预算、安全路径）。
   - `packages/capstone-agent/tests/test_thread_model_workspace.py`（外部算例条目与 `IEEE-39` 兼容性）。
   - `packages/grid-simulator/tests/test_artifact_import.py` 与新增 `packages/pypsa-model-authority/tests/test_artifact_import.py`（合法导入 + AC 潮流求解、越权/篡改/符号链接/demo 阻断）。
3. **前端组件测试（Vitest + TypeScript + Vite 构建）**：
   - `GridCaseWorkspace.test.tsx`、`ThreadModelDirectory.test.tsx`、`ElectricalModelWorkspace.test.tsx`、`electricalElementMap.test.ts`：覆盖三类算例徽章、筛选、能力表一致禁用态、打开与切换竞态、结果展示。
4. **本机 r38 联调验收（`local-dev`）**：
   - 打开 1 个真实电网拓扑模型（验证禁止求解与拓扑可查看）；
   - 打开 1 个真实局部历史潮流算例，分别通过 **pandapower** 与 **PyPSA** 完成导入、交流潮流求解与权威结果展示（核对双端量测对照）；
   - 打开 1 个输电断面复算样本并核对成员和与上报值差异；
   - 回归验证现有 `IEEE-39` / `PyPSA-39` 打开与计算链路零退化。

---

## 8. 长期演进衔接（P1 与 P2 摘要）

- **P1（电网拓扑与计算结果联动，独立设计稿）**：打开算例自动联动 [ElectricalModelWorkspace.tsx](../../../packages/capstone-app/src/ElectricalModelWorkspace.tsx) 对应拓扑；支持设备选择、量测查看、元件定位与上下游关联；通过 `bindElectricalResults`（`gateway-element-map/1`）将潮流方向、功率、电压、损耗映射到拓扑图；支持从图上选设备发起受控智能体分析；切换算例或历史时刻同步更新拓扑与计算上下文（复用本设计的 GC3/GC5 状态约束）。
- **P2（持续扩展专业分析能力，分专题设计）**：多时刻历史断面对比、潮流变化与瓶颈分析、运行方式调整与情景模拟、N-1 安全校核、PyPSA 优化调度与规划分析、以及自动接入后续国调权威断面文件生成的完整电网运行算例。
