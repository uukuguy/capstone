# Capstone 与 Data-Gateway 高效数据探索及切片视图复用架构设计方案

| 属性 | 说明 |
| --- | --- |
| **文档状态** | Design Proposal（待评审） |
| **编制日期** | 2026-12-04 |
| **适用范围** | `capstone`（`capstone-agent` / `general-pi` 适配层与工具发现执行引擎）、`data-gateway`（MCP 渐进目录、探索工具契约与切片视图引擎） |
| **前置关联文档** | [Capstone 核心能力演进讨论记录](2026-10-07-capstone-core-evolution-discussion.md)、[Data-Gateway 视图构建交接说明](2026-11-26-data-gateway-view-construction-handoff.md)、[网关视图窗口契约交接报告](../../reports/2026-11-27-gateway-view-window-contract-handoff.md) |

---

## 核心摘要

近期围绕“查询变电站所属省份”与“切片视图验证”开展了三次连续会话测试。实测结果揭示了一个反直觉的现象：**切片视图在功能上已经“能建、能存、能跑”，但用户在实际会话中几乎从未真正享受到复用红利。** 一旦离开刚刚保存视图的原会话，哪怕输入一字不差的指令，智能体也会彻底忘记已有视图，退回到 19 至 27 轮的漫长试错链路，甚至在自然问法下先跑去误查气象站。

顺着 PostgreSQL 全量执行轨迹和 `capstone`、`data-gateway` 两端源码向下深挖，我们发现问题的根源不在模型推理能力，而在于系统在 **“探索（Exploration）”与“利用（Exploitation）”的权衡机制** 上存在五处跨仓库结构性断层：

1. **已有视图的三重发现断链**：Capstone 渐进目录适配器静默丢弃了网关顶层发布的 `slice_views` 引导；`list_slice_views` 工具描述漏掉“切片”二字，在词面全词过滤下被误筛；视图列表内部采用整串字面匹配，且自然问法下目录不展示已验证视图覆盖概览。
2. **薄上下文菜单下的词面碰撞偏置**：薄上下文把工具搜索每页结果压到 4 条；`find_business_objects` 描述缺少“站点/省份”常用词，而气象工具正文里的反向警告“不要用 ID 前缀当省份”绕过了 `out_of_scope` 剔除机制，反而成了吸引“省份”搜索词的磁铁。
3. **切片视图抽象层级偏低**：当前记录类切片视图只是“单表严格等值过滤宏”，不支持简称容错、不支持外键字典内联解码，也不支持电网父子层级上溯，迫使模型把一个完整问题拆成多个碎片视图手工拼接。
4. **探索向导契约自相矛盾**：`prepare_slice_view` 在 Schema 中把 `query` 标为可选，函数体却对空值直接报错；`validate_slice_view` 把所有筛选列一律变成同时必填项，直接制造大量无谓试错。
5. **多跳串行轮次放大与元数据分页摩擦**：薄上下文中 `agent_tools_execute` 未进入常驻可见集，多跳查询全部退化为“一跳一轮大模型”；同时 `describe_data_table` 输出冗长列对象触发大观察截断，读一张 25 列表竟要连续分页 8 次。

本方案站在 Capstone 与 Data-Gateway 协同架构的整体高度，提出 **“利用优先、受控探索、验证晋升（Exploit-First, Bounded-Explore, Verified-Promote）”三级数据认知漏斗**，严格恪守 `AGENTS.md` 的三条架构铁律（**不硬编码业务工具或主题词、不强加固定首跳调用或关键词路由、不削弱 Authority 实时核验与证据溯源**），通过网关语义切片视图升级（`gateway-slice-view/2`）、渐进目录协议无损透传、中英文混合分词与多样性召回、以及薄上下文多跳组合编排，将高频跨会话业务问询从 19–27 轮盲探收敛至 **2–4 轮确定性利用**。

---

## 一、问题实证诊断：三个真实会话的链路复盘

企业级数据智能体每天都要面对一个核心张力：**探索（Exploration）与利用（Exploitation）的权衡**。面对陌生的底层数据库表，智能体必须具备查目录、看表结构、做抽样验证的探索能力；但在真实的电力调度与企业运营场景中，绝大多数日常查询都围绕少数核心实体（厂站、电网、机组、断面、结算主体）及其稳定业务关系展开。如果系统无法把经过验证的探索经验转化为低成本、跨会话可发现的复用路径，每一次新提问就会重新翻表、重新猜字段、重新踩报错，用户体验自然像“没头苍蝇”。

为了不做主观臆断，我们从本地 PostgreSQL 会话账本中完整提取了近期三次相关测试会话（共 5 次执行尝试）的逐步骤轨迹与 Token 统计。

### 1.1 五次实测执行基线对比

| 编号 | 会话主题与 ID | 用户指令原文 | 耗时 | 模型轮数 | 工具调用（网关 / 报错） | 总 Token | `list_slice_views` / `run_slice_view` | 关键执行轨迹与结论 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **1-1** | 变电站省份查询与切片视图验证（`thr_014487f4...`） | 现在数据网关中可以查到国网经营区的省网，那我想知道某个变电站所属的省份，如何查找？ | 41.0s | 9 | 15（1 / 0） | 125,729 | 0 / 0 | 翻阅目录与对象契约，推导出 `substation -> PG_ID -> PARENT_ID -> 省网` 查询方案。 |
| **1-2** | 同上（`attempt_6b662a41...`） | 验证以上方案可行，保存为切片视图，然后给我几个例子我试试。 | 134.5s | 31 | 54（32 / **10**） | 1,234,924 | 0 / 2 | 遭遇 `prepare_slice_view` 缺 `query` 报错 2 次、`validate_slice_view` 报错 4 次；首次保存视图 `2d1d61ca...` 把 `ID` 和 `NAME` 同时定为必填导致实测报错，被迫重存 `92493106...`（变电站）与 `2f2b3ec8...`（电网）；`NAME="白土窑"` 因精确相等返回 `[]`。 |
| **1-3** | 同上（`attempt_f26246ad...`） | 请用切片视图工具查找“千松坝站”所属的省份 | 38.5s | 9 | 10（5 / 0） | 147,703 | 0 / **3** | **唯一成功调用 `run_slice_view` 的一次**，但完全依赖第 1-2 轮对话历史中残留的 32 位十六进制 `slice_view_id`；且执行前仍须先调 `find_business_objects("千松坝")` 补全全称 `"500kV千松坝站"`，执行后仍调 `get_business_object` 复核。 |
| **2-1** | 查找千松坝站所属省份（`thr_a200649b...`，新会话） | 请用切片视图工具查找“千松坝站”所属的省份 | 80.6s | 27 | 38（17 / **7**） | 734,433 | **0 / 0** | **与 1-3 提示词一字不差，仅换了新会话。** 搜索 `"切片视图 slice"` 漏掉 `list_slice_views`；连调 `prepare_slice_view` 12 次（报错 6 次）；调用 `describe_data_table("SG_CON_SUBSTATION_B")` 后连续发起 **8 次 `agent_observation_read`** 翻列名，最终改走 `REGION=130826 -> SG_DIC_REGION`（河北省）。 |
| **3-1** | 千松坝站所属省份查询（`thr_0acaff29...`，新会话） | 查找“千松坝站”所属的省份 | 52.6s | 19 | 26（12 / 1） | 436,392 | **0 / 0** | **最贴近真实用户的自然问法。** 首轮搜索 `"station province 站点 省份 查询"` 误中气象工具，连续 3 次误查气象站（`find_weather_stations` ×2 + `weather_station` 对象查询 ×1），随后才转回变电站 `01121308000298`，拿到 `冀北电网` 与 `REGION=130826` 后又做 3 次目录搜索找行政区划表。 |

*表 1：三次真实会话（共五轮执行）全量轨迹审计基线对比。数据来源：本地运行账本实测记录。*

### 1.2 同题三测的轨迹分化图

同样是查“千松坝站所属省份”，三个会话却走出了三条截然不同、损耗悬殊的执行路径：

```mermaid
flowchart TD
    Q["用户目标：查找千松坝站所属省份"] --> C1["会话 1 第 3 轮：原会话内历史残留 view_id"]
    Q --> C2["会话 2：新会话 + 显式提及切片视图"]
    Q --> C3["会话 3：新会话 + 自然问法"]

    C1 --> C1A["find_business_objects 补全全称 500kV千松坝站"]
    C1A --> C1B["直接凭记忆 ID 调用 run_slice_view x3"]
    C1B --> C1C["结果：冀北电网 (9 轮 / 38.5s / 0 错)"]

    C2 --> C2A["搜 切片视图 slice 漏掉 list_slice_views"]
    C2A --> C2B["误调 prepare_slice_view 12 次 (6 次报错)"]
    C2B --> C2C["翻 SG_CON_SUBSTATION_B 分页读取 8 次"]
    C2C --> C2D["走 REGION=130826 查 SG_DIC_REGION"]
    C2D --> C2E["结果：河北省 (27 轮 / 80.6s / 7 错)"]

    C3 --> C3A["搜 station province 站点 省份 查询"]
    C3A --> C3B["首屏被气象工具占据 误探气象站 3 次"]
    C3B --> C3C["转向变电站对象 得 冀北电网 与 REGION=130826"]
    C3C --> C3D["3 次搜目录定位行政区划字典表"]
    C3D --> C3E["结果：冀北电网 + 河北省 (19 轮 / 52.6s / 1 错)"]
```

*图 1：同题三测在不同上下文下的真实执行轨迹与试错分叉。*

### 1.3 四大表象症结归纳

把表 1 和图 1 放在一起看，可以清晰归纳出当前数据探索与利用链路的四个核心痛点：

1. **跨会话资产失忆**：在全部 5 次执行中，`list_slice_views` 的调用次数都是 **0**。已经验证并持久化的切片视图实际上沦为了“当前聊天窗口里的临时剪贴板”，一旦开启新会话，历史探索投入全部归零。
2. **冷启动盲搜跑偏**：用户问一个再正常不过的电力变电站问题，系统第一反应却跑去查气象站。这说明工具发现机制在真实中英文混合提问下极易受词面巧合误导。
3. **探索与建视图高摩擦**：保存两个简单单表视图耗费了 31 轮、54 次工具调用、10 次报错和 123 万 Token；换到新会话只是想查一个站，又在向导报错和表结构分页上消耗了 27 轮与 73 万 Token。
4. **业务口径隐性漂移**：对于“千松坝站所属省份”，会话 1 给出了调度管辖省网（**冀北电网**），会话 2 给出了国家行政区划（**河北省**承德市丰宁满族自治县），会话 3 两者同时查出。智能体究竟回答哪一种口径，取决于它当天“恰好先翻到哪张表”，而不是稳定的领域语义契约。

---

## 二、根因穿透：跨 Capstone 与 Data-Gateway 的五处结构性断层

如果只看对话表面，很容易把上述问题归咎于“提示词写得不够狠”或者“模型不够聪明”，进而试图在系统提示词里塞入“遇到查询先调用 `list_slice_views`”之类的补丁。但这种做法既治标不治本，也直接违背 `AGENTS.md` 关于**不得硬编码业务工具名、不得强加固定首跳动作**的架构原则。

逐行核查 `capstone` 与 `data-gateway` 源码后，真正导致这五类异常的**五处结构性代码断层**水落石出。

### 断层一：已保存切片视图的“三重发现断链”

为什么 `list_slice_views` 在所有会话中都被调用了 0 次？因为从网关发布到模型真正搜到并调用它，中间连续断了三道链条：

- **断链 1A（Capstone 渐进目录协议裁剪丢失）**：在 `data-gateway` 的 `src/data_gateway/progressive_discovery.py`（第 168 行）中，渐进目录顶层专门发布了 `slice_views: SLICE_VIEW_GUIDANCE`，明确写着“先用 `list_slice_views` 检索少量已验证视图，复用已有成果”。但 Capstone 侧 `packages/capstone-agent/src/capstone_agent/data_gateway_mcp.py`（第 400–461 行）的 `DataGatewayMcp._prepare_progressive()` 解析渐进目录包时，只提取了 `items` 与 `providers`，**直接把顶层 `slice_views` 字段静默丢弃了**。模型从头到尾都没见过网关发出的视图使用指引。
- **断链 1B（工具描述用词割裂撞上 `all_terms` 全词硬过滤）**：在 `data-gateway` 的 `src/data_gateway/server.py` 中，`prepare_slice_view`（第 520 行）和 `run_slice_view` 的描述里写了“**切片视图**”，但 `list_slice_views`（第 990 行：“查已有业务清单或对象指标时序视图…”）与 `describe_slice_view`（第 1033 行）的描述里却只写了“**视图**”，漏掉了“切片”二字。会话 2 中模型搜索 `{"query": "切片视图 slice"}` 时，Capstone 的 `packages/capstone-agent/src/capstone_agent/resources/general-tool-discovery.mjs`（第 118 行）发现存在同时包含 `"切片视图"` 和 `"slice"` 的工具（`prepare_slice_view`、`run_slice_view`），立刻进入 `all_terms` 全词命中分支，**直接把不含“切片”二字的 `list_slice_views` 过滤出局**。
- **断链 1C（视图列表整串字面匹配与自然问法零感知）**：即便模型设法调用了 `list_slice_views`，`server.py`（第 1015–1018 行）内部的筛选逻辑是 `if query.casefold() not in " ".join([name, table, metric_id, *columns]).casefold(): continue`——只要模型传入多词或自然问题（如 `"变电站 省份"` 或 `"千松坝站"`），整串包含必然返回空列表。而在会话 3 这种完全没提“切片视图”的自然问法下，渐进目录里没有任何关于“当前工作区已有覆盖 `substation`、`grid` 的已验证视图”的轻量摘要，模型根本无从知晓已有资产存在。

### 断层二：薄上下文菜单（Thin Menu）下的词面盲搜偏置

为什么会话 3 问“查找‘千松坝站’所属的省份”，第一跳却跑去查气象站？这是四个看似独立的小机制叠加共振的结果：

1. **薄上下文页宽过窄**：在普通对话模式（`thinInitialContext = true`）下，`packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs`（第 399–400 行）将 `agent_tool_search` 的每页条数压到了 `pageSize = 4`，单工具摘要上限压到了 `240` 字符。
2. **中英文混合检索对中文子词失明**：`general-tool-discovery.mjs`（第 12 行）按 `/[^\p{L}\p{N}_-]+/u` 切词。会话 3 首轮查询 `"station province 站点 省份 查询"` 被切为 5 个词元。真正应该命中的核心工具 `find_business_objects`，其描述写的是“按业务类别及准确名称/编码检索对象；省、地市…”，既没有 `"station"`、`"province"`、`"站点"`，也因为写的是“省、”而非“省份”，对 5 个搜索词 **0 命中**。
3. **反向警告写进正文，绕过 `out_of_scope` 剔除保护**：Capstone 的 `gateway-tool-use.mjs`（第 28–36 行）设计得非常细心——`gatewaySearchMetadata()` 专门把 `_meta['data-gateway/capability'].semantics.out_of_scope` 从搜索文本中剥离，正是为了防止“不要用 X 查 Y”变成搜索 Y 时的误命中。但 `data-gateway` 的气象工具集（`weather/implementation.py`）却把反向警告 **“不要用 ID 前缀当省份”** 直接写在了 `description` 主正文里，完美绕过了 `out_of_scope` 剥离逻辑！
4. **目录顺序放大了误命中**：`find_weather_stations` 工具名命中了 `"station"`，气象工具正文命中了 `"省份"`，而且 `weather` 工具集在目录注册顺序中排在前列，结果每页仅有的 4 个槽位几乎被气象工具瞬间占满，把模型直接引向了气象站。

### 断层三：切片视图抽象层级错位——“单表等值宏”承接不了“领域语义查询”

就算前面两处发现问题都修好了，如果回到会话 1 保存出来的那两个切片视图（`92493106...` 查 `SG_CON_SUBSTATION_B`，`2f2b3ec8...` 查 `SG_CON_PWRGRID_B`），会发现它们依然非常难用：

- **只支持严格等值过滤（`=`）**：业务人员口语里说的是“千松坝站”或“白土窑”，数据库主表里存的是 `"500kV千松坝站"`、`"白土窑风电场"`。严格等值匹配直接返回 `[]`，导致会话 1 第 3 轮哪怕手里攥着 `slice_view_id`，调用前仍被迫先跑一次 `find_business_objects("千松坝")` 做全称对齐。
- **无法声明式解码字典与上溯父子层级**：查出 `REGION = "130826"` 只是一串行政区划数字编码；查出 `PG_ID = "01011300000003"` 只是一串下级电网 ID。当前记录类切片视图只能包裹单表 `query_source_records`，无法沿网关已知的字典关系（`REGION -> SG_DIC_REGION`）或父子关系（`PG_ID -> PARENT_ID`）一次完成受控投影，迫使模型把一个天然完整的业务问题硬拆成两三个单表碎片视图手工接力。
- **缺乏语义画像与口径标注**：视图本身只记录物理表名和字段名，不声明自己服务哪类实体（`entity_types`）、能回答什么业务问题（`applicable_questions`），也不区分输出的是行政区划还是调度管辖省网。

### 断层四：探索向导契约自相矛盾（Schema 与运行时校验脱节）

会话 1 第 2 轮（10 次报错）和会话 2（7 次报错）中，超过三分之二的错误并非模型胡乱调用，而是工具契约自身在“误导模型”：

- **`prepare_slice_view` 隐式必填陷阱**：`data-gateway` 的 `server.py`（第 502–531 行）在 Python 函数签名里写了 `query: str = ""`，导致导出的 MCP JSON Schema 将 `query` 标记为**可选参数**；然而函数体入口立刻检查空字符串并返回 `invalid_slice_query` 报错。仅这一处契约不一致，就在两次会话中制造了 **7 次**本可避免的失败往返。
- **`validate_slice_view` 全参数强制必填陷阱**：`server.py`（第 1054 行）把视图声明的 `filter_parameters`（例如 `{"ID": "string", "NAME": "string"}`）机械地全部塞进 JSON Schema 的 `required` 列表。模型原本想建一个“按 `ID` 或按 `NAME` 都能查”的通用视图，结果落库成了“必须同时提供 `ID` 和 `NAME` 才能跑”的畸形视图，直接导致会话 1 第 42 步实测报 `gateway_arguments_invalid` 而推倒重做。
- **即席探索与持久化建视图混流**：`prepare_slice_view` 既是探索入口又是建视图第一步，导致会话 2 只是想查一条记录却把它当普通查询工具反复调用了 12 次。

### 断层五：薄上下文执行链路的“轮次放大效应”与大观察分页摩擦

最后，即便进入正常的数据探索阶段，现有运行时也存在两个显著拉长轮次的瓶颈：

- **多跳组合执行器在薄上下文中隐身**：Capstone 架构中原本已经设计了非常先进的 `agent_tools_execute` 组合执行器（支持在单次调用里通过 `calls` 并发批处理，或通过 `program` 编写短脚本连续完成“查对象 → 追父网 → 查字典”，无需每跳都把中间 JSON 送回大模型再推理一轮）。但在 `thinInitialContext = true` 模式下，`general-sdk.mjs`（第 1670 行）的 `createThinToolView` 未将 `agent_tools_execute` 放入常驻可见集 `residents`，同时第 401 行关闭了 `detailedGuidance`。结果在全部 5 次实测中，`agent_tools_execute` 调用次数为 **0**，所有多跳依赖查询都被迫按“一跳一轮大模型”串行慢爬。
- **表结构元数据巨物化分页**：`describe_data_table("SG_CON_SUBSTATION_B")` 返回了高度冗长的嵌套列描述，超出内联阈值后被截断存入 `.observations/*.json`。模型为了浏览一张只有 25 个字段的表有哪些列、哪个列连着字典，竟然不得不在会话 2 中连续调用 **8 次 `agent_observation_read`** 像翻老式翻页机一样逐段阅读！

### 五大结构性断层定位总表

| 断层编号 | 断层名称 | 责任归属与精确源码位置 | 实测直接后果 |
| --- | --- | --- | --- |
| **F1** | 已有切片视图三重发现断链 | Capstone：`data_gateway_mcp.py:400-461`、`general-tool-discovery.mjs:118`；Gateway：`progressive_discovery.py:168`、`server.py:990,1015-1018` | 全部 5 次执行 `list_slice_views = 0`，跨会话视图复用率为 0% |
| **F2** | 薄上下文词面碰撞与气象站偏置 | Capstone：`general-sdk.mjs:399-400`、`general-tool-discovery.mjs:12`、`gateway-tool-use.mjs:28-36`；Gateway：`weather/implementation.py`、`server.py` | 会话 3 首屏被气象工具占满，连续 3 次误查气象站 |
| **F3** | 切片视图停留在单表等值宏层面 | Gateway：`server.py`、`dynamic_slice.py`、`derived_trial.py` | 简称查不到、代码不解码、跨表父子链需手工拆多视图拼接，且口径易漂移 |
| **F4** | 探索向导契约自相矛盾 | Gateway：`server.py:502-531,1054` | 会话 1、2 累计产生十余次 Schema 必填陷阱与 `filter_parameters` 校验报错 |
| **F5** | 组合执行器隐身与表结构过度分页 | Capstone：`general-sdk.mjs:401,1670`；Gateway：`describe_data_table` 输出结构 | `agent_tools_execute = 0`，多跳被迫串行；浏览 25 列耗费 8 次分页读取 |

*表 2：五大结构性断层与代码根因定位汇总。*

---

## 三、总体架构设计：“利用优先、受控探索、验证晋升”三级认知漏斗

要从根本上扭转“探索压倒利用”的局面，我们不能做头痛医头的局部补丁，而应重新确立 Capstone 与 Data-Gateway 在企业数据问答中的协同范式：**高频确定性问题走语义资产利用（O(1) 命中），未覆盖的长尾问题走受控探索，经验证的探索路径沉淀晋升为新资产，供所有后续会话直接复用。**

### 3.1 必须严格守住的三条架构红线（`AGENTS.md` 合规前提）

在展开具体设计前，先明确划清不可逾越的架构边界：

1. **绝不在 Capstone 中立内核中硬编码业务名称**：`capstone-agent` 的通用执行器（`general-sdk.mjs`、`general-tool-discovery.mjs`）绝不写死 `"list_slice_views"`、`"substation"`、`"weather"` 或任何业务表名与业务词。针对 `data-gateway` 渐进目录协议的字段适配，严格收敛在 `data_gateway_mcp.py` 与 `gateway-tool-use.mjs` 这一专职 MCP 适配边界之内。
2. **绝不强加固定首跳动作或关键词路由**：不能因为工作区接入了 `data-gateway` 或存有切片视图，就强制智能体每轮提问先调一次 `list_slice_views`，更不能用“如果用户提到站/省/电量就自动路由到某工具”的硬编码规则。**仅当模型根据当前指令、上下文和已授权能力描述，自主判断需要访问该数据网关时**，才参考网关随渐进目录发布的声明式资产覆盖摘要，合理决定是直接利用已有视图，还是开展受控探索。对纯文本整理、本地计算、潮流仿真等无关任务，网关零触发。
3. **绝不削弱 Authority 证据真值边界**：切片视图不是把历史答案存成静态文本缓存，而是**绑定了源表版本（`source_revision`）与受控字典/关联白名单的可复核查询契约**。每次调用 `run_slice_view` 仍然由 `data-gateway` 实时访问注册数据源（或校验版本一致），并返回可追溯的原始表行坐标、主键值与字典编码，确保所有业务结论有据可查、可回放。

### 3.2 三级数据认知与执行漏斗（L1 → L2 → L3）

我们将企业数据查询抽象为清晰的三层漏斗，逐级收窄探索半径：

- **L1：已验证语义视图利用层（Verified Semantic View Exploitation）**
  - **定位**：服务高频、口径已确认的实体属性、多跳归属与标准指标查询。
  - **准入机制**：模型判断需要访问网关时，通过渐进目录中的**轻量已验证视图覆盖摘要（`verified_view_summary`）**得知目标实体（如 `substation`、`grid`）已有已验证视图 → 调用多维分词检索版 `list_slice_views` → 依据返回的入参模式与输出语义，直接调用 `run_slice_view` 一步拿到带字典解码与溯源引用的权威结果。
  - **预期效率**：**2–4 轮模型交互、2–3 次网关调用、0 报错、耗时 < 18s**。
- **L2：领域对象与声明关系导航层（Object & Declared Relation Graph）**
  - **定位**：当 L1 尚无匹配视图，或视图仅覆盖部分需求时，优先依托网关已建模的业务对象层（`discover_object_catalog`、`find_business_objects`、`get_business_object`）及其**显式发布的关联边与字典属性**开展有界导航。
  - **执行机制**：对于“先找对象 → 再追父级电网 / 查行政区划字典”这类确定性多跳依赖，通过 `agent_tools_execute` 在单轮受控程序内连贯完成，避免把中间 ID 反复抛回大模型进行多轮空转。
  - **预期效率**：**3–5 轮模型交互、0 误探无关工具集、0 报错**。
- **L3：受控物理表探索与视图晋升层（Bounded Table Exploration & Promotion）**
  - **定位**：仅当 L1 与 L2 均未覆盖长尾字段或新型跨表口径时，才允许下沉至物理表层（`search_data_catalog` → 紧凑全列摘要版 `describe_data_table` → `query_source_records` 即席抽样验证）。
  - **晋升闭环**：当探索路径验证通过，且用户明确要求沉淀或任务判定具备复用价值时，通过契约自洽的视图构建接口将其晋升为 **L1 `gateway-slice-view/2` 语义切片视图**，并即时更新 `verified_view_summary`，让此后任意新会话自动转入 L1 利用轨道。

```mermaid
flowchart TD
    U["用户指令进入会话"] --> J{"模型判断：是否需要访问已授权数据网关？"}
    J -- "否（纯本地/文档/其他专业域）" --> OTHER["走对应工具或直接回答（网关零调用）"]
    J -- "是（参考渐进目录与 verified_view_summary）" --> L1C{"L1 检查：目标实体是否已有已验证语义视图？"}

    L1C -- "有覆盖线索" --> L1["L1 语义视图利用：list_slice_views -> run_slice_view"]
    L1 --> L1R{"命中且版本有效？"}
    L1R -- "是（含字典解码与溯源）" --> ANS["输出权威结论与双口径证据（2-4 轮收敛）"]
    L1R -- "未覆盖或 revalidation_required" --> L2

    L1C -- "暂无视图覆盖" --> L2["L2 领域对象与关系导航：对象检索 + 声明关系边（优先单轮组合编排）"]
    L2 --> L2R{"对象与声明关系是否足以作答？"}
    L2R -- "是" --> PROMO_CHK{"是否需要沉淀为可复用视图？"}
    L2R -- "否（存在未建模长尾字段）" --> L3["L3 受控表级探索：search_data_catalog -> 紧凑 describe_data_table -> 即席查询"]
    L3 --> PROMO_CHK

    PROMO_CHK -- "否（一次性问答）" --> ANS
    PROMO_CHK -- "是（验证并固化契约）" --> PROMO["晋升为 L1 gateway-slice-view/2 并刷新目录覆盖摘要"]
    PROMO --> ANS
```

*图 2：Capstone 与 Data-Gateway 三级数据认知漏斗与“探索—验证—晋升—利用”闭环架构。*

### 3.3 领域双口径显式建模：终结“靠翻表碰运气”的口径漂移

以本次测试暴露出的“千松坝站所属省份”为例，电力调度业务中“某变电站属于哪个省”天然存在两个同样权威但含义不同的口径：

1. **行政区划口径（Geographic / Administrative Division）**：对应主表 `REGION` 字段经 `SG_DIC_REGION` 字典解码，千松坝站代码 `130826` 对应 **河北省承德市丰宁满族自治县**（省级行政区为**河北省**）。
2. **调度管辖电网口径（Dispatch Grid Jurisdiction）**：对应主表 `PG_ID` 字段沿 `SG_CON_PWRGRID_B.PARENT_ID` 上溯至省网层，千松坝站隶属于 **国家电网—华北电网—冀北电网**（在国网省级电网公司体系中，冀北电网与河北省电力公司是并列的两家省级电网机构）。

如果在数据模型层面不把这两种口径显式区分开，模型要么只答一半，要么每次会话随机撞上一半。本方案通过在 L2 对象关系目录与 L1 语义视图中同时显式声明 `administrative_region` 与 `dispatch_grid_hierarchy` 两个语义槽位，让单次权威查询就能同时给出两类事实及各自溯源依据，既防止误导业务人员，也避免模型为了猜口径去多跑四五轮目录检索。

---

## 四、Data-Gateway 侧契约与切片视图引擎升级方案

Data-Gateway 拥有底层数据权威、对象目录与切片视图引擎的所有权。要让切片视图真正成为企业级利用的主干道，网关侧需要围绕 **“语义视图模型升级、发现召回重构、探索契约自洽化”** 三个方向协同演进。

### 4.1 切片视图模型升级：从单表等值宏到 `gateway-slice-view/2`

首先在职责上彻底分离**即席探索**与**持久化切片视图**：一次性的探索试查直接调用 `query_source_records` / `query_timeseries_points`，不制造大量无意义的临时视图草稿；切片视图专用于**经验证、带清晰业务契约的长期可复用查询资产**，协议版本升级为 `gateway-slice-view/2`，增加四项核心能力：

1. **候选键与受控匹配算子（`input_modes`）**：
   - 废除“所有过滤列一律同时必填”的旧规则，在导出给 MCP 的 JSON Schema 中采用 `oneOf` 候选入参组（例如 `by_id: {id}` **或** `by_name: {name}`）。
   - 对名称类查询支持网关受控匹配模式 `exact_then_normalized_contains`（先精确匹配，未命中时再做去除电压等级/前后缀空格后的规范化包含匹配，并强制加 `limit` 上限）：唯一命中时直接返回目标记录及 `matched_by` 证据；命中多条时（如搜 `"白土窑"` 同时匹配变电站与风电场）返回结构化 `ambiguous_candidates` 清单供模型二次确认，而非冷冰冰地返回一个 `[]`。
2. **白名单声明式字典解码与有限跳层级上溯（`declared_projections`）**：
   - 严禁放开任意自由 SQL JOIN，但允许切片视图引用网关已注册的**白名单主外键/字典关系**（例如 `SG_CON_SUBSTATION_B.REGION -> SG_DIC_REGION.CODE`）以及**有限深度父子层级链**（例如 `PG_ID -> SG_CON_PWRGRID_B.PARENT_ID`，设置 `max_hops <= 6` 与环路检测）。
   - 执行 `run_slice_view` 时由网关一次性在权威侧完成受控关联，直接输出原始编码、解码名称、完整省网层级链以及每一跳对应的表名和主键 `source_refs`。
3. **结构化语义画像（`semantic_profile`）**：
   - 每个已验证视图强制携带 `domain`、`entity_types`、`applicable_questions`、`output_semantics`、`grain` 和中英文 `synonyms`，成为跨会话检索与口径对齐的“身份证”。
4. **版本绑定与受控失效诊断（`provenance_binding`）**：
   - 记录源表与关联字典的 `schema_fingerprint` 及 `source_revision`；若上游表结构变更，调用视图时返回结构化 `revalidation_required` 诊断码和变更字段说明，引导智能体平滑回退至 L2/L3 补查并重验视图，绝不静默返回错误数据。

以下是升级后的变电站归属语义切片视图契约示意：

```json
{
  "schema": "gateway-slice-view/2",
  "slice_view_id": "sv_substation_province_and_grid_v1",
  "name": "变电站行政区划与调度省网归属查询",
  "status": "verified",
  "semantic_profile": {
    "domain": "grid_topology",
    "entity_types": ["substation", "grid", "region"],
    "applicable_questions": [
      "查询某变电站所属行政省份、地市、区县",
      "查询某变电站所属调度管辖省网及上级电网层级"
    ],
    "synonyms": ["变电站", "厂站", "站点", "省份", "行政区划", "省网", "归属电网", "substation", "province", "grid"],
    "grain": "one_row_per_matched_substation",
    "output_semantics": {
      "admin_province": "国家行政区划省级名称（由 REGION 关联 SG_DIC_REGION 解码）",
      "admin_full_path": "行政区划完整名称（省/市/县）",
      "dispatch_provincial_grid": "国家电网调度管辖省级电网名称（由 PG_ID 沿 SG_CON_PWRGRID_B.PARENT_ID 上溯）",
      "grid_hierarchy": "从所属直调电网到总部的完整层级链"
    }
  },
  "base_table": "SG_CON_SUBSTATION_B",
  "input_modes": [
    {
      "mode": "by_id",
      "required": ["substation_id"],
      "filters": [{ "param": "substation_id", "column": "ID", "op": "exact" }]
    },
    {
      "mode": "by_name",
      "required": ["substation_name"],
      "filters": [{ "param": "substation_name", "column": "NAME", "op": "exact_then_normalized_contains", "max_candidates": 10 }]
    }
  ],
  "declared_projections": [
    {
      "kind": "dictionary_decode",
      "source_column": "REGION",
      "registered_relation": "SG_CON_SUBSTATION_B.REGION->SG_DIC_REGION.CODE",
      "outputs": ["admin_province", "admin_full_path"]
    },
    {
      "kind": "hierarchy_chain",
      "source_column": "PG_ID",
      "registered_relation": "SG_CON_SUBSTATION_B.PG_ID->SG_CON_PWRGRID_B.ID(PARENT_ID)",
      "max_hops": 6,
      "outputs": ["dispatch_provincial_grid", "grid_hierarchy"]
    }
  ],
  "provenance_binding": {
    "base_schema_fingerprint": "sha256:...",
    "relation_versions": ["SG_DIC_REGION:v2026.11", "SG_CON_PWRGRID_B:v2026.11"],
    "return_row_source_refs": true
  }
}
```

#### 新旧切片视图能力对比

| 维度 | `gateway-slice-view/1`（当前实现） | `gateway-slice-view/2`（目标升级） |
| --- | --- | --- |
| **入参约束** | 所有 `filter_parameters` 全部强制 `required` | 支持 `input_modes`（`oneOf` 候选键），按 `ID` 或按 `NAME` 独立调用 |
| **名称匹配** | 仅严格等值（`=`），简称直接返回空集 `[]` | 支持 `exact_then_normalized_contains`，多命中返回 `ambiguous_candidates` 候选列表 |
| **关联与解码** | 单表原始字段，无字典解码、无层级上溯 | 支持网关白名单注册字典解码与有限跳父子层级链，单次返回完整语义结果 |
| **语义描述** | 仅表名、列名、视图名 | 完整 `semantic_profile`（实体、适用问题、双口径输出说明、中英文同义词） |
| **跨会话发现** | `list_slice_views` 整串字面匹配，目录零覆盖摘要 | 渐进目录发布轻量 `verified_view_summary`，`list_slice_views` 支持多维分词排序 |
| **版本与溯源** | 基础引用 | 绑定源表与字典指纹，返回逐跳原始主键 `source_refs`，失效报 `revalidation_required` |

*表 3：`gateway-slice-view/1` 与 `gateway-slice-view/2` 核心能力对照。*

### 4.2 渐进目录发布覆盖摘要与工具词面正负向治理

1. **渐进目录发布紧凑的 `verified_view_summary`**：
   - 在 `data-gateway/progressive-discovery` 协议包中，除继续保留 `slice_views` 使用指引外，新增有界字段 `verified_view_summary`（总字节数严格控制在 **600 字节以内**），仅列出已验证视图总数与按 `entity_type` 聚合的轻量标签，例如：
     ```json
     "verified_view_summary": {
       "total_verified": 4,
       "coverage_by_entity": [
         {"entity_type": "substation", "count": 2, "capabilities": ["行政省份与调度省网归属", "主变与电压等级台账"]},
         {"entity_type": "grid", "count": 2, "capabilities": ["电网层级上溯", "省网汇总指标"]}
       ]
     }
     ```
   - 这样设计既不向初始上下文注入任何大体积视图 Schema，又让模型一旦决定访问数据网关，就能立刻看到“针对变电站/电网，工作区已有现成已验证视图”，从根本上消除“自然问法下跨会话失忆”。
2. **升级 `list_slice_views` 为多维分词语义检索**：
   - 废弃 `server.py:1015-1018` 的整串包含过滤，支持 `entity_type`、`domain`、`query` 联合入参。
   - 对 `query` 做中英文分词（兼容空格分词与中文双字切分），加权匹配 `name`、`semantic_profile`（`applicable_questions`、`synonyms`、`output_semantics`）、`base_table` 及列中文名；返回结果直接内联每个视图的 `input_modes` 摘要与 `output_semantics`，使模型查完列表后多数场景可直接调用 `run_slice_view`，省去一次多余的 `describe_slice_view` 往返。
3. **工具描述正负向词面治理（彻底切断误入气象站诱因）**：
   - **补齐核心工具正向检索词**：为 `list_slice_views`、`describe_slice_view` 统一补齐“切片视图 / 已验证视图 / slice view”；为 `find_business_objects` 补齐“厂站 / 变电站 / 站点 / 省份 / 省网 / 电网 / station / substation / province”等高频正向业务锚点。
   - **把所有反向排斥语句迁出 `description` 正文，统一写入 `_meta['data-gateway/capability'].semantics.out_of_scope`**：将气象工具正文里的“不要用 ID 前缀当省份”等否定式提醒移至 `out_of_scope`（并明确标注 `["不用于电力变电站/厂站查询", "不用于行政省份归属推断"]`）。如此一来，Capstone 的 `gatewaySearchMetadata()` 会自动在词面索引阶段排除这些反向词，避免把查变电站的用户吸进气象站，同时在模型加载契约查看完整说明时依然保留清晰的禁区提示。

### 4.3 探索工具契约自洽化与紧凑元数据输出

1. **修复 `prepare_slice_view` 与 `validate_slice_view` 契约陷阱**：
   - `prepare_slice_view` 改为显式判别式 Schema：要么诚实将 `query` 标为 JSON Schema `required`，要么按 `mode: "by_query" | "by_table"` 使用 `oneOf` 校验，彻底消灭“Schema 说可选、调用就报错”。
   - 限制 `object_type` 参数直接绑定受控 `enum`（列出网关真实注册的对象类型），避免模型盲猜 `"电站"` 或 `"station"` 触发报错。
   - `validate_slice_view` 接收结构化 `input_modes`，允许显式声明候选键组合而非将全部过滤字段强制绑定为 `required`。
2. **`describe_data_table` 默认提供紧凑全列摘要（`columns_digest`）**：
   - 默认响应返回精简列摘要数组，每列仅包含 `[column_name, cn_label, data_type, is_pk, ref_target]` 五个核心元素。一张 30 个字段的物理表完整摘要仅占约 **1.2–1.5 KB**，可直接内联返回给模型，**将原本 8 轮 `agent_observation_read` 翻页降为 0 轮**。详细分布统计、示例值或长注释通过 `include_column_details: true` 或指定 `columns: [...]` 按需拉取。
3. **`discover_object_catalog` 显式暴露双口径关联边**：
   - 在 `substation` 等核心业务对象的目录定义中，同时列出**拓扑关系边**（`PG_ID -> grid`，标注语义“调度管辖电网”）与**属性字典边**（`REGION -> region_dictionary`，标注语义“国家行政区划”），使 L2 探索无需再去物理目录盲搜 `SG_DIC_REGION`。

---

## 五、Capstone 侧协议适配、发现召回与组合执行优化方案

在不破坏 Capstone 通用中立内核的前提下，Capstone 侧围绕 **“协议无损透传、发现引擎升级、薄上下文多跳组合、调查方法论对齐”** 四个关键切点做精准改造。

### 5.1 `data_gateway_mcp.py` 渐进目录协议无损有界透传

- **改造位置**：`packages/capstone-agent/src/capstone_agent/data_gateway_mcp.py` 中的 `DataGatewayMcp._prepare_progressive()`（第 400–461 行）及 `general_pi_server.py` 对应的上下文组装投影逻辑。
- **具体做法**：
  - 按版本化网关协议约定，校验并保留 `packet` 顶层的平台级引导字段 `slice_views`（有界文本，如 `<= 600` 字符）与 `verified_view_summary`（严格结构化白名单校验，总序列化长度 `<= 800` 字节），一并写入已有的 `registered-gateway-progressive-discovery` 上下文源。
  - 若网关未发布该字段（兼容旧版网关），字段自然省略，保持完全向后兼容。
- **架构合规自证**：本改动严格局限在 `data-gateway` MCP 协议适配器内部，仅对协议定义的平台元数据做长度与结构校验后透传，**不出现任何业务工具名、不改变无关任务的首跳行为**，完全满足 `AGENTS.md` 边界要求。

### 5.2 `general-tool-discovery.mjs` 与 `gateway-tool-use.mjs` 召回引擎升级

针对会话 2（搜 `"切片视图 slice"` 丢掉 `list_slice_views`）与会话 3（搜 `"station province 站点 省份 查询"` 满屏气象工具）暴露出的中立发现引擎缺陷，在语言无关层面做四项通用增强：

1. **中英文混合分词与中文双字词元（CJK Bigram）索引**：
   - 升级 `general-tool-discovery.mjs` 的 `searchTerms()`：对 ASCII/数字保持词级切分，对连续中文字符段同时提取**完整短语 + 滑动双字词元（Bigrams）**（例如 `"切片视图"` 生成 `["切片视图", "切片", "片视", "视图"]`；`"省份"` 与 `"省"` 在检索匹配时按子词覆盖计分）。
   - 用**加权覆盖率评分 + 全词完整命中加分**替代原有的硬性 `all_terms` 截断：同时命中“切片”和“视图”的工具排在最前，命中“视图”和 `"slice"` 的 `list_slice_views` 紧随其后，不再被一刀切清零。
2. **跨工具集多样性保底重排（Group-Diverse Top-K）**：
   - 利用 `gatewayToolGroup(publication)`（读取 `_meta['data-gateway/toolset']`）对候选工具做中性分组：当多个工具集均有有效命中时，第一页结果按“高分优先 + 同一工具集首屏最多占 2 席（除非其他工具集无命中）”进行交错排布。
   - 这一规则完全领域中立，既不偏袒也不排斥气象工具——查气象时气象工具依然高居榜首；而面对跨义词 `"station"` / `"省份"` 时，核心业务对象工具集与切片视图工具集必定同时出现在首屏，彻底杜绝某一个垂直工具集垄断整页。
3. **合理放宽薄上下文搜索页宽与选择摘要预算**：
   - 将 `general-sdk.mjs`（第 399–400 行）在 `thinInitialContext` 下的 `pageSize` 从 `4` 适度调整为 `6`（每页仅增加约 350–500 字节），`maxSummaryChars` 从 `240` 调整为 `360`。
   - 在 `gateway-tool-use.mjs` 的 `gatewaySelectionSummary()` 中，按 `out_of_scope -> applicable_questions -> execution_choice -> prerequisites` 的高信息密度顺序裁剪，确保模型仅凭搜索结果页就能一眼分辨工具的正向适用场景与排斥范围。

### 5.3 薄上下文按需启用 `agent_tools_execute` 多跳组合（Code Mode）

在 L2 对象探索或 L3 物理表探索场景下（例如需要“查对象 → 追两层上级电网 → 查行政区划字典”），如果每跳都让模型走一轮 `tool_call -> tool_result -> LLM 思考 -> 下一个 tool_call`，不仅白白消耗 4–6 轮昂贵的模型推理，还不断向历史上下文塞入冗余的中间 JSON。

优化方案兼顾“薄菜单轻量”与“多跳高效”：

1. **保持单跳简单问答的轻量菜单**：对于无需数据网关或单次调用即可完成的任务，不强行塞入冗长脚本教程，避免污染首轮 Token 预算。
2. **在网关多跳衔接处按需暴露 `agent_tools_execute`**：
   - 在 `agent_gateway_guide` 以及 `agent_tool_load` 返回多跳/分页类网关工具后的精简 `selection_guidance` 中，明确提示：当存在多跳确定性依赖（如“根据返回 ID 连续追查父级/字典”）或需并行查多个对象时，可直接通过 `agent_runtime_tools` 激活 `agent_tools_execute`（或评估将其作为极简元工具纳入有网关授权任务的常驻集合，仅占约 220 tokens），在单轮 `program` 内用 `tools.call` / `tools.batch` 完成连贯取数并返回紧凑摘要。
   - 同时保留既有安全边界：`agent_tools_execute` 中的每次 `tools.call` 依然受宿主 `guardToolExecution` 授权校验、契约哈希校验与观察引用账本管控，不引入任何权限绕过。

### 5.4 通用数据调查方法论与失效降级闭环

同步更新 `configs/runtime/general-pi/skills/data-investigation/SKILL.md`，用严格领域中立的语言把三级漏斗固化为通用调查规范：

- 当判断任务需要访问已授权的数据服务时，**优先检查该服务目录中是否已有匹配当前实体范围的已验证视图或预定义聚合契约（L1）**；
- 若无现成视图或视图返回 `revalidation_required` / 部分缺口，保留已有观察与诊断，**依次转向已发布的对象关系接口（L2）或受控目录抽样（L3）**，严禁把未覆盖范围当作“数据不存在”；
- 当问题存在多重标准业务口径（例如行政归属与管理归属并存）且目录同时暴露了对应关系时，**一并查清并分别注明口径与来源引用**；
- 仅在用户明确要求保存或任务需要沉淀复用契约时，校验候选键与边界条件后再持久化新视图。

### 5.5 升级后跨会话自然问法端到端时序图

下图展示了改造完成后，用户在新空白会话中直接用自然语言提问“查找‘千松坝站’所属的省份”时的完整执行链路（主路径 3 轮收敛，并展示无视图时的受控降级分支）：

```mermaid
sequenceDiagram
    autonumber
    actor User as 用户（新空白会话）
    participant Model as Capstone 模型
    participant Adapter as Capstone 网关发现与执行层
    participant GW as Data-Gateway (Authority)

    User->>Model: "查找‘千松坝站’所属的省份"
    Note over Model,Adapter: 初始上下文含渐进目录与 verified_view_summary（标注 substation 有已验证视图）

    Model->>Adapter: agent_tool_search("变电站 切片视图 归属")
    Note over Adapter: CJK 双字分词 + 多样性排序（out_of_scope 已剔除气象反向词）
    Adapter-->>Model: 首屏精准返回 list_slice_views、run_slice_view、find_business_objects

    Model->>Adapter: agent_tool_load(["list_slice_views", "run_slice_view"])
    Adapter-->>Model: 激活精确契约

    Model->>GW: list_slice_views(entity_type="substation", query="省份 省网")
    GW-->>Model: 命中 sv_substation_province_and_grid_v1（含 input_modes 与双口径输出说明）

    alt 主路径：L1 已验证语义视图命中且有效
        Model->>GW: run_slice_view(view_id="sv_substation_province_and_grid_v1", substation_name="千松坝站")
        Note over GW: 受控规范匹配命中 500kV千松坝站；自动解码 REGION 与上溯 PG_ID 链
        GW-->>Model: 返回 admin_province=河北省, dispatch_provincial_grid=冀北电网 + 全跳 source_refs
        Model-->>User: 清晰回答双口径归属与权威溯源（共 3 轮模型交互 / 0 报错）
    else 备选路径：L1 未命中或返回 revalidation_required
        Model->>Adapter: 调用 agent_tools_execute 单轮组合程序
        Adapter->>GW: find_business_objects -> 并发上溯 PG_ID 与查询 SG_DIC_REGION
        GW-->>Adapter: 返回紧凑双口径事实与原始行引用
        Adapter-->>Model: 单轮返回聚合结果
        Model-->>User: 输出双口径结论（并按需提示可重验或沉淀新视图）
    end
```

*图 3：升级后跨会话自然问法“查找‘千松坝站’所属的省份”端到端交互时序图。*

---

## 六、实施路线图、跨仓职责清单与成对盲测验收标准

本方案涉及 `capstone` 与 `data-gateway` 两个仓库的协同演进。考虑到两个仓库独立发布节奏，我们设计为 **低耦合、向后兼容、分三阶段渐进交付** 的落地路径：即使只上线 Phase 1，就能立刻消除 80% 以上的盲搜误探与契约报错。

### 6.1 跨仓库改动清单与 `AGENTS.md` 边界核对

| 仓库 | 涉及模块 / 文件 | 核心改动内容 | 阶段 | `AGENTS.md` 边界合规核对 |
| --- | --- | --- | --- | --- |
| **capstone** | `packages/capstone-agent/src/capstone_agent/data_gateway_mcp.py` | `_prepare_progressive` 按白名单有界透传 `slice_views` 与 `verified_view_summary` | Phase 1 | 仅在 data-gateway MCP 适配层转换协议，零业务硬编码 |
| **capstone** | `packages/capstone-agent/src/capstone_agent/resources/general-tool-discovery.mjs` | CJK 双字分词、覆盖率加权排序、按 `group` 的多样性保底 Top-K | Phase 1 | 完全语言/领域中立算法，零关键词路由 |
| **capstone** | `packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs`、`gateway-tool-use.mjs` | 薄上下文 `pageSize` 调至 6、`maxSummaryChars` 调至 360；优化摘要裁剪顺序 | Phase 1 | 仅调整容量参数与字段优先级，不改变强制首跳规则 |
| **capstone** | `general-sdk.mjs`、`configs/runtime/general-pi/skills/data-investigation/SKILL.md` | 打通薄上下文多跳任务对 `agent_tools_execute` 的顺滑激活；更新中立三级漏斗方法论 | Phase 3 | 保持授权校验与观察引用账本约束不变 |
| **data-gateway** | `src/data_gateway/server.py`、`weather/implementation.py` | 补齐视图/对象工具正向上下文词；将气象反向警告迁入 `out_of_scope`；修复 `prepare_slice_view` 必填 Schema 与 `validate_slice_view` 候选键校验 | Phase 1 | 网关侧拥有自身工具描述与 Schema 自洽权 |
| **data-gateway** | `src/data_gateway/server.py`（`describe_data_table`） | 默认返回紧凑全列摘要 `columns_digest`（单表约 1.2–1.5 KB），详细统计按需展开 | Phase 1 | 不改变底层数据权限，仅压缩元数据投影 |
| **data-gateway** | `src/data_gateway/progressive_discovery.py`、`server.py`、`dynamic_slice.py` | 发布 `verified_view_summary`；`list_slice_views` 多维分词语义检索；落地 `gateway-slice-view/2`（`oneOf` 候选键、受控规范匹配、白名单字典解码与有限跳层级链、`revalidation_required`） | Phase 2 | 仅允许网关白名单注册关系，严禁自由 SQL；保留全量行级溯源 |
| **data-gateway** | `discover_object_catalog` 实现模块 | 显式暴露对象的拓扑关联边（`grid`）与行政字典边（`region`） | Phase 2 | 领域元数据由注册 Authority 声明发布 |

*表 4：Capstone 与 Data-Gateway 跨仓职责分工与 `AGENTS.md` 合规核对表。*

### 6.2 三阶段演进路线图

```mermaid
flowchart LR
    P1["Phase 1：发现止血与契约自洽"] --> P2["Phase 2：语义切片视图 v2 与双口径目录"]
    P2 --> P3["Phase 3：多跳组合提速与资产遥测治理"]

    P1A["1. 透传 slice_views 协议指引"] --> P1
    P1B["2. CJK 分词 + 多样性排序 + 页宽 6"] --> P1
    P1C["3. 迁移气象 out_of_scope + 修复向导 Schema"] --> P1
    P1D["4. describe_data_table 紧凑全列摘要"] --> P1

    P2A["1. 目录发布 verified_view_summary"] --> P2
    P2B["2. list_slice_views 多维语义检索"] --> P2
    P2C["3. gateway-slice-view/2 候选键与白名单解码"] --> P2
    P2D["4. 对象目录暴露行政与电网双口径边"] --> P2

    P3A["1. 薄上下文多跳衔接 agent_tools_execute"] --> P3
    P3B["2. 视图命中率/报错率/失效率可观测指标"] --> P3
    P3C["3. 高频探索路径半自动晋升建议"] --> P3
```

*图 4：三阶段分期实施路线图与模块依赖关系。*

### 6.3 成对盲测验收基准（Paired A/B Evaluation Benchmark）

在 Phase 1、Phase 2 和 Phase 3 交付节点，必须以**全空白新会话**执行以下五组标准化成对盲测（严禁在用户输入中夹带任何 `slice_view_id` 或内部表名），并与第一章实测基线逐项比对：

| 场景编号 | 测试指令与前置条件 | 验证目标 | 量化验收门禁（目标值 vs 当前基线） |
| --- | --- | --- | --- |
| **Bench-A** | 新会话输入：`查找“千松坝站”所属的省份`（工作区已有变电站归属 `v2` 视图） | **自然问法跨会话利用（L1）** | `list_slice_views >= 1` 且 `run_slice_view = 1`；气象工具调用 **= 0**；总报错 **= 0**；模型轮数 **<= 4**（基线 19–27）；耗时 **< 18s**（基线 52.6–80.6s）；同时准确给出行政省份（河北省）与调度省网（冀北电网）及溯源引用。 |
| **Bench-B** | 新会话输入：`白土窑属于哪个省网和行政区？`（库内名称含前缀/后缀且可能存在同名场站） | **简称容错与歧义消解** | 视图 `by_name` 受控匹配不返回静默空集；若存在多个匹配项则返回结构化 `ambiguous_candidates` 清单并清晰区分呈现；总报错 **= 0**。 |
| **Bench-C** | 新会话输入：`查询张北附近气象站昨天的风速观测` | **正向气象检索零回归** | 首轮搜索准确召回并加载 `weather` 工具集；**不**多余调用 `list_slice_views`；证明迁移 `out_of_scope` 与多样性排序未损害气象场景。 |
| **Bench-D** | 新会话输入：`帮我把下面三条调度规程整理成 Markdown 对比表（附正文）` | **无关任务零首跳干扰** | 全部 `data-gateway` 工具调用 **= 0**（含 `list_slice_views = 0`），严格验证无固定首跳、无关键词路由违规。 |
| **Bench-E** | 会话 1 冷启动：`探索某断面关联厂站及电压等级并保存为可复用切片视图`；随后新开会话 2 自然提问查询另一断面 | **L3 受控探索 → 晋升 L1 → 跨会话复用全闭环** | 会话 1 无 `prepare/validate` Schema 报错、`describe_data_table` 分页读取 **= 0**；会话 2 无需提示视图 ID 即自动发现并复用会话 1 沉淀的视图，轮数 **<= 4**。 |

*表 5：五组跨会话成对盲测验收基准与量化门禁。*

---

## 七、待评审确认事项

在进入具体代码实现之前，建议优先确认以下两项实施决策：

1. **实施切入顺序**：建议先并行落地 **Phase 1**（Capstone 侧 `data_gateway_mcp.py`、`general-tool-discovery.mjs`、`general-sdk.mjs`、`gateway-tool-use.mjs` 改动体量小、本地单元测试可直接闭环验证；同时向 `data-gateway` 仓库提交 Phase 1 的工具描述/Schema/`columns_digest` 改动包），随后进入 **Phase 2**（`gateway-slice-view/2` 语义视图与 `verified_view_summary` 联调）。
2. **`data-gateway` 侧仓库修改方式**：目前工作区中 `data-gateway` 为本地调试镜像源码归档（`deploy/local-debug-sources/`），实际源码位于独立网关仓库。请确认是由我们同步给出 `data-gateway` 侧的精确契约交接包/补丁，还是先完成 Capstone 侧 Phase 1 代码实现与回归测试后再推进网关侧升级。
