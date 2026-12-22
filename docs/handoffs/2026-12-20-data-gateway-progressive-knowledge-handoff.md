# Capstone × data-gateway 协同交接契约：渐进式实例数据认知（v1）

- **日期**：2026-12-20
- **交接方向**：Capstone → `data-gateway`（续接 [2026-12-04 切片视图 v2 交接](file:///Users/sujiangwen/sandbox/SGAI/capstone/docs/superpowers/specs/2026-12-04-data-gateway-slice-view-v2-handoff.md) 与 [2026-12-17 二轮反馈](file:///Users/sujiangwen/sandbox/SGAI/capstone/docs/handoffs/2026-12-17-data-gateway-round2-feedback.md)）
- **兼容策略**：本契约所有新增字段和资源均**向后兼容**；Capstone 已先行实现降级兼容与本地实例认知沉淀，待内网连通与 `data-gateway` 发布对应能力后自动启用增强联调。

---

## 一、背景与四条核心架构原则

当前每次在 Capstone 中开启新会话访问同一 `data-gateway` 实例时，智能体仍需重复执行目录发现、表结构探测、量测绑定排查和异常试错。真实业务场景中，用户对同一数据网关实例的认知应当**随使用递增、跨会话共享、并在表结构变更时安全重验**。

双方已确认并固化以下 **4 条核心架构原则**：

1. **单会话单源**：客户端一个会话只会连接一个数据网关实例及其当前单一活跃源；
2. **国调总线权威且默认业内量纲**：国调总线（`epri-national-dispatch-bus`）是实际生产数据源，权威性最高；即使源端未显式返回单位字段，也按电网 `MEAS_TYPE`/物理量业内缺省生效（如 `2001→MW`、`2002→MVar`、`2003→MVA`、`1001→Hz`、`2203-2205→kV`、`2401-2404→kA`、电量 `MWh`），**不再输出 `unit_unknown`**；
3. **SQLite 仅作本地离线辅助**：SQLite 仅用于本地离线联调辅助，不得干扰或混入国调总线；当国调总线在线时，目录、画像与工具回执均只呈现国调单源；
4. **实例认知严格单源隔离**：Capstone 的数据认知只面向当前所连数据网关的单源，不同源（例如离线 SQLite 与在线国调总线）必须使用独立的 `instance_id`（并在 `instance-profile/v1` 标明 `active_source`），避免产生跨源混合认知。

双方严格遵循权威边界分工：

- **`data-gateway`（权威事实与受控视图所有者）**：发布当前单源的权威实例画像、去重归并且自带单位的量测目录、双口径关系边、受控只读切片视图与版本指纹（`catalog_revision` / `schema_fingerprint`）。
- **Capstone（工作空间 × 实例级渐进认知层）**：按 `(workspace, connection_id, instance_id)` 自动沉淀目录图谱、已验证取数配方（Verified Recipes）、数据特征与避坑记录（Data Quirks / Pitfalls）、用户确认口径卡（Alignment Cards），在后续新会话首轮以 `advisory_prior_knowledge=true, authority_evidence=false` 注入先验线索并在执行进展首行向用户透明展示命中明细，**绝不冒充当轮 Authority 证据**；高频验证路径可导出标准化提案回流给 `data-gateway` 审核晋升为正式只读切片视图。

### 协同事项优先级总览

| 优先级 | 协同项 | 契约/资源标识 | 收益 | Capstone 侧现状 |
| --- | --- | --- | --- | --- |
| **P0** | 国调业内缺省单位 + 回执语义标注 | `MEAS_TYPE` 缺省表 + `provenance.semantic_notes` | 消除 `unit_unknown`，将量纲、采样粒度与跨表匹配转为权威确定性沉淀 | 已兼容消费；`grid_industry_default` 与 `source_declared` 直接入库 |
| **P1** | 实例运行画像资源 | `gateway://instance-profile/v1` | 冷启动即获单源时间覆盖、对象域规模、量纲约定与切片视图总览 | 已实现自动读取与「实例数据认知中心」展示（无该资源时静默降级） |
| **P1** | 单源量测目录单位与唯一性 | `gateway://directory-facts/v1` / 目录工具 | 单源内 `source_instance` 唯一且补齐单位、`compatible_object_types` | 已在先验召回层做同编码合并兜底 |
| **P2** | 切片视图候选提案与版本失效 | `gateway-slice-view-proposal/1` + 失效信号 | 高频验证路径回流晋升受控视图；变更自动标旧重验 | 已支持提案导出与 `[待重验]` 自动降级 |

---

## 二、建议 `data-gateway` 协同补齐的 4 项契约

### 2.1 实例数据画像资源：`gateway://instance-profile/v1`

在现有 `gateway://directory-facts/v1` 基础上，新增一个轻量只读 MCP Resource `gateway://instance-profile/v1`（单次返回 `<= 8 KB`），供 Capstone 在首次建连或刷新网关连接时自动预热 L0 全局认知地图。

```json
{
  "schema": "gateway-instance-profile/1",
  "instance_id": "sg-dky3-trial",
  "instance_name": "三区试用网关",
  "active_source": "epri-national-dispatch-bus",
  "catalog_revision": "rev_20261220_01",
  "schema_fingerprint": "sha256:...",
  "data_source_summary": "国调历史库只读接入（SG-D5000）",
  "time_coverage": {
    "earliest": "2025-01-01T00:00:00+08:00",
    "latest": "2026-12-19T23:59:00+08:00",
    "default_timezone": "Asia/Shanghai",
    "window_semantics": "left_closed_right_open",
    "common_sample_seconds": [60, 900, 3600]
  },
  "unit_conventions": [
    {
      "domain": "active_power",
      "default_unit": "MW",
      "note": "源接口未显式返回单位字段时，国调有功功率常规量纲为 MW"
    },
    {
      "domain": "voltage",
      "default_unit": "kV",
      "note": "母线与线路电压常规量纲为 kV"
    }
  ],
  "entity_domains": [
    {
      "object_type": "pwrgrid",
      "label": "电网",
      "source_table": "SG_CON_PWRGRID_B",
      "approx_count": 42,
      "primary_capabilities": ["分钟级新能源与负荷时序查询"]
    },
    {
      "object_type": "substation",
      "label": "变电站",
      "source_table": "SG_CON_SUBSTATION_B",
      "approx_count": 3200,
      "primary_capabilities": ["行政省份与调度省网双口径归属"]
    }
  ],
  "verified_view_summary": {
    "total_views": 3,
    "coverage_by_entity": [
      {
        "entity_type": "substation",
        "count": 1,
        "capabilities": ["行政省份与调度省网归属"]
      }
    ]
  }
}
```

### 2.2 工具回执轻量语义标注：`provenance.semantic_notes`（可选字段）

当数据查询类工具（时序查询、对象目录查询、切片视图执行等）返回结构化 JSON 时，可在 `provenance` 中附带可选的 `semantic_notes` 字段（`<= 2 KB`），便于 Capstone 确定性沉淀为实例认知（而非依赖模型文本猜测）：

```json
{
  "provenance": {
    "catalog_revision": "rev_20261220_01",
    "schema_fingerprint": "sha256:...",
    "semantic_notes": {
      "sample_seconds": 60,
      "timezone": "Asia/Shanghai",
      "window_semantics": "left_closed_right_open",
      "unit_convention": {
        "declared": null,
        "domain_default": "MW",
        "basis": "grid_industry_default"
      },
      "binding_notes": [
        {
          "measurement_id": "51032001",
          "kind": "catalog_table_mismatch",
          "defined_table": "SG_DEV_GENERATOR_B",
          "resolved_via": "object_type_match",
          "note": "目录定义表与查询对象类型不同，但按电网对象类型匹配可正常读取"
        }
      ]
    }
  }
}
```

### 2.3 目录与 Atlas 量测元数据去重与单位归并（P1）

在 `local-integration` 实测中观察到：同一 `measurement_id` 同时存在两条目录/图谱记录——一条挂在业务主表但缺少单位，另一条挂在系统量测元表并带有单位：

- `51112001`（含低压分布式口径光伏有功功率）：同时出现在 `SG_CON_PWRGRID_B`（`unit` 为空）与 `SG_DATACENTER.SG_SYS_MEAS_B`（`unit: "MW"`）；
- `16012001`（调度口径风电有功功率）：同时出现在 `SG_CON_PWRGRID_B`（`unit` 为空）与 `SG_DATACENTER.SG_SYS_MEAS_B`（`unit: "MW"`）；
- `51032001`（含低压分布式口径发受电有功功率）：定义表在 `SG_DEV_GENERATOR_B`，但可按 `object_type_match` 挂接 `pwrgrid` 对象正常查询（`catalog_table_mismatch=true`）。

建议 `data-gateway` 在发布 `gateway://directory-facts/v1` 与目录/量测发现工具输出时：

1. **按 `(object_type, measurement_id)` 或 `measurement_id` 归并单位**：将 `SG_DATACENTER.SG_SYS_MEAS_B` 等元表中的 `unit`、`unit_source` 合并回业务主表指标记录，避免同一指标在目录中以不同表名重复输出两条节点；
2. **明确主表与辅助元表**：主记录保留 `source_table`（如 `SG_CON_PWRGRID_B`），如需保留元表来源可放入可选字段 `metadata_tables: ["SG_DATACENTER.SG_SYS_MEAS_B"]`；
3. **显式标注跨表兼容关系**：对类似 `51032001` 的指标，在目录项中附带可选字段 `compatible_object_types: ["pwrgrid"]` 或 `binding_note`，避免智能体首次遇到 `catalog_table_mismatch` 时反复试探。

> 说明：Capstone 已在先验召回层实现按 `(kind, code)` 的语义合并兜底（优先保留非 `SYS_MEAS` 业务主表并自动补全 `MW` 单位），但网关侧完成源头归并后，前端「数据导图」与「国调 Atlas 总览」的指标清单和计数也会同步保持干净唯一。

### 2.4 受控切片视图候选提案：`gateway-slice-view-proposal/1`（P2）

当 Capstone 在同一网关实例上反复验证了某条高价值取数配方（或用户在「实例数据认知中心」主动点击「导出切片视图提案」）时，Capstone 输出以下标准化提案 JSON，供 `data-gateway` 团队或后续受控治理接口审核并发布为正式只读切片视图：

```json
{
  "schema": "gateway-slice-view-proposal/1",
  "exported_at": "2026-12-20T02:00:00Z",
  "workspace": "enterprise",
  "gateway": {
    "connection_id": "conn_xxx",
    "instance_id": "sg-dky3-trial",
    "catalog_revision": "rev_20261220_01"
  },
  "recipe": {
    "recipe_id": "rcp_...",
    "title": "安徽电网新能源渗透率分钟级取数配方",
    "tool": "query_measurement_series",
    "entity_anchors": [
      {"object_type": "pwrgrid", "object_id": "0101340000", "label": "安徽电网"}
    ],
    "metric_bindings": [
      {"measurement_id": "16012001", "label": "调度口径风电有功功率"},
      {"measurement_id": "51112001", "label": "含低压分布式口径光伏有功功率"},
      {"measurement_id": "51032001", "label": "含低压分布式口径发受电有功功率"}
    ],
    "parameter_template": {
      "datasource_id": "0021340000",
      "method": "PwrgridConMeasure",
      "sample_seconds": 60
    },
    "verified_hit_count": 4,
    "last_verified_at": "2026-12-19T20:20:24Z",
    "source_receipt_digests": ["sha256:..."]
  },
  "related_quirks": [
    {
      "kind": "catalog_table_mismatch",
      "target": "51032001",
      "summary": "定义表 SG_DEV_GENERATOR_B，通过 object_type_match 挂接电网对象可正常查询"
    }
  ]
}
```

---

## 三、版本失效与安全约束

1. **版本绑定与重验**：Capstone 存储的所有配方与数据特征均绑定 `catalog_revision`（及可选 `schema_fingerprint`）。建议 `data-gateway` 在以下两类场景稳定触发失效信号：
   - **目录或口径变更发布**：递增或更新 `catalog_revision`（同时更新 `gateway://instance-profile/v1` 与 `provenance.catalog_revision`）；
   - **运行时探测到旧参数/旧表结构不兼容**：在工具回执或错误体中返回标准错误码 `revalidation_required` 或 `schema_changed`。
   - Capstone 收到任一信号后会自动将对应条目降级为 `needs_revalidation`（界面与先验中均标注 `[待重验]`），禁止盲目复用旧路径。
2. **绝不泄露业务明文**：提案 JSON 与实例认知库仅保存结构化元数据、参数模板、对象/指标标识与回执摘要哈希，不保存原始业务数值序列或凭据。

---

## 四、Capstone 侧已就绪能力（供联调对照）

`data-gateway` 侧无需等待 Capstone 额外排期，以下消费能力已在 Capstone 侧实现并验证：

1. **Atlas 目录与实例画像自动预热**：打开实例认知中心时，自动读取 `gateway://directory-facts/v1` 持久化对象域与关系边，并自动尝试读取 `gateway://instance-profile/v1` 在「国调 Atlas 总览」页签展示当前单源的时间覆盖、量纲约定与切片视图汇总（网关未发布该资源时静默降级）；
2. **全模式跨会话先验召回与展示**：标准模式与协作对齐模式均自动按当前指令召回「本空间已验证经验」与「国调 Atlas 目录底座」双层先验（`2.8 KB` 有界预算 + 语义去重 + 对象/指标均衡），并在执行进展首行向用户提供可展开的先验命中明细；
3. **配方/特征自动沉淀与版本校验**：对成功数据查询回执自动提取配方与特征（如 `unit_unknown`、`catalog_table_mismatch`），并在 `catalog_revision` 变更或出现 `revalidation_required` 时自动标旧；
4. **提案导出入口**：在「实例数据认知中心 → 已验证配方」中一键导出 `gateway-slice-view-proposal/1` 标准 JSON。

---

## 五、联调验收样例（待内网连通后执行）

1. **冷启动画像预热**：新工作空间连接启用了 `gateway://instance-profile/v1` 的 `data-gateway` 实例，未发起任何会话即可在「实例数据认知中心」看到时间覆盖、对象域分布、量纲约定与已发布切片视图汇总。
2. **目录单位归并校验**：调用目录发现与 `gateway://directory-facts/v1`，确认 `51112001`、`16012001` 等指标仅作为主业务表条目出现一次且自带 `unit="MW"`，无 `SG_SYS_MEAS_B` 重复节点。
3. **语义标注与跨会话加速盲测**：会话 1 执行安徽电网新能源渗透率查询，确认 `provenance.semantic_notes` 被确定性沉淀为配方与 `51032001` 特征；开启空白会话 2（标准模式与协作对齐模式各测一次）执行同类指令，首行进展即展示命中先验及可展开明细，跳过重复目录摸排且仍基于本轮权威回执作答。
4. **版本变更重验**：模拟 `data-gateway` 返回新 `catalog_revision` 或 `revalidation_required`，验证 Capstone 自动将旧配方标为 `[待重验]` 并回退重新核查。
