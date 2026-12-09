# data-gateway 执行链路降节点优化交接说明

基于本地 `local-dev` 数据库 `capstone_thread_events`（2026-12-01 至 2026-12-08）**100 条真实网关指令**的统计与源码交叉核对，当前指令平均消耗 **26.2 轮 LLM**（P50 20.5、P90 54.1、最大 70 轮）、**47.9 次工具调用**（P90 85.2、最大 386 次）、**3.51 次工具报错**，平均耗时 **167.6 秒**（P90 364.8 秒、最大 829.3 秒），其中 **78.2%** 为等待 LLM 响应时间。

本说明定义 `data-gateway`（`/Users/sujiangwen/sandbox/SGAI/data-gateway`）侧的增量兼容改造契约（Wave B1–B4）。`capstone` 侧（Wave A1–A3）独立先期落地；所有新增参数和返回字段均向后兼容旧版调用方与旧版客户端。

---

## 一、实测基线问题与典型案例

1. **异步查询状态机拆碎取数（317 轮 LLM / 564 次控制调用 + 13 次 `bash sleep`）**
   - `attempt_779921d51802348b`（吉林电网 1 小时有功查询，50 轮 LLM / 239.8 s）反复出现：`prepare` → `advance(background=true)` → `bash("sleep 8")` → 连续 3–4 轮 `get_national_query` → `read_national_result`。
2. **结果分页过小（200 行/页）+ `IN` 列表 100 项上限（661 次 `read_national_measurements` + 388 次 `read_national_result`）**
   - `attempt_ad72305fbce249b5`（整理国网省间断面，49 轮 LLM / 386 次工具调用 / 604.5 s）：拉取 8,534 行翻 **43 页**、拉取成员表翻 **103 页**；按变电站 ID 查归属时因单次 `IN` 上限为 100 拆出 **34 组 `prepare + advance + read`（102 次 RPC）**，两次撞破编排 `max_calls=64` 上限。
3. **目录/字典/指标/切片视图发现高度碎片化（1,018 次调用 / 21.3%，跨越 609 轮 LLM）**
   - `attempt_014331c0aeef044f`（核查 Q10 降温负荷，20 轮中有 **17 轮**在逐词逐页调用 `search_gateway_dictionary`、`search_gateway_national_catalog`、`search_gateway_metric_bindings`）；`progressive_discovery.py` 目前未发布 `entry_tools`，导致首轮无网关工具可直接调用。
4. **不透明错误诊断、同类参数割裂与切片视图保存高失败率（351 次错误）**
   - `implementation.py:230-239` 将多种参数/业务错误统一吞没为 `"国调查询失败；核对字段、范围、源授权及任务状态，不跨源补齐。"`（42+ 次，含 `query_national_model_records` 19/107 = 17.8% 报错、`discover_national_measurements` 13/156 报错）。
   - `prepare_national_measurement_query` 19/100 次报错中 17 次为 `metric_not_declared_for_object_type`（指标检索行缺少归属表与量测方法）。
   - `query_national_model_records` 使用 `filters: dict[str, str]` 且强制 `domain`，而 `prepare_national_query` 使用 `filters: list[{field, op, value}]` 且 `domain` 可选。
   - 切片视图三步链路高报错：`prepare_slice_view` 17/51（33%）、`validate_slice_view` 23/33（70%）、`save_slice_view` 8/14（57%），如 `attempt_a3d7761992fd1e64` 与 `attempt_3835744c86d59cbd`；且每次 `save_slice_view` 通过 `server.py:35-45` 修改 `list_slice_views` 的冻结元数据 `search_aliases`，改变 `Snapshot.revision` 触发同任务后续调用报 `gateway_publication_changed`。

---

## 二、Wave B1（P0）：单步同步快路径（`wait_seconds` + `inline_limit`）

**目标文件**：
- `providers/epri-national-dispatch-bus/src/epri_national_dispatch_bus/implementation.py`
- `providers/epri-national-dispatch-bus/src/epri_national_dispatch_bus/operations.py`
- `providers/epri-national-dispatch-bus/src/epri_national_dispatch_bus/measurements.py`
- `providers/epri-national-dispatch-bus/src/epri_national_dispatch_bus/record_execution.py`

**协议约定（全部可选，默认值保持原有行为不变）**：

1. **`prepare_national_query`** 新增参数：
   - `wait_seconds: Annotated[int, Field(ge=0, le=30)] = 0`
   - `sync_max_pages: Annotated[int, Field(ge=1, le=8)] = 8`
   - `background_if_incomplete: bool = False`
   - `inline_limit: Annotated[int, Field(ge=0, le=500)] = 0`
   - 行为：当 `wait_seconds > 0` 时，建库后立即同步执行 `self._advance_records(job, max_pages=sync_max_pages, slot_seconds=wait_seconds)`；若仍为 `paused` 且 `background_if_incomplete=True` 且 `not replan_required`，自动启动后台线程继续推进；若 `inline_limit > 0` 且已存行数 `> 0`，在返回 `data` 中内联 `rows`、`source_codes`、`next_cursor`（复用 `self.read(job, limit=inline_limit)`）。
2. **`prepare_national_measurement_query`** 新增参数：
   - `wait_seconds: Annotated[int, Field(ge=0, le=30)] = 0`
   - `max_initial_calls: Annotated[int, Field(ge=1, le=20)] = 10`
   - `background_if_incomplete: bool = False`
   - `inline_limit: Annotated[int, Field(ge=0, le=500)] = 0`
   - 行为：当 `wait_seconds > 0` 时在 `wait_seconds` 时间窗内同步调用 `self.fetch(job_id, max_calls=max_initial_calls, background=False)`；未完成且 `background_if_incomplete=True` 时转入后台；`inline_limit > 0` 时内联首页 `points`、`next_cursor` 及全任务 `aggregates`。
3. **`advance_national_query` 与 `fetch_national_measurements`** 新增参数：
   - `inline_limit: Annotated[int, Field(ge=0, le=500)] = 0`，已有本地结果时同响应返回首批 `rows`/`points` 与 `next_cursor`。
4. **`get_national_query` 与 `get_national_measurement_query`** 新增参数：
   - `wait_seconds: Annotated[int, Field(ge=0, le=30)] = 0`：当后台线程存活且状态为 `queued`/`running` 时，服务端按 0.5 秒步长等待至任务离开活动态或达到 `wait_seconds` 上限后再返回（消除客户端 `bash sleep`）。
   - `inline_limit: Annotated[int, Field(ge=0, le=500)] = 0`：同响应附带首批结果与 `next_cursor`。
5. **`record_execution.py:51` 后台并发数**：
   - 将结构化查询后台工作线程上限从 `1` 提升到 `4`（保留按 `job_id` 的 `fcntl.flock` 文件锁隔离）。

---

## 三、Wave B2（P1）：本地分页上限提升、批量 `IN` 分片与一键导出

**目标文件**：同 Wave B1 的 `implementation.py`、`operations.py`、`measurements.py`（以及导出模块 `exports.py`）。

1. **`read_national_result`**：
   - `limit` 上限从 `200` 提升至 `2000`（默认保持 `200`）；沿用 `operations.py:403` 既有的 `2_097_152` 字节单响应保护。
   - 新增可选参数 `omit_identical_codes: bool = False`：仅当某列的源编码与显示值不同时保留 `source_codes`，消除全量导出时的冗余 JSON 体积。
2. **`read_national_measurements`**：
   - `limit` 上限从 `1000` 提升至 `5000`（默认保持 `500`），并在 `engine.read(...)` 内增加与结构化读取一致的 `2_097_152` 字节保护。
3. **`prepare_national_query` 的 `IN` 过滤自动分片**：
   - 单条 `IN` 过滤列表上限从 `100` 提升至 `1000`（`operations.py:243`）。
   - 若超过上游单次 SQL 安全列表长度（100 项），在**同一个 `job_id`** 的执行计划内拆分为多段顺序查询，对外仍保持统一游标读取，避免调用方拆出 10–34 个独立任务。
4. **一键本地导出与大块读取**：
   - `prepare_national_export` 新增 `run_sync: bool = False`（默认 `False`）：当源任务已完成且行数 ≤ 100,000 时，在一次 RPC 内同步写完本地 CSV 分片与 `delivery-report.json`，直接返回 `artifacts`（含 `artifact_id`、`size_bytes`、`sha256`）。
   - `read_national_artifact` 的单次 `limit` 上限从 `262144`（256 KB）提升至 `2097152`（2 MB）。

---

## 四、Wave B3（P1）：发布 Progressive `entry_tools` 与联合元数据解析

**目标文件**：
- `src/data_gateway/progressive_discovery.py`
- `src/data_gateway/dictionary_tools.py`
- `providers/epri-national-dispatch-bus/src/epri_national_dispatch_bus/operations.py`

1. **Progressive 目录发布 `entry_tools`**（`progressive_discovery.py`）：
   - 在 `Snapshot.catalog(request)`（`view == 'tools'`）的返回包中增加可选顶层字段 `entry_tools: list[str]`（上限 **6** 个，仅包含当前实例已发布的工具名，不写死任何未授权工具）。
   - 推荐清单（按当前实例实际发布集合过滤）：
     - 平台基础：`list_slice_views`、`search_gateway_dictionary`
     - 国调总线启用时：`discover_national_bus`、`search_national_directory`、`query_national_model_records`
   - Capstone 侧 `DataGatewayMcp._prepare_progressive`（Wave A2）会自动消费该字段并预解析精确契约；旧版缺失该字段时自动回退为 `[]`。
2. **多关键词批量检索与联合元数据工具**（`dictionary_tools.py`、`operations.py`）：
   - 为 `search_gateway_dictionary`、`search_gateway_national_catalog`、`search_national_directory` 增加可选参数 `queries: list[str] | None = None`（最多 8 个关键词），一次返回去重后的合并行与分关键词命中统计（不改变单 `query` 旧调用）。
   - 新增平台只读工具 `resolve_gateway_metadata`：
     - 输入：`queries: list[str]`（1..8 词）、`include_dictionary: bool = True`、`include_national_catalog: bool = True`、`include_metric_bindings: bool = True`、`include_slice_views: bool = True`、`limit_per_section: int = 15`。
     - 行为：在本地 SQLite 索引上一次完成 4 类元数据检索（零上游总线请求），返回结构化分段结果与建议下一步动作。
3. **指标检索行补充所属表与量测方法**（`operations.py`）：
   - `search_national_directory(kind='metrics')` 返回每行补充所属对象表 `TABLE_NAME_ENG`（或由 `OBJ_ID` 映射）及对应的 `measurement_method`（对应 `measurements.ROUTES`），消除跨对象类型套码导致的 `metric_not_declared_for_object_type`。

---

## 五、Wave B4（P1）：精确错误诊断、参数契约统一与切片视图稳定性

**目标文件**：
- `providers/epri-national-dispatch-bus/src/epri_national_dispatch_bus/implementation.py`
- `src/data_gateway/server.py`
- `src/data_gateway/progressive_discovery.py`
- `src/data_gateway/slice_tools.py`

1. **透传脱敏诊断细节**（`implementation.py:230-239`）：
   - 遇到 `ValueError` / `QueryPlanError` 时，不再一律吞没为 `"国调查询失败；核对字段、范围、源授权及任务状态，不跨源补齐。"`；在 `gap(reason, message, ...)` 中附带脱敏后的 `detail`（≤ 240 字符）以及结构化字段（如 `invalid_fields`、`allowed_domains`、`expected_filter_format`、`source_code`）。
   - `BridgeError` 保留 `source_code` 与非敏感阶段标记，便于模型一次修正。
2. **统一 `query_national_model_records` 过滤与 `domain` 推断**（`implementation.py:30-32, 187-188`）：
   - `filters` 同时接受 `dict[str, str]` 与 `list[dict[str, Any]]`（与 `prepare_national_query` 一致，等值项自动转换）。
   - `domain` 改为可选（`Literal[...] | None = None`）：省略时按表名目录确定性推断；若表名跨多个 `domain` 或未注册，在错误 `gaps` 中返回精确允许的 `allowed_domains`。
3. **消除 `save_slice_view` 引起的 `gateway_publication_changed`**（`server.py:35-45`、`progressive_discovery.py:115-118`）：
   - 停止在 `RegisteredToolManager.platform_publications` 中将动态 `view_terms` 写入 `list_slice_views` 的冻结工具 `meta.search_aliases`（否则每次 `save_slice_view` 都会修改 `Snapshot.revision`，使同任务后续调用失败）。
   - 将 `view_search_aliases` 作为顶层非冻结元数据随 `Snapshot.catalog`（与 `verified_view_summary`、`views_revision` 并列）返回，不参与 `Snapshot.revision` 指纹计算。Capstone 侧 `DataGatewayMcp._prepare_progressive` 与 `general-tool-discovery.mjs`（Wave A2）会在加载目录时把 `view_search_aliases` 纳入检索索引。
4. **切片视图一步保存与 `validation_ref` 命名覆盖**（`slice_tools.py:1351-1372`）：
   - `prepare_slice_view` 返回的 `next_action` 直接指向一步式 `save_slice_view(tool=..., arguments=..., ...)`（其内部已执行完整 `validate_slice_view` 校验）。
   - 当调用 `save_slice_view` 同时提供 `validation_ref` 与 `name` 时，允许使用 `name` 覆盖默认视图名称，不再拒绝为 `"验证引用须单独使用"`。

---

## 六、双方对齐的精确契约与验证清单

### Capstone 已/将消费的增量契约字段
- `Snapshot.catalog(view='tools')` 顶层可选字段：
  - `entry_tools`: `list[str]`（未发布时 Capstone 回退为 `[]`）
  - `view_search_aliases`: `list[str]`（不改变 `publication_revision`）
- 既有 `outputSchema`、`status`、`gaps`、`provenance.service_bus_calls`、`provenance.next_actions` 契约保持不变；新增内联字段（`rows` / `points` / `next_cursor`）仅在请求显式传入 `inline_limit > 0` 时返回，不影响未传该参数的旧调用。

### `data-gateway` 定向自动化验证建议
```bash
cd /Users/sujiangwen/sandbox/SGAI/data-gateway
uv run pytest \
  tests/test_progressive_discovery.py \
  tests/test_slice_tools.py \
  tests/test_dictionary_tools.py \
  tests/test_national_dispatch_bus*.py
```
建议新增单测覆盖：
1. `prepare_national_query` / `prepare_national_measurement_query` 传入 `wait_seconds > 0` + `inline_limit > 0` 单次完成并内联首批结果；`wait_seconds = 0` 保持原返回。
2. `get_national_query` / `get_national_measurement_query` 长轮询 `wait_seconds` 在后台线程完成时提前返回。
3. `read_national_result`（limit=2000）与 `read_national_measurements`（limit=5000）受 `2_097_152` 字节保护；`prepare_national_query` 1000 项 `IN` 自动内部拆片并在单 `job_id` 内完整读出。
4. `resolve_gateway_metadata` 与 `queries` 多词批量检索；`search_national_directory(kind='metrics')` 附带表名与量测方法。
5. `query_national_model_records` 兼容列表型 `filters` 与省略 `domain` 自动推断；无效字段/范围报错 `gaps` 包含脱敏 `detail`。
6. 连续保存多个切片视图后 `Snapshot.revision`（`publication_revision`）保持不变，`view_search_aliases` 与 `views_revision` 更新，且 `save_slice_view(validation_ref=..., name=...)` 成功保存。
