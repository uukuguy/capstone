# Capstone × data-gateway 协同交接契约：渐进式实例数据认知（v1）

- **日期**：2026-12-20
- **交接方向**：Capstone → `data-gateway`（续接 [2026-12-04 切片视图 v2 交接](file:///Users/sujiangwen/sandbox/SGAI/capstone/docs/superpowers/specs/2026-12-04-data-gateway-slice-view-v2-handoff.md) 与 [2026-12-17 二轮反馈](file:///Users/sujiangwen/sandbox/SGAI/capstone/docs/handoffs/2026-12-17-data-gateway-round2-feedback.md)）
- **兼容策略**：本契约所有新增字段和资源均**向后兼容**；Capstone 已先行实现降级兼容与本地实例认知沉淀，待内网连通与 `data-gateway` 发布对应能力后自动启用增强联调。

---

## 一、背景与目标

当前每次在 Capstone 中开启新会话访问同一 `data-gateway` 实例时，智能体仍需重复执行目录发现、表结构探测、量测绑定排查和异常试错。真实业务场景中，用户对同一数据网关实例的认知应当**随使用递增、跨会话共享、并在表结构变更时安全重验**。

双方严格遵循权威边界分工：

- **`data-gateway`（权威事实与受控视图所有者）**：发布实例级权威数据画像、紧凑表结构、双口径关系边、受控只读切片视图与版本指纹（`catalog_revision` / `schema_fingerprint`）。
- **Capstone（工作空间 × 实例级渐进认知层）**：按 `(workspace, connection_id, instance_id)` 自动沉淀目录图谱、已验证取数配方（Verified Recipes）、数据特征与避坑记录（Data Quirks / Pitfalls）、用户确认口径卡（Alignment Cards），在后续新会话首轮以 `advisory_prior_knowledge=true, authority_evidence=false` 注入先验线索，**绝不冒充当轮 Authority 证据**；高频验证路径可导出标准化提案回流给 `data-gateway` 审核晋升为正式只读切片视图。

---

## 二、建议 `data-gateway` 协同补齐的 3 项契约

### 2.1 实例数据画像资源：`gateway://instance-profile/v1`

在现有 `gateway://directory-facts/v1` 基础上，新增一个轻量只读 MCP Resource `gateway://instance-profile/v1`（单次返回 `<= 8 KB`），供 Capstone 在首次建连或刷新网关连接时自动预热 L0 全局认知地图。

```json
{
  "schema": "gateway-instance-profile/1",
  "instance_id": "sg-dky3-trial",
  "instance_name": "三区试用网关",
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
        "basis": "industry_convention"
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

### 2.3 受控切片视图候选提案：`gateway-slice-view-proposal/1`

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

1. **版本绑定与重验**：Capstone 存储的所有配方与数据特征均绑定 `catalog_revision`（及 `schema_fingerprint`）。当 `data-gateway` 发布新版本或在回执中返回 `code="revalidation_required"` / `code="schema_changed"` 时，Capstone 自动将对应条目降级为 `needs_revalidation`，禁止盲目复用旧路径。
2. **绝不泄露业务明文**：提案 JSON 与实例认知库仅保存结构化元数据、参数模板、对象/指标标识与回执摘要哈希，不保存原始业务数值序列或凭据。

---

## 四、联调验收样例（待内网连通后执行）

1. **冷启动画像预热**：新工作空间连接启用了 `gateway://instance-profile/v1` 的 `data-gateway` 实例，未发起任何会话即可在「实例数据认知中心 → 网关画像」看到时间覆盖、对象域分布与量纲约定。
2. **跨会话加速盲测**：会话 1 执行安徽电网新能源渗透率查询并沉淀配方与 `51032001` 特征；开启空白会话 2（标准模式）执行同类指令，首轮即命中先验锚点与配方，无需重复目录摸排且仍基于本轮权威回执作答。
3. **版本变更重验**：模拟 `data-gateway` 返回新 `catalog_revision` 或 `revalidation_required`，验证 Capstone 自动标旧旧配方并回退重新核查。
