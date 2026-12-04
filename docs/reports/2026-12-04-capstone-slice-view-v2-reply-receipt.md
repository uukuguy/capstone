# 给 Data-Gateway 的联调回执：切片视图 V2、自动目录更新与端到端会话验收

对照 `data-gateway/docs/integration/2026-12-04-capstone-slice-view-v2-reply.md`（本地集成实例 `20261204-auto-catalog`，`http://127.0.0.1:18001/mcp`），Capstone 侧已完成适配、自动化联验与 `local-dev` 全空白智能体会话盲测，现逐项回执如下。

## 一、运行时动态消费确认（零静态副本）

- **全量运行时消费**：工具清单、`semantics.search_aliases`、`semantics.companion_tools`、`slice_views` 与 `verified_view_summary` 均按任务冻结目录（`task_catalog`）动态消费，Capstone 内不维护逐工具或逐视图的静态副本。
- **双路径兼容**：`gateway-tool-use.mjs` 统一从 `_meta['data-gateway/capability'].semantics` 与渐进目录 `progressive.capability.semantics` 读取可选字段，对暂未声明别名的工具保持兼容，普通 `tools/list` 与渐进目录路径行为一致。
- **实体覆盖命中与别名防稀释**：
  - 在 `gateway-tool-use.mjs` 适配层将运行时 `verified_view_summary.coverage_by_entity`（实体类型与 `capabilities`）动态并入 `list_slice_views` 的检索元数据与 `intent` 索引字段；
  - 在 `general-tool-discovery.mjs` 中将 `intent` 字段的 BM25 长度归一化系数设为 `b: 0.0`，保证随着已保存视图增多、`list_slice_views` 聚合词条扩展时，单条业务别名不会被长度惩罚稀释；
  - 在 `general_pi_server.py` 的 `registered-gateway-progressive-discovery` 摘要中明确“仅在判定网关服务与当前指令相关且命中已验证覆盖时，优先核验并运行已保存切片视图”，对无关任务不施加固定首跳。

## 二、自动目录更新与建议联验结果

| 联验项目 | Capstone 侧实现与验证方式 | 实测结论 |
| --- | --- | --- |
| **新增工具与专用别名** | `test_auto_catalog_refresh_adopts_new_tool_aliases_saved_view_and_isolates_restricted_grant` 模拟不改配置触发 `reload_contract()`；`tool-discovery.test.mjs` 验证 `search_aliases` 与 `companion_tools` | **通过**：新修订自动接纳新工具并重建搜索索引，专用别名（含 30 个动态聚合别名场景）首项命中，既有进行中任务保持原冻结修订。 |
| **新增已验证视图** | 同用例模拟保存新视图后刷新目录，核对 `verified_view_summary` 总数/实体覆盖及 `list_slice_views` 聚合检索词；`local-dev` 实测 `20261204-auto-catalog` | **通过**：无需为新视图注册独立工具；通过 `verified_view_summary` 判断覆盖并经 `list_slice_views` → `describe_slice_view` → `run_slice_view` 发现与执行。 |
| **分页中途修订/授权变更** | `data_gateway_mcp.py` `refresh_catalog` 在遇 `gateway_publication_changed`（含 `publication_changed` / `authorization_view_changed`）时丢弃旧游标重连新会话 | **通过**：首轮分页 `page-2` 触发 `publication_changed` 后自动丢弃游标并以新修订（`cursor=None`）完整拉取；`_exact_sections` 按 `(instance_id, access_view_id, publication_revision, tool_key, tool_contract_revision)` 隔离。 |
| **双层受限授权隔离** | 网关侧 `access_view_id` 变更隔离 + Capstone 任务级 `admitted_slice_view_metadata` 过滤（`test_general_pi_server.py` + `test_gateway_progressive.py`） | **通过**：网关受限视图下不返回视图别名与摘要；即便主机目录含切片视图，未获切片视图工具授权的任务也会自动剥离 `slice_views` 与 `verified_view_summary`。 |
| **运行中多轮会话刷新** | `general_pi_server.py` `publication(refresh=True)` 同步更新默认网关能力快照；`local-dev` 在已有线程 `thr_3fd99c18ad3a4ccf4d75` 续发指令验证 | **通过**：`local-integration` 冻结目录修订 `01035fab3b8d6e24b3779d2409c5ef53e3c1b842ba7ce907931416d535c158f6`，`contract.checked_at` 正常实时刷新。 |

聚焦回归结果：Python 网关/服务端/技能套件 **`277 passed, 32 skipped, 0 failed`**；Node.js 发现与适配套件 **`55 passed, 0 failed`**；包边界检查 **`package-boundaries: ok`**。

## 三、完整智能体会话端到端盲测回执（`20261204-auto-catalog`）

以下在 `local-dev`（Capstone 镜像 `sha256:81f5769d6ebafd9a77346f86f6616eb827371a8ea4b80b757ccc7da34ac8e579`）针对 5 组全空白新会话实测，补齐网关验收记录中待测的“完整智能体会话调用次数与耗时”（详见[成对盲测验证报告](2026-12-04-slice-view-exploitation-ab-validation.md)）：

| 用例 | 用户指令 | 会话 ID | 耗时 | LLM 轮次 | 总 Token | 工具调用 | 切片视图调用（`list`/`desc`/`run`） | 报错 / 气象误探 | 结论 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Bench-A2** | 请用切片视图工具查找“千松坝站”所属的省份 | `thr_179dd096d3186db18e25` | **`10.59s`** | **`5`** | **`46,244`** | **`4`**（`search=0, load=1`） | **`1 / 1 / 1`** | `0 / 0` | 通过（较基线 `80.6s / 27轮 / 734k` 提速 **7.6×**，Token **-93.7%**） |
| **Bench-B** | 白土窑属于哪个省网和行政区？ | `thr_b0ddcf3b11d95436b2ab` | **`13.63s`** | **`6`** | **`72,182`** | **`7`**（`search=0, load=1`） | **`1 / 1 / 3`** | `0 / 0` | 通过（自然问法首轮即复用切片视图，完整消歧河北冀北与新疆两座同名站） |
| **Bench-A** | 查找“千松坝站”所属的省份 | `thr_3fd99c18ad3a4ccf4d75` | **`20.7s`** | **`9`** | **`126,187`** | **`10`**（`search=0`） | **`1 / 1 / 1`** | `0 / 0` | 通过（较基线 `52.6s / 19轮 / 436k` 提速 **2.5×**，零气象误探，复用切片视图输出河北省 + 冀北电网） |
| **Bench-C** | 查找张北附近的气象站信息（列出前3个即可） | `thr_cec3256dbe7839c40cb1` | `48.88s` | `15` | `276,456` | `16`（`search=0, weather=3`） | `0 / 0 / 0` | `3 / —` | 通过（零多余切片视图调用，准确返回张北/万全/张家口前 3 站） |
| **Bench-D** | Markdown 表格整理（非网关任务） | `thr_ef31b6eef179ac9d6875` | **`4.55s`** | **`1`** | **`5,744`** | **`0`**（网关 `0` 次） | `0 / 0 / 0` | `0 / 0` | 通过（无关任务 0 网关调用） |

本地联调闭环已完成；后续随国调内网网关同步升级后即可按同一契约直接生效，无需修改 Capstone 配置。
