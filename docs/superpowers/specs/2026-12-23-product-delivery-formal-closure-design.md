# Capstone 状态机驱动形式化验证制品交付闭环设计

> 日期：2026-12-23  
> 状态：设计待确认  
> 承接：[指令级推理执行架构](2026-12-21-harness-instruction-architecture.md)、[会话级多轮指令架构](2026-12-21-harness-session-architecture.md)、[Harness 控制性质与实现对照](../../../tools/harness_verification/README.md)、[下一阶段交接](../../status/RESUME-NEXT-SESSION.md)  
> 适用范围：工作区文件制品治理、形式化证明与反例回放、跨轮版本谱系、答案-主表一致性终态守卫、前端最小兼容展示、以及 `station-ranking-v1` 16 站真实端到端验收闭环。

---

## 一、背景与要闭环的问题

当前 `dev` 已经通过 PR #811 及后续收口建立了覆盖指令调度（`Control.lean` / `Harness.tla`）、多轮会话（`Session.tla`）、正文/视图读回（`Reader.lean` / `Delivery.tla`）、范围验收（`Acceptance.lean`）、引用复用（`Reference.lean`）与日志反查（`WorkTrace.tla`）的形式化验证底座。

2026-12-23 在 `local-dev` 上对 16 个场站真实 WAMS CSV（`station-ranking-v1`）执行 6 轮实测后，验证了旧 `dky3-stable`（`5ec09ed5a`）的 5 类致命故障（漏站、GB18030 解码与目录权限死循环、`答复格式异常`、0 产物交付、同名双份矛盾表）已基本消除；但同时暴露出**制品交付层尚未纳入形式化状态机闭环的 4 类结构性缺口**：

1. **临时草稿与中间脚本外泄**：`collect_artifacts` 递归扫描任务工作区所有文件，导致未显式登记的 `.py` 脚本与 `_tmp_*.csv` / `_checks.csv` 仍以 `presentation_role = None` 进入公开 `native_artifact_published` 事件流。
2. **单轮主制品不唯一且运行期抢占主态**：运行期增量捕获（`source_status = running`）提前标记 `presentation_role = primary`；终态密封时允许同一轮多个文件同时标为 `primary`（如第 1 轮同时将 `power_long.csv` 与 `station_max_peak_valley_ranking.csv` 标为 `primary`）。
3. **终态发布事件重复写入**：增量捕获与终态扫描未做统一幂等去重，且 `thread_service` 普通事件写入路径缺乏终态同事务查重，导致同一文件（相同 SHA-256）在单轮重复写入 2–3 条 `native_artifact_published`。
4. **跨轮版本谱系与“答案-主表一致性”缺失**：多轮修正同类主表时缺乏不可变版本链与会话级单现行视图；且当指令要求交付数据表或正文声称生成了新表却无合法本轮 `primary` 表格时，状态机未强制降级为 `limited`。

本设计在不改动 Kernel 中性层、不破坏既有 `Control.lean` / `Reader.lean` / `Delivery.tla` 稳定证明的前提下，新增独立的 `ProductDelivery` 形式化验证与宿主确定性状态机闭环。

---

## 二、总体边界与所有权分层

严格保持 `Application -> Domain Pack -> Kernel -> Authority` 边界：

- **Kernel（零改动）**：继续负责中性工作日志、通用执行生命周期与版本机制，不引入应用文件角色或业务表格语义。
- **Application（`packages/capstone-agent`）**：拥有工作区制品白名单策略、Lean 导出判定表 `product_delivery_policy.py`、终态幂等密封、跨轮不可变版本链投影及“答案-主表一致性”终态降级守卫。
- **Verification（`tools/harness_verification`）**：拥有 `ProductDelivery.lean`、`ProductDelivery.tla`、反例回放器 `product_delivery_replay.py`、负向变异检查器 `product_delivery_check.py`，并扩展 `WorkTrace.tla` / `trace_check.py` 以反查真实日志中的制品事件。
- **App（`packages/capstone-app`）**：保持现有暖纸工作台与 `ThreadProductsWorkspace` 架构，仅做最小只读兼容，展示跨轮版本徽标与现行主制品置顶，并折叠已被终态替代的 `running` 预览行。

---

## 三、形式化不变量与反例矩阵

### 3.1 七项系统性质（PD1–PD7）

| 编号 | 性质名称 | 形式化含义与在线执行位置 | 必须检出的注入反例 |
| --- | --- | --- | --- |
| **PD1** | `WhitelistOnly` | 仅宿主白名单允许的角色（`primary` / `support` / `reproduction`）可进入公开 `native_artifact_published`；凡未显式登记的脚本（`.py`/`.sh`/`.sql`）及临时文件（`_tmp*`/`tmp_*`/`_*`）一律归类为 `scratch` 留在私有任务工作区 | `scratch_leak`：临时脚本或 `_tmp_*.csv` 进入公开事件流 |
| **PD2** | `UniquePrimaryPerAttempt` | 同一 `attempt_id` 的终态密封集合中，满足 `presentation_role = primary` 的文件数 `<= 1`；若显式清单申报多个 `primary`，宿主按确定性规则收敛为恰好 1 个 `primary`，其余降级为 `support` | `multi_primary`：同一轮终态存在 2 个及以上 `primary` |
| **PD3** | `NoPrematurePrimary` | 任何 `source_status = running` 的增量捕获记录均不得持有 `presentation_role = primary`，且不得替代终态 `completed` 密封 | `premature_primary`：运行期捕获提前标为 `primary` |
| **PD4** | `IdempotentTerminalSeal` | 同一 `(attempt_id, artifact_id, sha256, source_status='completed')` 在公开事件流中至多出现 1 次；重复提交或重启恢复重放必须幂等忽略 | `duplicate_seal`：同一终态文件写入 2 次公开事件 |
| **PD5** | `SingleCurrentVersion` | 同一会话（`thread_id`）下同一逻辑制品键（`logical_key`）跨轮构成严格单调的不可变版本链 `v1 -> v2 -> ... -> vk`，任意时刻至多 1 个版本为 `is_current = true`；旧版本只读留档且 `supersedes_product_id` 指向直接前驱 | `dual_current`：同 `logical_key` 同时存在 2 个 `is_current = true` |
| **PD6** | `RequiredTableGate` | 若本轮任务契约要求交付数据表（CSV/XLSX）或正文显式声明交付了新表格文件，则允许结算为 `completed` 的充要前提是：存在恰好 1 个本轮字节/SHA-256 验真且非空的 `primary` 表格，**或**存在显式 `reuse_verified_product` 指向前序已验不可变 `ProductRef`；否则宿主状态机必须结算为 `limited` 并记录缺口 `missing_required_primary_table` | `missing_table_complete`（无主表仍宣称 `completed`）、`unverified_reuse_complete`（未显式引用前序已验 `ProductRef` 却宣称 `completed`） |
| **PD7** | `TraceReplayAgreement` | 真实运行事件流投影到 `WorkTrace.tla` / `trace_check.py` 时，所有公开制品事件与终态结算均须满足 PD1–PD6，不允许运行时代码自发“通过”标记替代规格检查 | 真实日志违规注入（草稿外泄、双主表、重复终态密封、缺表虚报完成） |

### 3.2 形式化产物与验证管道接入

1. **Lean 4 规格与代码生成**
   - 文件：`tools/harness_verification/ProductDelivery.lean`
   - 证明器与导出脚本：`tools/harness_verification/product_delivery_check.py`
   - 导出线上只读判定表：`packages/capstone-agent/src/capstone_agent/product_delivery_policy.py`
   - 校验要求：仅允许标准公理；包含 6 项负向变异（每删 1 条必要前提，对应定理必须证明失败）；导出表与 Lean 可执行函数全组合逐条比对一致；接入 `Makefile` 的 `check-harness-lean`。
2. **TLA+ 模型与反例回放**
   - 文件：`tools/harness_verification/ProductDelivery.tla`、`tools/harness_verification/ProductDelivery.cfg`
   - 模型范围：单会话 2 轮修订（Turn 1 → Turn 2）× 增量预览 / 终态密封 / 断线恢复 / 只读复用；检验安全性质 `PD1`–`PD6` 及弱公平下活性（`TerminalVisible`）。
   - 故障注入集合（7 个反例）：`scratch_leak`、`multi_primary`、`premature_primary`、`duplicate_seal`、`dual_current`、`missing_table_complete`、`unverified_reuse_complete`。
   - 回放器：`tools/harness_verification/product_delivery_replay.py`，逐条读取 TLC JSON 反例轨迹并映射到真实 Python 接口（`native_product_roles`、`delegated_runtime`、`thread_products`、`thread_service`），验证实现均能拦截；接入 `tools/harness_verification/check.py` 与 `make check-harness`。
3. **离线真实日志反查扩展**
   - 在 `tools/harness_verification/trace_check.py` 与 `tools/harness_verification/WorkTrace.tla` 中补充制品发布事件投影（每条公开制品的 `attempt_id`、`artifact_id`、`sha256`、`source_status`、`presentation_role`、`logical_key`）及 PD1–PD6 轨迹级检查，并保留对应单点故障回放用例。

### 3.3 形式化验证的诚实边界

- **覆盖范围**：输入与产物角色准入、唯一主制品、运行期隔离、幂等密封、跨轮单现行版本链、缺主表强制降级 `limited`、日志反查一致性。
- **不覆盖范围**：自然语言未写明的业务口径歧义（如“4s 窗口”是固定切窗还是滑动窗口、“全为 0”指单设备还是全站整行）、Python 业务算法内部的数学正确性。这些语义与数值问题由显式口径回显与独立离线真值核对（如 `station_ranking.py` 对照 `reference.csv`）独立验证。

---

## 四、宿主运行时状态机与数据契约

### 4.1 制品四分类与确定性唯一主制品收敛

落点：`packages/capstone-agent/src/capstone_agent/product_delivery_policy.py`（Lean 导出）、`native_product_roles.py`、`general_pi_executor.py`、`resources/product-path-policy.json`。

1. **四类角色定义**：
   - `primary`：本轮核心交付物（每轮终态至多 1 个）。
   - `support`：辅助数据与对照文件（如长表 `power_long.csv`、去毛刺对照表 `station_max_peak_valley_ranking_deglitched.csv`、辅助图表）。
   - `reproduction`：仅当清单显式声明为复现脚本时才可公开登记的溯源脚本。
   - `scratch`：不进入公开事件流的私有工作区文件。
2. **白名单与 `scratch` 判定规则（机械可判定，查 Lean 表）**：
   - 先执行路径安全与排除检查（隐藏路径、`__pycache__`、符号链接逃逸等）。
   - 若文件未在宿主确认的显式清单（`delivery_presentation` 或校验通过的 `.capstone-products.json`）中登记：
     - 凡后缀属于脚本/代码类（`.py`, `.sh`, `.bash`, `.zsh`, `.js`, `.mjs`, `.ts`, `.sql`, `.log`, `.tmp`），或基名以 `_` / `tmp_` / `temp_` 开头，或位于 `tmp/` / `scratch/` / `scripts/` 目录下的文件，一律判定为 `scratch`，**跳过公开收集**（仍保留在私有任务工作区中供诊断包使用）。
     - 若显式清单已存在且包含至少 1 个有效声明文件，未登记的普通中间表（如未声明的 `*.csv`）亦判定为 `scratch`，防止中间草稿混入公开产物。
     - 若模型未写 `.capstone-products.json` 且无 `delivery_presentation`（兼容简单对话直接写单一输出文件），仅对非 `scratch` 数据/文档文件按确定性排序选出至多 1 个 `primary`（其余为 `support`）。
3. **多 `primary` 确定性收敛规则（解决第 1 轮双 `primary`）**：
   - 若显式清单仅申报 1 个 `primary`，宿主直接保留。
   - 若显式清单申报了多个 `primary`，宿主按严格全序规则保留第 1 名为唯一 `primary`，其余自动降级为 `support`（零业务关键词硬编码）：
     - **场景 A（`requires_table_delivery = true`）**：优先表格扩展名（`.csv`/`.xlsx`）→ 在同为非空表格的候选中按 `size_bytes` 升序（紧凑汇总/排名表天然优先于数十 MB 原始明细长表）→ 再按清单声明序号升序 → 再按 POSIX `path` 字典序升序；
     - **场景 B（`requires_table_delivery = false`）**：按清单声明序号升序 → 再按 POSIX `path` 字典序升序。
   - 同时在 `general-sdk.mjs` 的产品清单模板说明中明确“单轮至多声明 1 个 `primary`，明细/对照表声明为 `support`”，从源头减少冲突，并由宿主代码通过 `product_delivery_policy.py` 做最终硬约束。

### 4.2 增量预览与终态幂等单次密封

落点：`packages/capstone-agent/src/capstone_agent/delegated_runtime.py`、`thread_service.py`、`native_artifact_projection.py`。

1. **运行期增量捕获（`source_status = 'running'`）**：
   - 仅允许非 `scratch` 的已声明产出文件进入增量预览，且**强制剥离 `presentation_role = 'primary'`**（设为 `None`，避免运行期草稿抢占正式主产物位）。
2. **终态密封幂等去重（`source_status = 'completed'`）**：
   - 在 `delegated_runtime.py` 内维护本轮已提交终态键集合 `sealed_keys: set[tuple[str, str, str]] = {(artifact_id, sha256, presentation_role)}`。
   - 在 `thread_service.py`（内存版与 PostgreSQL 版写入 `native_artifact_published` 的统一入口）执行同事务查重：若 `(thread_id, attempt_id, artifact_id, sha256, source_status)` 已存在完全等价的公开事件，直接幂等跳过不重复追加；若同一 `(attempt_id, artifact_id)` 仅有 `running` 事件而无 `completed` 事件，则正常写入唯一 1 条 `completed` 终态事件。
   - 结果：每轮每个终态公开产物在 `capstone_thread_events` 中严格对应 **1 条** `completed` 密封记录。

### 4.3 跨轮不可变版本链与会话级当前主制品投影

落点：`packages/capstone-agent/src/capstone_agent/thread_products.py`、`host_api.py`。

1. **逻辑制品键（`logical_key`）派生规则（纯确定性，基于不可变历史事件）**：
   - 仅对终态密封（`source_status = 'completed'`）的公开制品计算版本链。
   - `logical_key` 严格按三步派生：
     1. 若显式提供合法 `supersedes_product_id`（指向同会话已有不可变制品），继承其 `logical_key`；
     2. 否则若 `presentation_role == 'primary'` 且扩展名属于表格类（`.csv`/`.xlsx`），统一归入 `f"{work_id}:primary:table"`，确保同一任务跨轮修正即使改名（如 `场站排名.csv` → `场站排名_含峰谷.csv`）也形成唯一连续的 `v1 → v2 → v3` 版本链；
     3. 否则归入 `f"{work_id}:{presentation_role}:{normalized_stem}.{suffix}"`，其中 `normalized_stem` 为去除目录前缀、转小写、去除末尾版本后缀（`_v\d+`、`-v\d+`、`_final`、`\s*\(\d+\)`）后的稳定基名。
2. **版本链投影字段（附加于既有 `ProductEntry` 与 `source` 上，完全向后兼容）**：
   - `lineage`:
     ```json
     {
       "logical_key": "work_24e69e3c20c4a7f209de:primary:table",
       "version_ordinal": 2,
       "supersedes_product_id": "product_...",
       "is_current": true
     }
     ```
   - 折叠规则：在 `/api/v1/threads/{thread_id}/products` 返回中，同一 `(attempt_id, artifact_id)` 若已存在 `source_status = 'completed'` 记录，自动折叠对应的 `running` 预览记录，不返回双份条目。
   - 新增可选查询参数 `current_only: bool = False`：为 `true` 时仅返回每个 `logical_key` 下 `is_current = true` 的会话级现行制品。

### 4.4 答案-主表一致性终态守卫（PD6）

落点：`packages/capstone-agent/src/capstone_agent/product_delivery_policy.py`、`general_pi_executor.py`、`answer_presentation.py`、`delegated_runtime.py`。

1. **本轮数据表交付需求与声明的确定性提取（基于结构契约，不依赖脆弱主题路由）**：
   - `requires_table_delivery`：来自结构化契约信号——当前任务契约显式声明交付表格（`.csv`/`.xlsx`），或当前 `work_id` 已存在 `primary:table` 现行版本链且本轮执行了写/算操作（非纯只读核查）。
   - `claims_file_delivery`：对终态正文做确定性结构扫描——正文显式提及具体 `.csv`/`.xlsx` 输出文件名且上下文为肯定落盘陈述（排除显式否定短语如“未生成/未修改/沿用上一轮/无需补列”）。
   - `has_verified_current_primary_table`：本轮终态密封制品中存在**恰好 1 个** `presentation_role == 'primary'`、后缀为 `.csv`/`.xlsx`、字节大小 > 0、SHA-256 验真、且表结构非空（CSV 至少含表头 + 1 行有效数据，或 XLSX 活动工作表非空）的产物。
   - `has_verified_prior_reuse`：本轮虽未生成新文件，但存在经主机只读校验有效的 `reuse_verified_product` 引用（指向同会话前序已验不可变 `ProductRef`，例如第 3 轮只读回查确认上轮主表已包含设备列）。
2. **查 Lean 导出表决策**：
   - 若 `(requires_table_delivery or claims_file_delivery)` 为真，且 `not has_verified_current_primary_table` 且 `not has_verified_prior_reuse`：
     - 宿主强制将本次结算状态降级为 `limited`（绝不返回 `completed`）；
     - 保留已产出的正文与诊断记录，在交付结构中追加显式缺口 `missing_required_primary_table` 及可读恢复提示；
     - 同步写入诊断事件，供 `WorkTrace.tla` / `trace_check.py` 独立核对。

---

## 五、前端最小兼容设计

落点：`packages/capstone-app/src/threadProducts.ts`、`packages/capstone-app/src/ThreadProductsWorkspace.tsx`。

1. `threadProducts.ts` 解析可选字段 `lineage?: { logical_key: string; version_ordinal: number; supersedes_product_id: string | null; is_current: boolean }`（字段缺失时保持旧数据零报错兼容）。
2. `ThreadProductsWorkspace.tsx`：
   - 对带 `lineage` 的制品显示紧凑版本徽标（`vN · 当前` / `vN · 历史`）；
   - 默认主列表按「现行主制品（`primary` 且 `is_current`）→ 现行辅助制品 → 历史版本折叠区」分组展示，历史版本一键展开后可直接只读预览或下载；
   - 自动去重已被同 `(attempt_id, artifact_id)` 终态事件替代的 `running` 条目。

---

## 六、测试与端到端验收闭环

### 6.1 形式化与单元测试门禁
1. `make check-harness-lean`：通过 `ProductDelivery.lean` 全部定理、6 项负向变异及 `product_delivery_policy.py` 全量对照，同时原有 6 个 Lean 检查全部保持通过。
2. `make check-harness`：通过 `ProductDelivery.tla` TLC 无故障检查 + 7 个单点故障反例真实接口回放 + `WorkTrace.tla` 扩展制品不变量检查，同时原有 `Harness` / `Session` / `Delivery` / `GridCase` 全部保持通过。
3. 聚焦后端 pytest：覆盖 `product_delivery_policy`、`native_product_roles`、`collect_artifacts`、`delegated_runtime` 幂等去重、`thread_service`（内存 + Postgres）同事务查重、`thread_products` 版本链与折叠、PD6 缺主表强制降级 `limited`。
4. 聚焦前端 Vitest：`ThreadProductsWorkspace.test.tsx`、`nativeArtifacts.test.ts`、`InstructionFiles.test.tsx` 覆盖版本徽标、历史折叠与 `running` 去重。

### 6.2 `local-dev` 真实 16 站 `station-ranking-v1` 端到端闭环验收
1. 运行 `make capstone-local-rebuild` 重建 `local-dev` 并核验 `/api/v1/deployment-version` 前后端及执行器同版。
2. 在 Chrome 现有 `local-dev`（`http://127.0.0.1:5174/`，`personal-admin`）新建会话，上传全部 16 个已校验 CSV，执行两阶段实测：
   - **阶段 A（6 轮历史序列回归）**：验证 16/16 站全覆盖、0 `scratch` 脚本/`_tmp_*` 外泄、0 终态重复 `native_artifact_published`、每轮有效修订恰好 1 个 `primary` 表格、跨轮形成连续单现行版本链 `v1 → v2 → ...`、只读复核轮次合法走 `reuse_verified_product` 且不误报错误。
   - **阶段 B（显式口径对齐验证）**：在同会话下达显式口径指令（4s 滑动窗口 + 跳过全站所有 `-00P` 全为 0 的无效时刻），验证本轮新生成的 `primary` 主表版本（`is_current = true`）通过 `.grid-agent/acceptance/station-ranking-v1/station_ranking.py` `check_rows` 校验，16/16 站排名、设备、峰谷值、峰值、峰值时间、谷值、谷值时间与 `reference.csv` 零误差对齐。
3. **独立离线轨迹反查**：对本次真实运行的日志运行 `trace_check.py`，验证 PD1–PD7 与既有控制/交付不变量全部 0 违规。
4. 验收通过后，同步更新 `docs/status/VERSION-CONTROL.md` 与 `docs/status/PROJECT-OVERVIEW.html` 并按常规 PR 合入 `dev`。
