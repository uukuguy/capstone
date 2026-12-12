# Capstone 设计、实现与产品演进评审

2026-12-12 · dev `dd284370bc6e15c20c29de031b05cdf061cdcba3` · 以下为评审时点的独立判断。改进已进入[统一工作清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)。修复、验证与限制见[实施与试点记录](2026-12-12-capstone-review-implementation.md)。

## 摘要

**让专家探索一次，让团队持续复用，让每个关键结论都可以复核。** 建议将 Capstone 定位为面向企业复杂专业工作的智能分析与持续执行平台，以登记系统的事实和可追溯证据支撑每次交付。

首个旗舰场景建议选用持续更新的专业核查案卷。试点先回答一个问题：同事拿到已经签认的分析方法，能否用新一期数据复核结论、解释变化，并减少一半人工时间？这个目标仍需试验验证。

| 产品层次（建议名称） | 主要交付 | 使用者 |
|---|---|---|
| Capstone Framework | 授权执行、结果准入、证据管理与恢复 | 平台开发团队 |
| Capstone Studio | 数据探索、口径确认、差异复核和交互修订 | 分析师与专业专家 |
| Capstone Applications | 专项监督、负荷分析等可持续运行的业务应用 | 业务部门与管理人员 |

建议优先补齐取数契约、轨迹完整性、副驾协议和提案事务。跨人员复用试点已列入[应用契约交接单](../handoffs/2026-12-12-capstone-supervision-contract-handoff.md)，由 `capstone-supervision` 自主决定是否开展。当前工作台和底座继续演进，暂缓整体重写、增加执行模式和建设通用工作流市场。

### 评审判断

下列分值用于表达本次评审的主观判断，未采用量化测评模型。具体问题和复现条件见第三节。

| 维度 | 评价（满分 10） | 判断依据 |
|---|---:|---|
| 架构分层 | 9 | 四层职责明确 |
| 专业领域扩展 | 8.5 | 领域包和权威系统能独立演进 |
| 证据与结果管理 | 8 | 当前运行来源可追溯，关键结论仍需逐项核对 |
| 长任务与恢复 | 8 | 支持独立任务续行和局部恢复 |
| 企业数据探索 | 8 | 已具备发现和复用能力，历史样本执行成本较高 |
| 确定性取数与方法复用 | 6 | 已能执行分步取数，需验证完整性与方法泛化 |
| 外部应用接入 | 5 | 副驾协议与提案事务存在可复现问题 |
| 代码可维护性 | 6 | 部分业务模块直接依赖存储内部实现 |
| 产品聚焦度 | 6 | 需要持续使用的旗舰场景 |
| 工程验证体系 | 7 | 个别组件测试和宿主行为不一致 |

## 一、建议做出的产品决定

**把 Capstone 定位为面向企业专业分析的可复核运行平台。用电网核查证明价值。** 让专家探索一次，团队能按确认的口径反复执行。数据变化时，平台指出哪些结论受影响、为什么变化、哪些仍有效。业务人员决定是否采纳。

| 使用者 | 需要完成的工作 | 值得交付的产品 |
|---|---|---|
| 一线分析师 | 找对对象，核对口径，处理疑点 | 同一会话内看原始依据、改时间窗、补证、比较前后结果 |
| 专业负责人 | 复核、签认、交给同事复用 | 可逐项复核的结论、方法版本、差异表和签认记录 |
| 企业应用团队 | 将验证过的方法嵌入已有案卷或专题系统 | 有兼容性测试的 SDK、受控取数、回执、异常恢复 |

产品分工建议沿用[四层架构](../../docs/architecture/capstone-framework.md)。Capstone 提供授权、执行、版本、证据、恢复和共享交互。监督应用拥有案卷、风险口径、配方发布和人工裁决。Domain Pack 定义可用操作、业务校验与解释。登记的 Authority 提供数据事实或计算事实。通用 Kernel 不学习省网字段、监督规则和工具名。第一方 App 既服务专家，也作为外部 SDK 的对照客户端。

**首个杀手级场景是可持续复核的专题案卷。** 以抽蓄个例识别为例。用户首次明确对象、时段、数据口径和缺失处理，保留探索尝试。专家只勾选支撑结论的步骤，确认哪些参数可以变化。下一期换时间窗，平台重新授权、检查契约、执行取数、对照两期结果。对新增对象、同名歧义、数据缺口和口径变化分别给出清单。点击任一项可回到数据切片、版本、变化原因和受影响报告段落。副驾只处理例外。签认后保存新版本，可回看旧版本。

最有说服力的演示是现场改一个条件。只改标题时不能重新取数。更换时段时只重算受影响步骤。数据源修订时能区分源数据更正和真实业务变化。无法区分时保持待核实。一次失败保留其他已完成成果。整条演示都要能在另一位有权限的同事账户下重做。

## 二、哪些设计应当保留

| 领域 | 已有能力与代码依据 | 下一步判断 |
|---|---|---|
| 专业可信度 | Kernel [turns.py](../../packages/capability-agent-kernel/src/capability_agent/application/turns.py#L650) 按当轮及绑定构造准入请求，校验 Authority 身份。PyPSA [store.py](../../packages/pypsa-model-authority/src/pypsa_model_authority/store.py#L76) 检查工件和运行归属 | 保留当前运行边界。复用方法时重新执行或显式引用历史，历史证据不能自动成为新证据 |
| 长任务 | [Control service](../../packages/capstone-control/src/capstone_control/service.py#L110) 用操作 ID 与内容摘要判重，分别记录交付、验证和验收。[Mission 回归](../../packages/capstone-control/tests/test_mission_reviews.py) 覆盖独立工作和恢复 | 普通指令处理局部修改，Goal 管单一交付，Mission 管有独立依赖和验收的工作。避免把所有查询升级为 Mission |
| 数据探索 | [网关中继](../../packages/capstone-agent/src/capstone_agent/data_gateway_relay.py#L563) 保存实调参数摘要、结果摘要和版本。[数据导图](../../packages/capstone-agent/src/capstone_agent/gateway_discovery_map.py#L620) 消费结构化来源 | 导图帮助发现候选。结论必须回到原始来源和已确认的业务口径 |
| 交互 | [证据面板](../../packages/capstone-app/src/InferenceEvidencePanel.tsx#L81) 已区分执行与业务核验。主应用有命令、事件投影和重连机制 | 沿用会话、工作台和产品视图。把复核入口放到每条有争议的结论旁边，避免再建独立聊天协议 |
| 资源 | [企业设计第 9 节](../../docs/superpowers/specs/2026-10-15-enterprise-design-final.md#9-企业文件资源与任务上下文2026-10-18-用户确认) 分离上传、存储、处理和上下文预算 | 区分小型内联资料、受控大资源和网关临时结果。任一通道的局部通过都不能代表 GB 级验收 |

历史依据见 [12 月 8 日执行链路分析](../../docs/reports/2026-12-08-data-gateway-execution-chain-handoff.md)。12 月 1–8 日的 100 条指令平均 26.2 轮模型、47.9 次工具调用、167.6 秒，耗时 P90 为 364.8 秒。报告归因 78.2% 时间用于等待模型。样本混合探索与重复查询，不能推算今日性能、可固化比例或节省金额。[早期盲测](../../docs/reports/2026-12-04-slice-view-exploitation-ab-validation.md) 已说明部分视图可以有效复用。建议把优化单位从单轮响应转为同一专题第二次、第三次合格交付。

## 三、代码评审与修复顺序

P0 表示建议阻止对应功能进入正式接入。P1 表示在扩大试点前处理。P2 表示按实际改动逐步治理。以下结论只覆盖点名路径。

### P0-1　嵌入式副驾无法通过当前宿主直接提交指令

[copilotClient.ts 108–154](../../packages/capstone-app/src/copilot/copilotClient.ts#L108) 构造 v1 命令，默认 work 为 wrk_main、期望修订为 0，向 /work 发请求并等待答案。[host_api.py 1585、1684](../../packages/capstone-agent/src/capstone_agent/host_api.py#L1585) 提供 /commands 和独立的 /events/stream。用实际 create_host_app 与内存 Thread 服务请求前者 SDK 路径得到 404，空对象请求 /commands 得到 422，后者仅证明路由存在。[面板测试 63–68](../../packages/capstone-app/src/copilot/CapstoneCopilotPanel.test.tsx#L63) 模拟了成功的 /work。

抽取主 App 的 [v2 命令构造](../../packages/capstone-app/src/threadWorkProtocol.ts#L247)、身份和版本协商、幂等重试、回执和事件订阅。按快照获取 run、work 与修订。202 只表示接收。用同一条命令 ID 恢复不确定提交。验收需实接宿主，覆盖发问、工具、最终产物、断流续读、刷新和切案隔离。外部应用另设适配器的情形需独立验证。

### P0-2　PostgreSQL 提案确认会等待自身持有的锁，业务回调还可能先执行

[action_proposals.py 172–232](../../packages/capstone-agent/src/capstone_agent/action_proposals.py#L172) 外层事务锁住 Thread 行，再经 _collect_proposals 调用 snapshot 和 read_events。[thread_service.py 4657–4665](../../packages/capstone-agent/src/capstone_agent/thread_service.py#L4657) 从池中另取连接并对同一行请求 FOR SHARE。外层等待内层返回，内层等待外层释放。[连接池](../../packages/capstone-control/src/capstone_control/postgres_pool.py#L24) 每次借用独立槽。临时 PostgreSQL 16 实测单次确认触发 55P03，状态仍 pending。800 ms 是探针设置的锁超时。该结果不说明线上超时长度。

[useCapstoneCopilot.ts 179–198](../../packages/capstone-app/src/copilot/useCapstoneCopilot.ts#L179) 先执行宿主回调再写确认。回调成功、确认失败时，两侧状态可分离。重试可能重复应用。该风险来自调用顺序，未实测外部业务副作用。

先让锁内读取和事件写入使用同一事务，避免在写锁下调用会另开事务的公共读入口。随后用按 Thread 和 proposal_id 唯一的持久投影替代前 64 页扫描。区分用户同意、业务应用中、业务回执已确认。外部应用按稳定操作 ID 判重，在业务事务内保存回执，响应丢失先查原操作。简单调换调用顺序仍会留下另一种半完成状态。验收覆盖双击、两人相反裁决、业务成功后断网和单连接池。

### P0-3　展示摘要承担契约判断，实际会漏报和误报

[gateway_connections_runtime.py 121–144](../../packages/capstone-agent/src/capstone_agent/gateway_connections_runtime.py#L121) 将列数和列名分别截到 64，仅从首条记录推断缺省列。[gateway_retrieval_plan.py 239–242、292–325](../../packages/capstone-agent/src/capstone_agent/gateway_retrieval_plan.py#L292) 允许 128 字符的必需列名，实际用该摘要判定。离线调用真实执行器复现两种相反错误。

- 表中存在第 65 列，要求该列时得到 contract_drift。
- 只有长度 65 的列，要求其前 64 字符构成的另一个列名时得到 ok。

对完整的已声明结构做精确比较，再生成展示摘要。无明确结构时说明检查覆盖，区分未知与不存在。超预算返回无法验证。取数失败仍可保留诊断引用，但已验证的下游输入应与诊断引用分开。测试 63/64/65 列、同前缀长名、空表和异构对象行。

### P0-4　固化入口可能交给应用一份不完整或跨轮的步骤列表

[thread_gateway_calls.py 97–191](../../packages/capstone-agent/src/capstone_agent/thread_gateway_calls.py#L97) 从 base_event_seq 正向读取，默认 100 条、最多 200 条、扫描至多 64 页。返回没有下一游标或完整性标记。后端支持 attempt_id，当前 [SDK](../../packages/capstone-app/src/copilot/copilotClient.ts#L51) 没有暴露这个选择。[面板](../../packages/capstone-app/src/copilot/CapstoneCopilotPanel.tsx#L136) 将整个列表传给 onDistill。101 条模拟事件的最后一条来自新 Attempt，导出只得到旧 Attempt 的 100 条。另有 [中继记录上限](../../packages/capstone-agent/src/capstone_agent/data_gateway_relay.py#L608) 和参数截断标志。仅修 HTTP 翻页不足以证明源记录完整。

按已选成果反查依赖，冻结 Attempt、事件水位、调用序号、连接实例与契约版本。游标应能定位单个事件中的多条调用。源端丢失、压缩、参数截断和未完成分页须显式返回。可浏览部分轨迹，缺关键依赖时只保存草稿。完整轨迹仍包含探路、错误纠正和废弃分支，须由专家选定有效步骤并验证回放。验收覆盖第 101/201 条、页内多调用、跨轮、压缩和末页失联。

### P1-1　检查契约和执行之间缺少版本约束，步骤成功的含义过宽

[inspect-tools](../../packages/capstone-agent/src/capstone_agent/gateway_connections_runtime.py#L365) 支持预期修订。[步骤结构](../../packages/capstone-agent/src/capstone_agent/gateway_retrieval_plan.py#L30) 没有预期实例或契约修订参数。调用后记录修订仍允许调用发生在已变更的契约上。各步模板只读取传入 params。当前能力适合顺序批量取数，尚不能表达依赖上一步输出的任意探索链。

探针输入仅含 status=pending 的对象，在无必需列且 fail_step 时返回 ok。这个结果说明未证明数据已经就绪。不能把任意业务字段 status 当通用协议。由适配器按已登记输出契约判断终态、完整分页、覆盖、空集与未知。执行时校验预期版本和当前授权。上游若不支持原子版本检查，在结果接纳时再次校验并隔离漂移结果。首版只允许明确可重放的只读步骤。遇动态依赖时保存待处理项，不自动猜参数。

### P1-2　时间画像可能倒置业务窗口

[data_profiling.py 173–188](../../packages/capstone-agent/src/capstone_agent/data_profiling.py#L173) 对字符串排序，指定列缺失时自动替换为检测列。探针中 12 月 12 日 01:00 +08:00 对应 12 月 11 日 17:00 UTC，比同日 20:00 UTC 更早，返回顺序相反。按瞬间归一化排序和去重，保留原始时区。显式列不存在、未声明时区、日期与时刻混用时返回可解释的限制。加入同一时刻不同表示、跨日和无效值测试。

### P1-3　临时落盘和长期证据需要不同生命周期

[ReadonlyArtifactStore 40–141](../../packages/capstone-agent/src/capstone_agent/gateway_retrieval_plan.py#L40) 用进程内队列清理临时结果。上限设为 1，连续三次创建存储实例各写一份，目录保留 3 份。进程内达到上限又会淘汰旧结果。读取会将整个受限对象载入内存。[调用路径](../../packages/capstone-agent/src/capstone_agent/gateway_connections_runtime.py#L212) 在溢出判断前已完成编码。这些特征只适合有界临时交换。

为临时引用声明过期时间、所属作用域、大小与摘要。用持久索引管理总字节预算和重启回收。正式案卷显式转存经授权的版本化资源，验证摘要后提交引用。大表用分片读取和增量摘要。测跨实例读取、重启后配额、并发峰值内存和过期行为。临时路径不可作为唯一复核入口。

### P1-4　专业答案准入有一项可重复的回归

[端到端用例 226–296](../../packages/pandapower-application/tests/e2e/test_answer_admission.py#L226) 第 292 行期望 guide_access_verified，实际 deterministic_information。独立重跑同样失败。[Kernel](../../packages/capability-agent-kernel/src/capability_agent/application/turns.py#L652) 将成功且无状态、不要求证据的发现排除于 authority_attempted。[领域策略](../../packages/pandapower-domain-pack/src/pandapower_domain/answer_admission.py#L46) 先匹配只读观察，名单中包含操作列表和操作描述。两种来源同时存在时，指南分支失去机会。领域单测 24 项均通过。

在 Domain Pack 中明确混合输入优先级。保留结果证据和非法引用的优先判断。对已验证指南加成功无状态发现，按当前架构返回指南级保证。单独的真实模型读取维持原有口径。工具失败不得借指南升级。用同一张测试表覆盖这三种组合和随后真实计算。本次复现的是标签错误，未证明计算数值错误。

### P2　逐条切开跨层依赖，减少同类回归

当前 thread_service.py 6737 行，general_pi_server.py 4217 行，host_api.py 2035 行。最值得处理的信号是提案模块依靠私有锁、私有快照和连接方法识别存储实现，导致内存测试通过而 PostgreSQL 路径失败。先提取一项提交提案裁决的存储接口，内存与 PostgreSQL 同跑契约测试。再抽取共享 Thread 客户端和网关结果校验器。保留公开协议，按调用方逐步替换。暂缓整体重写、拆微服务和增加执行模式。

## 四、真正值得建立的核心能力

### 1. 从一段成功探索生成一份可以验证的方法

将调用轨迹作为候选。应用保存业务问题、口径、负责人、版本和签认。宿主保存来源实例、已准入工具及修订、参数摘要、步骤依赖、完整性、输出摘要和到期策略。运行时重新检查授权，凭据不进入配方。先用固定输入回放，比较结构、对象集合、单位和允许误差，再用未见对象和新窗口验证泛化。应用发布签认版本，失败保留上一版和失败位置。

### 2. 从答案级来源前进到关键结论逐项复核

[已有反例测试](../../packages/pandapower-application/tests/e2e/test_answer_admission.py#L179) 故意改变正文，保留同一组真实引用，仍得到 lineage_verified。这个测试准确描述了保证边界。建议先做用户会据此决策的数值、排名与阈值判断。每条记录包含对象、窗口、单位、输入版本、结果定位、变换及容差、核对状态。Domain Pack 解释业务口径，Authority 提供原值。应用用核对后的值渲染表格和关键句。自由分析保留解释与不确定性。无法核对时保留草稿并标出缺口。不得由另一次模型回答签发验证。

### 3. 从重跑整份报告前进到只更新受影响的结论

复用 Work 修订、Attempt、资源版本与现有回执。保存来源切片 → 处理步骤 → 结论 → 图表或段落的依赖。区分方法版本、输入数据版本和展示版本。新数据需要重新取证。只有输入、授权、方法和适用范围都匹配时才允许复用。未知依赖扩大重算范围并说明原因。对比完整重算，检查漏算和无关重算。故障恢复只重试未完成的独立步骤。

### 4. 第二增长方向是有边界的电网情景比较

用户从观测异常进入专业分析，需要先确认设备映射、模型修订、开关状态、参数、边界和场景假设。缺失时交付清单和可用的描述性结果。满足条件后，由应用明确授权并做类型化交接，分别运行登记的基准和对照方案。把观测事实、计算输出、模型解释、人工结论分列显示。禁止从拓扑可视化直接推导可运行电气模型。统一电网模型和跨域自动推演延后。

## 五、建议的投入与停止条件

建议首轮将 40% 的投入用于探索固化、确定性执行与方法复用，25% 用于结论核验、证据与增量更新，20% 用于真实专业应用和用户体验，15% 用于工程可靠性、协议统一和技术债治理。按试点中实际节省的人工时间调整比例。此分配是讨论建议，未获排期或预算承诺。

| 阶段 | 交付 | 继续投入的条件 |
|---|---|---|
| 0–2 周 | 并行修复快轨校验、轨迹完整性、宿主协议、提案事务及指南准入 | 上述反例成为回归测试。实际宿主、PostgreSQL、嵌入式组件和一次真实模型工具执行贯通。分别放行适用范围 |
| 3–6 周 | 一个专题，两名不同角色，三次不同窗口执行。首次探索、签认、重跑、差异和例外补查 | 另一位专家能复核，未见对象有效。没有静默遗漏、越范围复用或错误标为已核实 |
| 7–12 周 | 扩到第二个专题，例如迎峰度夏负荷分析。增加结论定位和按依赖更新 | 两个应用案例复用同一套宿主能力，新增专题不需要给 Kernel 添加业务条件。通过后再推广 SDK |

时间是建议顺序，未按团队容量估算。首轮建议抽取 30 条经授权脱敏的任务链，固定来源快照并分为探索、重复、修订三组。保留未见对象。对同一任务比较当前流程、人工确认配方、配方加局部重算。分别记录失败和人工修正时间，避免只看成功样本。再用真实变化的来源做影子核对，不对外发布试验结果。

**首要指标为第二次合格交付的人工分钟数。** 从接到变更到复核人确认，分别计人工时间和墙钟时间。配套统计所有重复任务中的适用率、签认后跨人复用率、P50/P90、模型调用、网关调用、漏算和误报。建议试点目标为人工时间中位数下降至少 50%，已签认且输入完备的固定取数段模型调用为零。任何关键结论错误标为已核实，暂停相关方法发布。样本不足以推断整体可靠性。若多数任务不重复或维护成本抵消节省，保留来源定位与差异复核，暂缓建设通用配方市场。

## 六、验证记录与边界

本次按关键链路抽查代码、架构、演进笔记与历史实测报告。未逐行审计全仓。既有聚焦测试共 135 通过、1 失败，失败项单独重跑仍失败。

| 验证范围 | 结果 |
|---|---|
| capstone-agent 的 test_p0_exploration_capabilities、test_p1_p2_capabilities、test_gateway_connections_runtime | 8 通过 |
| test_kernel_bound_admission、test_native_execution_authority、test_product_series_streaming、Control test_mission_reviews | 90 通过 |
| CapstoneCopilotPanel.test.tsx | 2 通过，使用模拟 HTTP |
| pandapower-domain-pack 的 test_answer_policy | 24 通过 |
| pandapower-application 的 e2e/test_answer_admission | 11 通过，1 失败。脚本化模型传输，包含实际专业执行边界 |

附录中的独立复现脚本 使用测试夹具和合成输入。PostgreSQL 模式只在临时目录启动 Unix 套接字实例，结束后关闭清理。在评审基线下，将附录代码另存为 `runs/capstone-review-dd284370/probe.py`。从仓库根目录执行以下命令。第一条使用本机 Homebrew PostgreSQL 16。若只检查内存路径和临时文件，去掉 `--postgres`。

```sh
packages/capstone-agent/.venv/bin/python runs/capstone-review-dd284370/probe.py --postgres
packages/pandapower-application/.venv/bin/python -m pytest -q packages/pandapower-application/tests/e2e/test_answer_admission.py -k current_published_guide_admits_reader_text
```

外部接入指南列出的 73252e84 与本次 HEAD 在所查副驾、提案、取数计划、画像、轨迹导出、宿主 API 和 Thread 服务文件上无差异。未核验外部应用实际依赖、代理改写或线上行为。未执行生产数据、真实 Provider、跨云验收、压力测试或完整安全审计。此报告用于决策，未修改产品或正式计划。

## 附录　独立复现脚本

下列代码保留本次评审使用的测试输入。脚本打印观测值，运行成功仅表示检查已执行。请按第三节逐项比对结果。使用独立的开发环境运行，避免依赖后续版本变化的测试夹具。

<details>
<summary>展开 Python 脚本</summary>

```python
"""Offline review probes. Run with the capstone-agent project interpreter."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packages/capstone-agent/tests"))
from test_thread_http_api import _app, _service, _auth, TestClient
from test_p1_p2_capabilities import _PlanRegistry, _PlanAccess, _plan_tools
from capstone_agent.gateway_retrieval_plan import run_readonly_retrieval_plan, ReadonlyArtifactStore
from capstone_agent.thread_gateway_calls import extract_thread_gateway_calls, HOST_VERIFIED_GATEWAY_EVENT

app = _app(_service())
with TestClient(app, base_url="http://localhost") as client:
    for route in ("work", "commands"):
        response = client.post("/api/v1/threads/thr_demo_39/" + route, headers=_auth(), json={})
        print("POST", route, response.status_code)

for payload, column in [
    ({"columns": [f"c{i}" for i in range(65)], "rows": [list(range(65))]}, "c64"),
    ({"columns": ["x" * 64 + "y"], "rows": [[1]]}, "x" * 64),
    ({"status": "pending"}, None),
    ({"columns": ["a"], "rows": []}, "a"),
]:
    access = _PlanAccess("demo", _plan_tools(), lambda *_: {"structuredContent": payload})
    step = dict(step_id="read", tool_name="query_rows", connection_id="demo",
                required_columns=[column] if column else [], on_empty="fail_step")
    receipt = run_readonly_retrieval_plan(_PlanRegistry({"demo": access}), {"steps": [step]})
    print("plan", str(column)[:8], receipt["status"], receipt["steps"][0]["status"], list(receipt["data_handles"]))

def event(i):
    trace = dict(registered_tool_name="query", tool_name="query", tool_call_id=str(i),
                 read_only_verified=True, status="ok", catalog_revision="v1",
                 tool_contract_revision="v1", arguments_sha256="a"*64, output_sha256="b"*64,
                 observed_at="2026-12-12T00:00:00Z", arguments={})
    return NS(event_type="runtime_event", attempt_id="a" if i < 100 else "b",
              payload=dict(gateway_event_provenance=HOST_VERIFIED_GATEWAY_EVENT, gateway_call_trace=trace))
service = NS(snapshot=lambda _: NS(base_event_seq=0),
             read_events=lambda *_: NS(events=[event(i) for i in range(101)], has_more=False))
result = extract_thread_gateway_calls(service, "demo")
print("export", len(result["items"]), result["items"][-1]["attempt_id"], sorted(result.keys()))
with TemporaryDirectory() as root:
    for i in range(3):
        ReadonlyArtifactStore(Path(root), max_items=1).put(str(i).encode())
    print("store with limit 1 after three starts", len(list(Path(root).glob("*.blob"))))

from capstone_agent.data_profiling import profile_table_data
print(profile_table_data(["t"], [["2026-12-12T01:00:00+08:00"], ["2026-12-11T20:00:00Z"]])["time_coverage"])

if "--postgres" in sys.argv:
    import subprocess
    import psycopg
    from capstone_agent.thread_service import PostgresThreadService
    from capstone_agent.action_proposals import resolve_thread_proposal, list_thread_proposals
    from capstone_agent.thread_protocol import EventEnvelope
    from dataclasses import replace
    pg = Path("/opt/homebrew/opt/postgresql@16/bin")
    with TemporaryDirectory(dir="/tmp") as tmp:
        data = tmp + "/pg"
        subprocess.run([pg/"initdb", "-D", data, "--no-locale", "-E", "UTF8", "-A", "trust"], check=True, stdout=subprocess.DEVNULL)
        ctl = [pg/"pg_ctl", "-D", data, "-w"]
        subprocess.run([*ctl, "-l", tmp+"/log", "-o", f"-k {tmp} -c listen_addresses=''", "start"], check=True)
        try:
            db = PostgresThreadService(f"host={tmp} dbname=postgres options='-c lock_timeout=800ms -c statement_timeout=3000ms'")
            db.initialize()
            tid = "thr_demo_39"
            snap = _service().snapshot(tid)
            db.create_thread(snap)
            prop = dict(proposal_id="prop_scope_1", action_type="update_draft_scope", title="Scope", payload={})
            evt = EventEnvelope("evt_review_001", 1, "runtime_event", 1, tid, snap.run.run_id, None, None, None, None, "2026-12-11T00:00:00Z", "public", {"action_proposal":prop})
            with db._connect() as conn:
                db._insert_event(conn, evt)
                conn.execute("UPDATE capstone_threads SET last_event_seq=1 WHERE thread_id=%s", (tid,))
            print("before", list_thread_proposals(db, tid)["items"][0]["status"])
            try:
                print(resolve_thread_proposal(db, tid, "prop_scope_1", status="applied", note=None))
            except psycopg.errors.LockNotAvailable as exc:
                import traceback
                print(exc.sqlstate, traceback.extract_tb(exc.__traceback__)[-2:])
            print("after", list_thread_proposals(db, tid)["items"][0]["status"])
        finally:
            subprocess.run([*ctl, "stop", "-m", "fast"], check=True)
```

</details>
