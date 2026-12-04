# 给 data-gateway 的研发交接：高效数据探索与语义切片视图 v2 契约

| 属性 | 说明 |
| --- | --- |
| **交接日期** | 2026-12-04 |
| **关联总体方案** | [Capstone 与 Data-Gateway 高效数据探索及切片视图复用架构设计方案](2026-12-04-efficient-data-exploration-and-slice-views-design.md) |
| **前序交接参考** | [通过 MCP 指导智能体构建业务视图](2026-11-26-data-gateway-view-construction-handoff.md)、[切片视图的时间窗契约交接](../../reports/2026-11-27-gateway-view-window-contract-handoff.md) |
| **Capstone 侧状态** | Phase 1 协议透传、CJK 子词与多样性召回、薄上下文网关指南衔接已落地并通过本地单测 |

---

## 一、背景与交接目标

近期三次会话实测（`thr_014487f4c57bc457eacb`、`thr_a200649b91617db0721b`、`thr_0acaff29a74f9d8bbf6d`）表明，跨会话切片视图复用率目前为 **0%**，且自然问法下智能体会先误探气象站、再在向导契约报错与表结构分页读取中耗费 19–27 轮。

Capstone 侧现已完成渐进目录协议无损透传、中英文混合子词与跨工具集多样性排序以及薄上下文多跳组合引导。本文档明确 **`data-gateway` 侧 Phase 1（立竿见影止血）与 Phase 2（`gateway-slice-view/2` 语义切片视图与双口径目录）** 的精确契约、源码改造点与联验样例。

---

## 二、Capstone 已就绪的渐进目录协议接入点

`packages/capstone-agent/src/capstone_agent/data_gateway_mcp.py` 现已在 `data-gateway/progressive-discovery` 的 `catalog`（`view="tools"`）响应中校验、指纹化并透传以下两个可选顶层字段（跨分页须保持一致，否则按 `gateway_publication_changed` 拒收；格式非法按 `gateway_catalog_invalid` 拒收）：

### 2.1 `slice_views`（兼容现网字符串，支持 v2 结构化对象）

- **兼容形态 A（现网已发）**：非空 UTF-8 字符串，总字节数 `<= 8192`，不含控制字符（允许 `\n`、`\r`、`\t`）。
- **升级形态 B（推荐）**：JSON 对象，总规范化字节数 `<= 8192`，允许键集 `{"version", "guidance", "verified_view_summary"}`：
  - `version`（可选）：短标识字符串（`1..256` 字符，如 `"slice-view-guidance/2"`）；
  - `guidance`（可选）：有界引导文本（`<= 8192` 字节）；
  - `verified_view_summary`（可选）：符合下节 2.2 约束的结构化摘要对象。

### 2.2 顶层或嵌套 `verified_view_summary` 精确 Schema

Capstone 的 `checked_verified_view_summary()` 接受如下结构（总规范化字节数 `<= 4096`，建议控制在 `<= 600` 字节）：

```json
{
  "version": "verified-view-summary/1",
  "total_verified": 4,
  "coverage_by_entity": [
    {
      "entity_type": "substation",
      "count": 2,
      "capabilities": ["行政省份与调度省网归属", "主变与电压等级台账"]
    },
    {
      "entity_type": "grid",
      "count": 2,
      "capabilities": ["电网层级上溯", "省网汇总指标"]
    }
  ]
}
```

校验约束：
- `total_verified`：必填非负整数（`0..100000`）；
- `version`：可选短标识字符串（`1..256` 字符，无控制字符）；
- `coverage_by_entity`：可选数组（最多 64 项），每项允许键集 `{"entity_type", "count", "capabilities"}`：
  - `entity_type`：唯一非空短标识字符串；
  - `count`：非负整数（`0..100000`）；
  - `capabilities`（可选）：最多 16 条短描述字符串（每条 `1..256` 字符）。

> 说明：Capstone 仅将上述声明以 `BEGIN REGISTERED GATEWAY GUIDANCE ... END REGISTERED GATEWAY GUIDANCE` 安全边界框注入 `registered-gateway-progressive-discovery`，并明确声明“仅在选中本网关服务与当前指令相关后应用，不触发无关会话的首跳调用”。

---

## 三、Phase 1 改动清单（止血与契约自洽，优先落地）

### 3.1 工具正负向词面治理（切断误入气象站与 `list_slice_views` 漏召回）

| 源码位置 | 现状问题 | 改造要求 |
| --- | --- | --- |
| `src/data_gateway/default_toolsets/weather/implementation.py` | 气象工具在 `description` 正文中写有“不要用 ID 前缀当省份”，绕过了 Capstone `gatewaySearchMetadata` 对 `out_of_scope` 的剥离机制，导致搜“省份”优先命中气象站 | 将全部否定式排斥语句迁出 `description` 正文，统一写入 `_meta['data-gateway/capability'].semantics.out_of_scope`（例如：`["不用于电力变电站/厂站查询", "不要用气象站 ID 前缀推断行政省份"]`），正文只保留气象观测正向说明 |
| `src/data_gateway/server.py`（`list_slice_views` `:990`、`describe_slice_view` `:1033`） | 描述中只写了“视图”，缺少“切片视图 / 已验证视图 / slice view” | 补齐正向术语：“检索已验证切片视图（slice views）清单，优先复用已有业务清单、实体归属或对象指标时序切片视图” |
| `src/data_gateway/server.py`（`find_business_objects`） | 描述仅写“省、地市”，缺少“变电站 / 厂站 / 站点 / 省份 / 省网 / station / substation / province” | 在描述与 `capability.semantics.applicable_questions` 中补齐高频正向实体词，避免跨义词被气象工具独占 |

### 3.2 修复向导工具 Schema 自相矛盾（消除隐式必填与全参强制报错）

1. **`prepare_slice_view`（`src/data_gateway/server.py:502-531`）**：
   - 现状：签名声明 `query: str = ""`（导出 JSON Schema 为可选），函数体对空值立即返回 `invalid_slice_query` 报错；`object_type` 未给枚举导致模型盲猜 `"电站"`/`"station"`。
   - 改造：
     - 要么在 JSON Schema `required` 中诚实声明 `query` 必填（`minLength: 1`），要么使用 `oneOf` 显式区分 `by_query`（必填 `query`）与 `by_table`（必填 `table`）；
     - 为 `object_type` 发布网关当前授权注册的精确 `enum` 列表；
     - 在描述中明确区分：一次性即席探索直接用 `query_source_records`，仅需构建可复用视图时才调用 `prepare_slice_view`。
2. **`validate_slice_view` / `describe_slice_view`（`src/data_gateway/server.py:1054`）**：
   - 现状：把 `filter_parameters` 中的全部键一律设为 `required`（如同时强制必填 `ID` 和 `NAME`）。
   - 改造：支持 `input_modes`（`oneOf` 候选入参组，见 4.2 节）或显式 `required_parameters` / `optional_parameters` 区分；保留现有 `window_contract`（`slice-view-window/1`）续页兼容。

### 3.3 `describe_data_table` 默认返回紧凑全列摘要（消除 8 次翻页读取）

- **现状**：`describe_data_table("SG_CON_SUBSTATION_B")` 返回冗长嵌套列结构，触发 `.observations` 截断，25 列需连续调用 8 次 `agent_observation_read`。
- **改造**：
  - 默认响应（`include_column_details=False`）返回紧凑数组 `columns_digest`，每列采用精简结构：`{"name": "REGION", "label": "行政区划", "type": "VARCHAR", "pk": false, "ref": "SG_DIC_REGION.CODE"}`（30 列表控制在 `1.2–1.5 KB` 内直接内联返回）；
  - 仅当调用方显式传 `include_column_details=True` 或 `columns=[...]` 时展开完整样本分布与长注释。

---

## 四、Phase 2 改动清单（`gateway-slice-view/2` 与双口径对象目录）

### 4.1 渐进目录发布 `verified_view_summary` 与 `list_slice_views` 多维检索

1. **`src/data_gateway/progressive_discovery.py`**：
   - 在 `Snapshot.catalog()` 响应包中随 `slice_views` 一并发布 `verified_view_summary`（按 2.2 节格式），并将 `verified_view_summary` 纳入 `self.revision` 指纹计算（保存或失效已验证视图时刷新发布修订号）。
2. **`list_slice_views`（`src/data_gateway/server.py:1015-1018`）**：
   - 废弃 `query.casefold() not in full_text.casefold()` 整串字面匹配；
   - 增加可选过滤参数 `entity_type`、`domain`，对 `query` 执行中英文分词（兼容空格分词与中文双字切分）并按 `name`、`semantic_profile`（`applicable_questions`、`synonyms`、`output_semantics`）、`base_table`、列中文名加权排序；
   - 每条命中项内联返回精简 `input_modes` 与 `output_semantics` 摘要，减少多余的 `describe_slice_view` 往返。

### 4.2 语义切片视图契约 `gateway-slice-view/2`

升级记录类切片视图定义与执行引擎（`src/data_gateway/dynamic_slice.py`、`server.py`），在保持严格只读、禁止任意自由 SQL 拼接的前提下，新增四项能力：

1. **候选键与受控名称匹配（`input_modes`）**：
   - 支持 `oneOf` 候选模式（如 `by_id` 精确匹配 `ID`，或 `by_name` 对 `NAME` 使用 `exact_then_normalized_contains`）；
   - `exact_then_normalized_contains` 执行顺序：先精确等值命中；未命中时去除常见电压等级前缀与首尾空白后做有界包含查询（`max_candidates <= 10`）；唯一命中直接返回数据并标注 `matched_by: "normalized_contains"`，多命中时返回结构化 `status: "ambiguous"` 及 `ambiguous_candidates` 列表供上层消歧，禁止静默返回空集 `[]`。
2. **白名单声明式字典解码与有限跳层级上溯（`declared_projections`）**：
   - `dictionary_decode`：仅允许引用网关预注册的字典外键关系（如 `SG_CON_SUBSTATION_B.REGION->SG_DIC_REGION.CODE`），同时返回原代码、解码全称及字典表行引用；
   - `hierarchy_chain`：仅允许引用网关预注册的父子层级关系（如 `SG_CON_SUBSTATION_B.PG_ID->SG_CON_PWRGRID_B.ID(PARENT_ID)`），强制 `max_hops <= 6` 与环路检测，返回所属省网及完整层级链。
3. **语义画像（`semantic_profile`）**：
   - 强制记录 `domain`、`entity_types`、`applicable_questions`、`synonyms`、`grain` 与 `output_semantics`（明确区分如 `admin_province` 行政区划与 `dispatch_provincial_grid` 调度管辖省网双口径）。
4. **版本绑定与失效诊断（`provenance_binding`）**：
   - 绑定基表与关联表 Schema 指纹；执行时逐跳返回原始行主键 `source_refs`；若上游表结构变更导致列/关系失效，返回确定性错误码 `revalidation_required` 及变更字段清单，指导智能体安全降级补查与重验。

### 4.3 `discover_object_catalog` 显式暴露双口径关系边

在 `substation` 等核心业务对象的目录定义中，同时显式声明：
- **拓扑关联边**：`PG_ID -> grid`（语义标签：`dispatch_grid_jurisdiction`，说明代表国家电网调度管辖电网层级）；
- **行政字典边**：`REGION -> region_dictionary`（语义标签：`administrative_region`，说明代表国家行政区划代码，关联 `SG_DIC_REGION`）。

---

## 五、联调合成样例与预期回执

请网关侧在交付 Phase 1 与 Phase 2 时，提供以下 4 组合成联验回执，Capstone 将对接并在新空白会话中执行成对盲测：

1. **渐进目录回执**：`resources/read` `catalog`（`view="tools"`）响应包含符合第 2 节 Schema 的 `slice_views` 与 `verified_view_summary`，且在多页 `cursor` 翻页下完全一致。
2. **词面隔离回执**：查询气象工具 `capability` 摘要时，`out_of_scope` 包含省份/变电站排斥条款且 `description` 不再含“不要用 ID 前缀当省份”；`list_slice_views` 描述包含“切片视图”。
3. **视图执行双口径与歧义回执**：
   - `run_slice_view(view_id=..., substation_name="千松坝站")`：唯一命中 `"500kV千松坝站"`，单次返回 `admin_province="河北省"`、`dispatch_provincial_grid="冀北电网"` 及逐跳 `source_refs`；
   - `run_slice_view(view_id=..., substation_name="白土窑")`：多命中时返回 `status="ambiguous"` 与 `ambiguous_candidates` 候选清单；
   - 模拟基表列变更时返回 `code="revalidation_required"`。
4. **紧凑表结构回执**：`describe_data_table("SG_CON_SUBSTATION_B")` 默认响应字节数 `<= 2500B`，完整包含 `columns_digest`（含 `PG_ID` 与 `REGION` 外键/字典引用）。

---

## 六、可选元数据增强（Capstone BM25F 与工具簇发现已原生兼容）

Capstone 工具发现引擎现已升级为分字段 BM25F（含词干归一与中文 N-gram）+ 同族 `companion_tools` 提示，网关侧可按需补充以下两项可选元数据进一步提升自然问法首轮命中率：

1. **`verified_view_summary.coverage_by_entity[*].capabilities`**：在已验证视图覆盖摘要中为每个实体补充 1–3 条简短能力标签（如 `{"entity_type": "substation", "count": 1, "capabilities": ["行政省份与调度省网归属"]}`），让模型在首轮无需额外查对象目录即可识别语义视图直接覆盖当前问题。
2. **`_meta['data-gateway/capability'].semantics.search_aliases` 与 `companion_tools`**：在发布期为高频工具声明中英文同义词列表（进入 BM25F `intent` 高权重槽位，如气象工具附带 `["气象站", "weather station", "meteorological"]`）以及跨前缀的显式配套工具列表（如 `["describe_slice_view", "run_slice_view"]`）。

