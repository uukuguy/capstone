# Capstone 评审结论与修复交接文档

## 交接元数据与工作区状态

- **评审基线**：`dev` 分支 `6d9a8d92`（2026-11-30）
- **代码规模基线**：21 个包，非测试代码约 18.8 万行（Python 123,516 行 + TS/TSX 31,187 行 + 嵌入式 `.mjs` 33,512 行），测试代码 135,473 行（测码比约 0.72，Python + TS 测码比约 0.88）。
- **原始交接时的工作区状态**（基线 `6d9a8d92`）：
  - 第 1 批与第 2 批修复均保留在本地未提交工作区，共涉及 **45 个已修改文件**与 **1 个新增源码文件**（`packages/pypsa-model-authority/src/pypsa_model_authority/handoff.py`），以及本交接文档。
  - `docs/status/RESUME-NEXT-SESSION.md` 为本次会话开始前即已存在的未提交修改，全程未做任何改动；后续整理提交时请**务必保留并排除出本次修复提交**。
  - 尚未执行 `git commit` 或 `git push`。

---

## 本轮文案复核（2026-11-30）

### Goal 恢复后采用新窗口和分母

在 local-dev `6d0483c8` 复跑后，Goal 会话 `thr_406ecdc808fc38c76a90` 在首次派发后暂停。独立补充指令完成时派发计数仍为 1。显式恢复后，计划更新到第 2 版，两次派发后达到 `completed`。三个文件下载摘要均一致，独立复算均值 20 MW、覆盖率 75%。合成验收指令没有指定年份，模型在合成文件中采用 2025 年，此次只核对月日、分母、数值与流程，不用于验收全国实测窗口。

同版本的 Mission `goal_181ded5cf3948b7e505e86ed5b0c1eb6` 显式恢复后先接收缺少原文的文件，随后改派任务。第二份 9,310 字节 Markdown 包含来源事件 `evt_194e5f6b1b0d5307` 的人工决定，独立回读确认引用中的双空格与换行，原文摘要与委派记录一致。Mission 在修订 35 达到 `delivered`。旧验收脚本因读取当前投影中没有的 `authority_source` 字段在结题后退出，已通过现行委派绑定和交付产品字段独立核实。复核回执位于本机 `runs/review-remediation-20261130/dev-6d0483c8/`。

local-dev `a90606b9` 的新会话 `thr_643a47ea1275af440348` 使用合成样本。Goal 在第二条 Instruction 后进入 `paused`。操作员用独立指令将窗口从 11 月 1 日改为 11 月 2 日 00:00–01:00，确认均值只计有效样本。独立指令完成时 Goal 仍暂停，派发计数保持为 2。显式恢复后，Goal 从计划第 1 版调整至第 3 版，累计派发 6 次并达到 `completed`。

从服务端下载的 CSV 有 4 个 15 分钟点位，功率依次为 12、空值、18、30 MW。按 3 个有效样本复算均值为 20 MW，按全部 4 个点位复算覆盖率为 75%，与报告一致。暂停、独立指令、恢复回执和交付物保存在本机 `runs/review-remediation-20261130/dev-a90606b9/fresh-goal/`。

### Goal 同名文件实际读取验收

旧运行版本的全国抽蓄会话 `thr_0c01a299fe4834463a11` 在第七次派工后到达 completed。终态报告仍将末日补查的 50,400 个分钟点计入未查。独立核对补查后的覆盖表得到 3,852,000 个实查无记录分钟点与 14,244,480 个未查分钟点，实测数据不足以判定全国异常事件数。该会话的终态报告未通过内容验收。

PR #391 合入 dev `554608a6`。local-dev 重建后，API 与 worker 使用同一镜像 `sha256:34d68327dc4122b47c4f75df899326be2dba2763d43d84c032423e79a4c9e2c7`。新会话 `thr_8d496fd033624ad9fbbc` 先发布 138 字节的合成基线 CSV，暂停期间独立指令发布同名 29 字节文件。显式恢复后计划修订为 2，第二条 Instruction 以具体产物 ID 读取新版并交付 validation.md，Goal 到达 completed。下载核验确认 177 天、254,880 分钟点与输入 SHA-256 `aa68ac2d9925b6719f9430431116ae179ee3af8b1fbaa9709a60ea594de7d579`。该验收覆盖同名产物的跨指令版本绑定。

原始事件、下载报告与摘要在本机 `runs/review-remediation-20261130/national-gateway-goal/`，新版复测在其 `version-binding-retest/` 子目录。

同一全国会话随后分别测试了两条更正路径。直接选择两个历史产物时，PostgreSQL 提交快照保存了完整的两份输入，但该指令交付的报告称无法读取材料。经会话材料接口重新上传原件后，指令 `attempt_d730483fd731a91d` 完成，产物 `final_gap_report.md` 的 SHA-256 为 `59c10265c9fdcb9f30f3b834c265db72242a45ca20880739bae3320037e8f94f`。逐行比对 33 个省网并独立汇总 75 行覆盖表，实查无记录与未查分别为 3,852,000 和 14,244,480 个分钟点。该报告完成原窗口的缺口交付，全国事件数仍无法判定。

PR #395 合入 dev `4c0f7485` 后重新构建 local-dev。API 与 worker 镜像一致，Native Pi 材料暂存代码和 SDK 代码均与主线摘要一致。第一次复测同时载入了上传副本。第二次在同一会话显式清空上传材料选择，提交快照仅有两个所选历史产物，资源清单为空。指令 `attempt_c4bbe5b0702a3143` 到达 completed。下载的 `isolated_source_check.md` 摘要为 `92302981e015ab7e3bb324c464a12f193c27e3336633ece2930fbf637672fd4d`。文件大小、两份摘要、材料路径、第 13 个省网对象福建的 ID、空基线引用和末日引用、JSON 第三个键及值类型均与原件独立读取结果一致。此次验收覆盖从原会话直接选择历史产物进行后续核查的路径。

### Mission 显式恢复复测

#### 子 Goal 发起核对

local-dev 修订 `4e2098e8` 上，Mission `goal_41429932ea133797a36d31a5dd602517` 已将分析派给子 Goal。子 Goal 询问时窗、分母与文件写入条件后，子任务和父 Mission 均进入暂停。操作员在子会话补充四个样本，发送回执为 accepted。独立执行随后失败，未生成要求的切片文件。显式恢复沿用了原会话和工作项。恢复评审再次询问已经给出的参数，父子任务第二次暂停。

核查发现两处缺口。组织者要求交付 `mission_slice.md`，派发时仅选中两个切片工具。恢复评审又仅接收独立执行成功时保存的补充指令。PR #432 涉及规划时的工具选择提示。PR #433 涉及失败后保留操作员原话和失败标记，内存与 PostgreSQL 的成功、失败组合共四项通过。原 Mission 的最终文件、计算结果及组织者交付仍待在原会话验证。本机回执位于 `runs/review-remediation-20261130/pr425-live/`。

在 local-dev `df6cbfaf` 上，原子会话事件 384 显示恢复评审读取了执行失败的操作员指令，正确采用四个样本、时窗与两个分母，并修订计划。计算指令随后因工具注册版本变化在准备阶段被拒绝。PR #437 将该原因写入面向用户的失败回执，PR #438 允许在子 Goal 发起并已确认的暂停后调整任务。local-dev `87ab4fec` 上，原 Mission 保留第 1 代委派记录，显式恢复后向新子会话 `thr_7138febcbf3d0f53d4f45343b84cbea7` 派发第 2 代任务。此记录覆盖到第 2 代绑定成功。

第 2 代子任务已交付 `mission_slice.md`。从服务端下载的 3,232 字节文件 SHA-256 为 `6498f14c88f23f1d905c21880d2434fdacabcd5175372d03f768de4a25f5dd87`。四个合成点依次为 16、缺失、24、32 MW。按有效点复算均值为 24 MW，按四个计划点复算覆盖率为 75%。

原会话普通指令完成了第一轮结题，但未取得子任务文件的只读输入。显式恢复部分交付后，组织者复核取得两份文件的读取授权。事件 448 为授权记录，449 为复核请求。组织者读到实际文件后，将报告内容由“无法核实”更新为“达成”。最终三项裁定依次为未达成、达成、达成，Mission 以 `delivered / partial_delivery` 结题。第一代暂停前未保存默认说明，第二代才补存；两代子线程不同。报告第 9 节将补存解释为目录登记矛盾，此项表述有误。终态与逐项说明见本机 `runs/review-remediation-20261130/pr425-live/review-readback-outcome.json`。

#### 第一代子任务暂停前保存说明与恢复配额

local-dev `87ab4fec` 上的新 Mission `goal_c910a67dc988a40d6a878c151ecafa26` 经操作员纠正提前等待后完成首次派发。第一代子任务在事件 34 首次发布 `default_stats_notes.md`。交还前最后一次发布为事件 144，文件为 4,634 字节。暂停观察序号为 159。操作员在同一子会话独立保存 `operator_slice.md`，事件 234 发布了 4,962 字节的切片。两个文件均通过下载、字节数与 SHA-256 校验。回执保存在本机 `runs/review-remediation-20261130/dev-87ab4fec-fresh-child-handoff/pre-replan-verified-inputs.json`。

首次显式恢复时，第一代子 Goal 已用完两次 Instruction 配额。组织者随后接收切片与配额说明，尝试在暂停期间更新计划，控制层拒绝了该操作。

local-dev 从 `23abff86` 重建后，同一 Mission 再次显式恢复。修订 26 将配额耗尽原因交给组织者复核。组织者保留五条验收标准和原任务历史，改派 `slice-compute-goal`。接手任务按三个有效点计算均值 24 MW，覆盖率为 3/4（75%）。组织者获准读取并复核了 6,471 字节的 `mission_slice.md`，下载文件 SHA-256 为 `1031f79c79ee6a8f3aeb90f19d121e4724cfe32e03f98d2f4a50e6946855a2a9`。

修订 43 以 `delivered / partial_delivery` 结题。五项依次为证据不足、证据不足、未达成、达成、达成。结题复核缺少第一代子会话的文件授权，计算工作由新子会话接手。终态和读回记录分别保存在上述本机目录的 `replanned-terminal-mission.json`、`replanned-organizer-readback.json`。

#### 组织者发起核对

local-dev `8886b177` 新建 Mission `goal_95ad4fb527e9eb50b93dc887b91c3801`。控制事件第 3 条暂停，第 4 条显式恢复，第 7 条更新计划，第 10 条首次委派 Agent。暂停期间的独立指令已完成，恢复前没有委派。子任务通过核验，Mission 在修订 19 达到 `delivered`。

子 Agent 答复和下载的 5,518 字节 Markdown 均逐字引用 D-07 决定，保留双空格、换行和有效时段分母。下载文件的 SHA-256 为 `5446d9db9c602e7702913e08f8d85f42c6413669edd731ac8cdedfe7ec7cf960`。事件与原文核验回执保存在本机 `runs/review-remediation-20261130/dev-8886b177/mission/`。

local-dev 修订 `4ffedf23` 的 D-08 合成切片会话 `thr_0d51e5913d138ce24acb` 在组织者复核重试后到达 delivered，修订号 34。人工决定随委派进入 Markdown，下载文件共 4757 字节，SHA-256 为 `c2e296eb7c0a3faf3a83c0370c3fc4d3667dbd957a2769c0824a6c5623d15db4`。独立复算得到平均功率 20 MW、窗口覆盖率 75%。本机证据保存在 `runs/review-remediation-20261130/dev-4ffedf23/mission-adaptive/`。

local-dev 使用 dev 修订 `381a91c7`。操作员在 Mission 暂停期间提交独立指令，补充 D-07 的缺失值和分母口径，随后显式恢复 Mission。两次运行均交付。下载的 Markdown 均逐字保留口径中的双空格和换行。

| 会话 | 终态与修订号 | 下载字节数 | SHA-256 |
| --- | --- | ---: | --- |
| 原会话 `thr_220614f26491bba324a7` | delivered，34 | 8372 | `253204a6aa9a02be3c56367507ed664bf1ee12aeb8b71ea1a783737044c81d94` |
| 新会话 `thr_2c775abf71e3b2d86f28` | delivered，30 | 5093 | `ceb83e53f6abf8627466aab28f7242fc8d4e7a7a1e72adffd3fdee1f04cb327e` |

本机复核目录为 `runs/review-remediation-20261130/explicit-resume-retest/`。其中 `after-rebuild/` 和 `fresh-session/` 分别保存恢复前后事件、最终状态和下载正文。本次验证覆盖人工口径随委派进入交付物。全国半年数据覆盖与逐个例归因仍待业务数据验证。

### 原评审核销

#### 后续合入与复验

| 范围 | 合入与验收边界 |
| --- | --- |
| Goal 动态改派 | local-dev `cb2d07e6` 新会话 `thr_ad71e1ea022f003d6800`。独立指令补充合成切片和分母后，首次恢复因复核提案结构无效而再暂停。显式重试复核成功，保留已完成步骤，计划从修订 1 更新为 2。新指令按 11 月 2 日 00:00–01:00 和仅有效样本分母执行。Goal 两次派发后达到 `completed`。下载的 CSV 和 Markdown 均通过摘要校验，独立复算为 20 MW 和 75% 覆盖。 |
| Mission 暂停与原文 | PR #357 合入 `6c050b75`。原会话和新会话的显式恢复复验见本页上节。PR #379 合入 `acef1dcf`，校验 Mission 上下文入口的请求绑定。两份已有交付在 `cb2d07e6` 重建后从接口重新下载，字节一致。 |
| PostgreSQL 委派读取 | PR #374 合入 `9d807325`，覆盖委派请求的 PostgreSQL 行读取。当前 `finish_attempt` 在打开 Thread 事务前查询 Mission 队列归属，对应 PR #338（`18175e45`）的修复。其他持锁读路径与 Control 幂等账本仍需单独核查。 |
| 异步执行队列 | PR #355 合入 `bb77c598`，以事件通知替代异步等待者的毫秒级轮询。原评审中的 200 Hz 轮询条目按此合入核销。 |
| Kernel 公开失败诊断 | PR #369 合入 `4ffedf23`，删除返回相同诊断的重复分支。371 项 Kernel 应用测试通过，macOS 定向检查和治理检查通过。 |

Goal 验收原始记录在本机 `runs/review-remediation-20261130/dev-cb2d07e6/fresh-goal/`。
全国案例已按用户决定保留 6 月 1 日至 11 月 24 日的窗口，并交付覆盖缺口报告。末日实查包含 33 个省级电网的抽蓄电力及十三陵电站两项蓄能指标，35 个对象与指标组合均未取得有效样本。14 个省级电网查询了整窗，另外 19 个仅查询末日。现有证据无法判定事件数量、逐例成因或通道容量缺口。本机复核报告保存在 `runs/review-remediation-20261130/national-gateway-goal/verified-gap-report.md`，末日实查回执为同目录的 `last-day-probes.json`。

初次复核对照 `6d9a8d92` 与当时的工作区补丁。下文的原始套件计数沿用评审记录。剩余 P1/P2/P3 条目仍需逐项核查。架构结论仅覆盖已检查路径。

截至 dev `9169ea9f`，可核实的交付如下。真实会话记录对应各自运行时使用的版本。

| 范围 | 交付与验证 |
| --- | --- |
| Mission 的人工决定原文 | PR #352 合入 dev `df07815d`。local-dev 会话 `thr_0ac1291853d4f1c3b6ed` 的子 Goal 收到来源事件 `evt_77911ba3f14e8d24` 及用户原文。下载的 Markdown 为 11,027 字节，SHA-256 为 `a8cbcc0f6bd66ee68f3776236acb3fa9b3514e2987e53ddfa052114897e4b0c2`。逐字节比对确认报告保留双空格和换行。 |
| Mission 暂停期间独立查询 | 同一会话在用户显式恢复之前出现 `mission.prepare_task → mission.ready → command.delegate_next`。原文传递通过，暂停边界验收失败。PR #357 针对这一具体路径；复验须检查独立指令完成后仍为暂停、首次派工晚于显式恢复、子任务按新决定交付。 |
| 暂停期间的会话与并发策略 | PR #344 保留页面进入后台后的 Thread 状态。PR #345 为并发指令原子发布按内容区分的策略文件。两项均通过 macOS 检查并合入。 |
| Goal 准备阶段恢复 | PR #347 在指令识别失败且 worker 确认执行尚未开始时，允许 Goal 在已有预算内重试一次。合入后在 dev 复跑 8 项针对性测试通过。 |
| Mission 双次人工核对 | local-dev 主会话 `thr_9aecd047210808702c23` 两次进入 `paused / organizer_waiting_user`。第一次显式恢复后派发单日窗口核查，第二次显式恢复后派发结论任务 `conclusion-20260601`。两次决定均为验收输入。 |
| Goal 末步复核 | PR #341 允许复核者在最后一步给出后续 Instruction，并沿用当前步骤的预期结果。覆盖范围为计划更新逻辑。 |
| Native Pi 就绪接口 | PR #342 已合入。匿名请求仅收到 `{"status":"ready"}`，持控制令牌的请求可读取身份与能力。两种响应均禁止缓存。 |
| App 流式消息 | PR #343 已合入。SSE 解析覆盖跨读取边界的换行、多行数据和单事件大小限制。 |
| PyPSA 权威交接、模拟器证据作用域、数据库连接与锁序 | 分别通过 PR #329、#331、#332 合入。PR #338 将任务结算时的 Mission 队列归属读取移到 Thread 加锁之前，内存与 PostgreSQL 两种存储均通过锁边界验证。 |
| Mission | PR #330 已合入。local-dev 会话 `thr_99cf07fee68afb7d9ebe` 在缺少匹配分区时暂停。独立查询后显式恢复，按验收指令接受的范围给出部分交付。原窗口的抽蓄事件仍待核实。 |
| Native Pi | PR #334 提交 `d04cd34f` 在 Linux 容器测试中通过 22 项。两个 worker 入口均产生公开终态答复。macOS 门禁通过，合入 dev `e98af99b`。 |
| Goal | local-dev 会话 `thr_b1fe64722f6411e61788` 两次暂停并显式恢复。第一次独立查询将窗口定为北京时间 6 月 1 日全天，恢复派工引用 `attempt_37906e4bec53af66`。第二次确定原位保留缺失，禁用插值和跨年替代，恢复派工要求保存决定并区分已核实覆盖与未能判断的异常。 |
| 开发门禁与公开案例 | PR #336 补充 Control 测试、App 类型检查和 HTTP 响应头。PR #337 限制演示凭证的路由范围；跨工作区授权另行核查。 |
| 历史回放 | PR #339 已合入。v0.2 结果按剔除自引用字段后的载荷验证，证据按完整载荷验证。330 项本地轨迹测试通过。 |

第二次恢复后的结论任务依赖两个已验证子任务。委派记录明确要求保留张河湾 6 月 1 日全天窗口、逐项保留缺失、列出 21 个整点起算的四小时窗口，并限定单日结果的适用范围。窗口任务的 17 份成果通过下载大小与 SHA-256 核验。独立 Instruction 的缺失处理表有 10 行，窗口表的 21 行均为“无法判定（证据不足）”。

**最终验收。** local-dev 会话 `thr_9aecd047210808702c23` 的 Mission `goal_30eaabe2e2b564de315e6ad55ad656d4` 达到 `delivered / satisfied`。覆盖核查、单日窗口核实、结论交付三个子任务均达到 `verified`。主会话已给出可见结论。最终子任务的 29 份产物均从成果接口下载并核对了大小和 SHA-256。单日没有可读实测来源，21 个滚动窗口均无法判定。177 天的范围尚未逐日扫描。

末步复核曾因产物引用未获准而暂停。验收人员显式恢复子 Goal 后，仅重试复核，子 Goal 以两次执行达到 `completed`。这次会话使用修复前的运行时。两条人工决定原文均能在主会话的命令及执行记录中逐字核对，子任务的决定文件只取得委派转述。后续 D-07 复测在原会话和新会话均核对了交付物中的决定原文，包括双空格和换行，详见上文“Mission 显式恢复复测”。

Goal 共派发 6 条 Instruction。末步复核曾进入 `goal_review_unavailable`，显式重试复核后达到 `completed`，未重跑取数。通过成果下载接口核对了结论正文、过程 JSON、96 行 CSV 和决定记录的 SHA-256。四项指标各缺失 1440/1440，六个四小时段均无法判定。末次执行工作区缺少结论文件副本；已从原任务的成果接口取回该文件。该验收只覆盖单站、缺数及两次人工决策。

## 一、两轮评审总体结论（原评审基线）

Capstone 的顶层架构设计扎实，但经过企业工作区、Goal/Mission 控制面、Native Pi、多版本研究策略与 PyPSA 多领域包的快速迭代，代码实现层积累了显著的结构债务与生产级隐患。

### 1. 已确认的架构优势
- **四层所有权骨架清晰**：保持 `Application -> Domain Pack -> Kernel -> Registered Authority` 方向；`packages/capstone-model-capability-spi/src/capstone_model_capability_spi/__init__.py` 与 `capability-agent-kernel` 保持严格领域中立，未发现 pandapower/PyPSA 业务泄漏。
- **所查权威接口的对象边界**：`pandapowerNet`、`pypsa.Network`、`pandas.DataFrame` 在所查权威执行路径中由 `grid-simulator` 与 `pypsa-model-authority` 持有，所查跨边界调用采用 JSON 子进程协议。
- **控制面与沙箱底座规范**：`capstone-control` 保持零反向导入 `capstone-agent`，基于 `Goal.revision` CAS、`objective_revision` 与 `FOR UPDATE` 单聚合事务；Native Pi 具备每任务独立 OS UID、`nftables` 按 UID 限流、`pidfd_open` + `/proc` 清理、`O_DIRECTORY|O_NOFOLLOW` 产物采集与 `PinnedGitFetcher` commit pin 防线；前端 `capstone-app` 开启 `strict: true`（0 `any`、0 `@ts-ignore`、0 `dangerouslySetInnerHTML`）。

### 2. 五类系统性问题汇总

以下五项保留原评审时的判定。执行修复前请对照上表核销已合入的范围，特别是 Native Pi 就绪接口、Mission 结算前的队列读取及 v0.2 回放。跨工作区授权、其他持锁读取及物理目录隔离仍需各自的验证记录。
1. **安全与隔离边界漏洞（P0）**：Native Pi `inputs/` 与 `sdk.json` 跨任务竞态（第 1 批已修）、`tool-composition-worker.mjs` 子进程的 JS/Python 操作系统隔离待验，组合工具注册已核实要求 bash 与 write 授权（`tools.python` 超限已改 `SIGKILL`，JS/Python 沙箱待收紧）、`/health/ready` 未鉴权暴露、PyPSA `plan_cli`/`sector_cli` 缺失 handoff 校验（第 1 批已修）、`CAPSTONE_THREAD_OPEN_ACCESS=true` 解除站内高危管理路由鉴权并绕过 `CAPSTONE_PUBLIC_DEMO`、无跨工作区授权校验（IDOR）。
2. **PostgreSQL 并发与性能瓶颈（P0/P1）**：系统性 `threads`/`attempts` AB-BA 锁序反转（第 1 批已修）、事件循环同步 DB 阻塞（第 1 批已修）、缺少核心热路径索引与建表并发锁（第 1 批已修）、部分热路径重复建连（第 2 批增加空闲连接复用；并发连接上限与异常清理仍需验证），但仍保留 `finish_attempt` 持锁内嵌套查 Control、只读路径冗余锁与写放大、`capstone-control` `_operations` JSONB 膨胀问题。
3. **证据链强契约与重放完整性（P0/P1）**：`grid-simulator` 作用域校验缺口与模型加载二次读盘 TOCTOU、跨运行 `result:`/`evidence:` 在共享工作区被复用、回答正文伪造内联 SHA-256 引用、混合 General Pi + Domain 提权等问题已分两批修复大半；仍剩多处静默吞掉必需持久化/错误级审计异常、v0.2 重放校验与物理目录隔离。
4. **GB 级企业资源与模型上下文（P1）**：分块协商、暂存恢复、历史产物及网关正文边界已定向验证。分块清理中断后，1 GiB 资源实测同时占用 3 GiB，现有生命周期应保留三倍预留。本地双任务并发及同步完成请求的测量见下文。云端延迟和仍返回整文件 `content_base64` 的入口需分别核查。
5. **God 文件、层边界侵蚀与工程治理（P1/P2/P3）**：`thread_service.py`（6,471 行）、`general_pi_server.py`（3,370 行）、`runner.py`（2,363 行）、`CapstoneAssistantThread.tsx`（1,950 行）高度耦合；`capstone-agent` 与应用包存在领域硬编码及绕过 Pack 直连 Authority；CI/Makefile 漏项在第 1 批已补齐关键门禁，但容器非 root/瘦身、Action SHA 锁定、Ruff/Biome 统一静态检查仍待治理。

---

## 二、已完成修复与验证（第 1 批 + 第 2 批）

### 第 1 批（P0 安全隔离、数据库死锁、PyPSA Handoff 与 CI 门禁）

1. **Native Pi 沙箱与中继安全加固**
   - `packages/capstone-agent/src/capstone_agent/general_pi_executor.py`：`inputs` 初始目录权限收紧为 `0o700`，`finalize_permissions=True` 时收紧为 `0o500`/`0o400`。
   - `packages/capstone-agent/src/capstone_agent/general_pi_server.py`：写入阶段传 `finalize_permissions=False`，完成 `chown(0, uid)` 与 `0o550`/`0o440` 后再拉起子进程，消除 `sdk.json` 全局可读窗口；`next-uid` 改为同目录 `NamedTemporaryFile` + `flush` + `fsync` + `0o600` + `os.replace` 原子写入；新增 `_bearer_token`，统一 `relay_presentation_templates`、`relay_managed_resources`、`relay_debug_observation`、`relay_mission_tools`、`relay_domain_tools`、`relay_data_gateway` 6 个中继端点的严格 `Bearer ` 前缀校验。
   - `packages/capstone-agent/src/capstone_agent/resources/tool-composition-worker.mjs`：`tools.python` 输出超限时改用 `child.kill('SIGKILL')` 强制终止，避免进程滞留。
2. **PostgreSQL 已识别路径锁序调整、热路径索引、事件循环解耦与上传路径校验**
   - `packages/capstone-agent/src/capstone_agent/thread_resources.py`、`packages/capstone-agent/src/capstone_agent/resource_manifest.py`：显式拒绝 `file_name` 为 `'.'` 或 `'..'`，堵住目录穿越漏洞与 `IsADirectoryError`。
   - `packages/capstone-agent/src/capstone_agent/thread_service.py`：在 `release_attempt_for_domain`、`_interrupt_expired_attempts`、`append_runtime_event`、`finish_attempt` 四处统一锁序为 `capstone_threads -> capstone_thread_attempts`；在 `_THREAD_SCHEMA` 补齐 3 个热路径索引；在 `initialize()` 中加入 `pg_advisory_xact_lock`。
   - `packages/capstone-agent/src/capstone_agent/host_api.py`：`submit_thread_command` 中的 `is_archived`、`record_rejected_command` 与 `service.submit_command` 移入 `run_in_threadpool`，解除 FastAPI 事件循环阻塞。
   - `packages/capstone-agent/src/capstone_agent/resource_projection.py`：为 `synchronize()` 增加无锁游标快路径，避免只读 `GET` 抢占 `capstone_threads FOR UPDATE`。
3. **Control `/api/v1/control/missions` 过滤修复**
   - `packages/capstone-control/src/capstone_control/store.py` 与 `packages/capstone-agent/src/capstone_agent/control_host.py`：为 `MemoryStore.list` 与 `PostgresStore.list` 新增 `missions_only: bool = False`，`list_missions` 传入 `missions_only=True`，不再将普通 Goal 伪装为 Mission 返回。
4. **PyPSA 权威侧 Handoff 校验统一**
   - 新增 `packages/pypsa-model-authority/src/pypsa_model_authority/handoff.py` 共享校验模块。
   - 在 `ops_cli.py`、`plan_cli.py`、`sector_cli.py` 接入 `authorize_handoff` 并支持 `--handoff-ledger` 显式传参，同步更新 `pypsa_capacity_planning/profile.py`、`pypsa_sector_coupling/profile.py` 与 `pypsa_power_operations/profile.py`。
5. **模拟器作用域与 Kernel 观测字段补全**
   - `packages/grid-simulator/src/grid_simulator/context_scope.py`：对 `result_ref`、`base_result_ref`、`candidate_result_ref` 与 `evidence_ref` 补齐 `application-context-scope.json` 祖先链校验。
   - `packages/capability-agent-kernel/src/capability_agent/application/turns.py`：在 `TurnController._admit_answer` 补传 `observed_capabilities` 与 `failed_capabilities`。
6. **CI 门禁与基础 HTTP 安全响应头**
   - `Makefile`：新增 `test-capstone-control` 并接入 `test` 与 `check-pr`；`check-types` 增加 `npm run check --prefix packages/capstone-app`。
   - `packages/capstone-app/Caddyfile` 与 `deploy/dev-trial/Caddyfile`：补充 `X-Content-Type-Options: nosniff`、`Referrer-Policy` 与 `X-Frame-Options: DENY`。
   - `.github/workflows/verify.yml`：补充顶层最小权限 `permissions: { contents: read }`。

### 第 2 批（证据引用隔离、伪造内联引用拦截、TOCTOU 与数据库连接池）

1. **共享 `PandapowerToolService` 工作区跨运行引用隔离**
   - `packages/capstone-agent/src/capstone_agent/structural_context.py`：`checked_management` 与 `management_for` 校验并透传 `prior_result_refs`（`result:sha256:<64hex>`）。
   - `packages/pandapower-domain-pack/src/pandapower_domain/tool_service.py`：维护按任务隔离的 `_task_refs`（最多保留 256 个任务）与 `_record_task_refs`；在共享工作区（`workspace_id != task_id`）且无委托执行时，拒绝访问未显式授予（非当前任务产生或未在 `prior_result_refs`/`prior_evidence_refs` 中声明）的 `result:`/`evidence:` 引用。
   - 回归测试：`packages/pandapower-domain-pack/tests/test_tool_service.py`（`test_shared_workspace_blocks_ungranted_prior_result_refs`）、`packages/capstone-agent/tests/test_main_chain_context.py`（`test_management_for_forwards_prior_result_refs_and_validates`）。
2. **回答正文伪造内联引用拦截与 General Pi + Domain 混合执行降级**
   - `packages/pandapower-domain-pack/src/pandapower_domain/answer_admission.py`：新增 `_has_unadmitted_inline_ref`，拒绝在回答正文中出现但未经当次运行准入的内联 `result:sha256:` / `evidence:sha256:` 引用。
   - `packages/capstone-agent/src/capstone_agent/delegated_runtime.py`：在 `DelegatedRuntime.admit_attempt` 中增加 `_INLINE_SHA_REF` 扫描；当前混合来源降级仅覆盖无显式 business admission、存在 native authority receipt 且已完成的 General 结果含非 Authority 来源的路径（`limited` / `mixed_general_and_authority_execution`）。
   - 回归测试：`packages/pandapower-domain-pack/tests/test_answer_policy.py`（`test_admission_rejects_fabricated_inline_sha256_references`）、`packages/capstone-agent/tests/test_delegated_runtime.py`（`test_admit_attempt_downgrades_forged_inline_refs_and_mixed_general_authority`）。
3. **`grid-simulator` 模型加载单次读盘（TOCTOU 修复）与版本号动态读取**
   - `packages/grid-simulator/src/grid_simulator/models.py`：`_verify_artifact` 直接返回校验后的 `bytes`，由 `_require_with_artifact` 传入 `load_network` 解码，消除校验后再二次读盘的竞态窗口。
   - `packages/grid-simulator/src/grid_simulator/operations.py`：`_environment_describe` 改为读取 `engine.version`（移除对实际传参场景下硬编码 `"3.4.0"` 的依赖，仅 `engine is None` 时回退）。
   - 回归测试：`packages/grid-simulator/tests/test_contexts.py`（`test_load_network_reads_model_artifact_once_without_toctou`）。
4. **线程安全 PostgreSQL 连接池（无外部 `psycopg_pool` 依赖）**
   - `packages/capstone-agent/src/capstone_agent/database_connect.py`：基于标准库 `queue.LifoQueue` 实现 `DatabaseConnectionPool`、`pooled_database_connection` 与 `close_database_pools`。
   - `packages/capstone-agent/src/capstone_agent/thread_service.py`、`packages/capstone-agent/src/capstone_agent/ledger.py`、`packages/capstone-control/src/capstone_control/store.py`：接入空闲连接复用（`capstone-control` 通过独立 `_PostgresPool` 保持零 `capstone-agent` 导入边界）。
   - 回归测试：`packages/capstone-agent/tests/test_database_connect.py`（连接池生命周期测试）、`packages/capstone-agent/tests/test_thread_postgres.py`（新增真实 PostgreSQL 并发用例，原记录中跳过）。锁序替身测试只断言首条加锁 SQL。真实并发用例同步两个线程的起点，但未断言第二条命令的回执或第二次认领结果。

两个实现的队列容量只限制空闲连接数；队列为空时会新建连接。在 Agent 实现中，提交失败或回滚异常后的连接仍会进入释放流程，后续是否复用仅取决于 closed/broken 标志。验收还需覆盖并发上限与事务清理失败。

共享工作区的当次产出许可存于进程内，按任务最多保留 256 项任务记录。进程重启或记录淘汰后，后续调用需要重新取得显式授权。应分别验证未授权引用被拒和仍有效的授权在恢复后可用。

### 已观测的验证结果汇总

#### 第 2 批最终修改后执行的测试（所有目标用例 0 failed）

| 验证范围 | 执行条件 | 观测结果 |
| --- | --- | --- |
| `packages/pandapower-domain-pack/tests` | 非沙箱运行 | **163 passed, 0 failed** |
| `test_domain_execution_lifecycle.py` | 非沙箱运行 | **16 passed, 0 failed** |
| `packages/grid-simulator/tests` | 沙箱内运行 | **281 passed, 2 skipped, 0 failed**（含 `test_contexts.py` 11 passed） |
| `packages/capstone-control/tests` + `test_database_connect.py` + `test_agent_delegation.py` + `test_thread_postgres.py` + `test_host_ledger.py` | 沙箱内运行（未设 `CAPSTONE_TEST_DATABASE_URL`） | **125 passed, 79 skipped, 0 failed**（真实 Postgres 用例因缺少数据库环境变量跳过） |
| `packages/capstone-agent/tests/test_main_chain_context.py` | `-k "not test_goal_continuation_keeps_the_published_catalog_and_selected_refs"` | **24 passed, 2 skipped, 4 deselected, 0 failed**（被排除项在当前 `dev` 上因 `start_goal` 改设 `goal_plan_pending=True, status='ready'` 存在既有失败） |
| `packages/capstone-agent/tests/test_delegated_runtime.py` | 非沙箱运行（覆盖本地路径校验与 127.0.0.1 HTTP 用例） | **88 passed, 0 failed** |

本轮在干净基线与补丁工作区分别复跑 Goal 续跑用例。两处的 automatic-memory、resume-memory 均在同一行失败（第 420 行），两个 PostgreSQL 参数均跳过。该项可以记为内存后端已复现的基线失败；PostgreSQL 结果待验。

#### 第 1 批完成时执行的其余未再修改包验证（第 2 批未改动下列目录）

| 验证范围 | 执行条件 | 观测结果 |
| --- | --- | --- |
| `packages/capability-agent-kernel/tests` | 非沙箱运行 | **691 passed, 0 failed** |
| `pypsa-model-authority` + 3 个 PyPSA Domain Packs | 沙箱内运行 | **56 passed + 1 passed + 5 passed, 0 failed** |
| `packages/capstone-agent/tests/fixtures/tool-composition.test.mjs` | `node --test` | **54 passed, 0 failed** |
| `test_general_pi_executor.py` + `test_general_pi_server.py` | 非沙箱完整运行 | **238 passed, 32 skipped, 0 failed** |
| `packages/capstone-app` TypeScript 类型检查 | `npm run check --prefix packages/capstone-app` | **0 errors** |
| `Makefile` 与部署模板检查 | `bash tools/test_makefile_application.sh`；`pytest tools/tests/test_dev_trial_deployment.py` | `test_makefile_application.sh` **通过**；`test_dev_trial_deployment.py` **19 passed, 3 failed**（3 项失败均因沙箱内无 Docker 守护进程导致 `docker compose config` 退出码 125，Caddyfile 检查已通过） |
| Pyright | `uv run --offline --project packages/pandapower-application pyright` | 全局存在 144 项既有类型错误，第 1 批修改行 **0 新增错误** |

---

## 三、待修复项清单

### 1. P0（高危安全边界与强契约缺口）

1. **开放 Thread 的管理路由授权范围与公开演示凭证**
   - **位置**：`packages/capstone-agent/src/capstone_agent/host_api.py:185-195`、`compose.yaml:17-23`、`deploy/railway/demo.variables.example:14-15`。
   - **问题**：当 `thread_open_access=True` 时，调用者省略 `Authorization` 头会导致 `demo_authorized=False` 与 `request.state.public_demo=False`，从而绕过 Public Demo 约束，并开放 `network-policy`、`managed-resources`、`workspace/gateways`、`control` 与 `/debug/*` 等管理面接口；Railway 示例变量模板也未显式设置 `CAPSTONE_DEBUG_COMMANDS=0`。
   - 正式 Sessions 入口复核（dev `a99e85c5`）：`test_public_demo_api.py` 在开放 Thread 开、关两种配置下均通过。匿名 Sessions 创建返回 401；演示凭证仅能创建已登记的 scripted case，指定 Provider、模型或未登记案例均返回 403。演示凭证访问操作员私有 Session 的结果、报告、证据及写入入口返回 404。此项排除了通过该 Sessions 入口取得 Provider 的原评审推断。管理路由的授权范围仍须逐项核查。
   - Railway 模板分别声明 `cloud-development` 和 `user-trial`。按 `debug_commands_enabled` 实现，试用阶段即使省略 debug 开关也会禁用调试命令；云开发阶段默认启用。模板配置不能证明线上实际环境变量。
   - PR #530 合入 dev `f63f1e49`。托管开放工作台可读取执行器生效的外网策略，修改全局策略需已有操作员凭证。本机手动开关保留。无权修改的客户端在 App 中看到只读状态。独立 PostgreSQL 下 192 项访问边界测试通过，App 定向测试及 TypeScript 检查通过。macOS 门禁通过。
   - local-dev 从 `f63f1e49` 重建。安装镜像内用合成执行器核对本机、云研发及用户试用配置，托管匿名写入返回 403，操作员写入通过。实际本地入口只读回执显示外网关闭、策略生效、允许本机手动修改。回执见 `runs/review-remediation-20261130/pr530-installed-policy.json` 与同目录 `pr530-live-policy.json`。本项未对托管部署执行验证。
2. **跨工作区 IDOR 与 4 类全局共享状态**
   - PR #532 合入 dev `e170a7dc`。托管匿名会话可选择已登记网关，选择仅进入当前 Thread 的绑定。全局网关管理操作要求操作员凭证，本机共享默认值行为保留。独立 PostgreSQL 上 225 项相关检查通过，macOS 访问边界门禁通过。工作区成员关系与全局读取范围仍待核实。
   - local-dev 从 e170a7dc 重建就绪。安装镜像用合成注册表核对三个阶段配置。本机保留共享默认值行为，两种托管配置的匿名全局写入均返回 403，操作员写入均通过。回执见 `runs/review-remediation-20261130/pr532-installed-gateway.json`。远端阶段尚未执行本项验证。
   - PR #534 合入 dev `6c9e2bfb`。托管部署级电网数据入口要求操作员凭证，工作台仍通过当前 Thread 的网关绑定读取。本机授权行为保留。访问门禁本地 79 项通过、2 项跳过，macOS 门禁通过。
   - local-dev 从 `6c9e2bfb` 重建就绪。API 与三类 Worker 共用镜像 `6c655aa3178b`。安装镜像使用合成数据源验证三个阶段配置，托管匿名部署级读取返回 403，操作员与 Thread 绑定读取通过。远端尚未执行本项验证。回执见 `runs/review-remediation-20261130/pr534-installed-grid-source.json`。
   - **位置**：`packages/capstone-agent/src/capstone_agent/host_api.py:198`、`workspace_scope.py:20-28`、`gateway_connections_http.py:151-165,221`、`network_policy_http.py:24-45`、`grid_source_http.py:90-132`、`ledger.py:71-97`。
   - **问题**：服务端直接信任客户端请求头 `Capstone-Workspace`，Thread 子路由会按请求头指定的工作区校验对象归属；本层未见工作区与已认证主体的成员关系校验。实际跨租户影响还取决于部署入口对工作区的绑定，以及各资源路由的二次校验，应逐项核实；即便前置代理锁定该请求头，网关管理及 `network-policy` 的全局读取范围、遗留 `sessions` 表（无 `workspace_name` 列）仍是进程/全局共享状态。
3. **Native Pi 剩余沙箱与宿主机防线**
   - **位置**：`packages/capstone-agent/src/capstone_agent/resources/tool-composition-worker.mjs:109-127`、`packages/capstone-agent/src/capstone_agent/general_pi_server.py:2621-2622`。
   - **问题**：`tool-composition-worker.mjs` 在 fork 出的 Node 子进程中执行 `new AsyncFunction(...)`（未使用 `--permission` 或隔离 VM 上下文）；原评审认为禁用 `bash` 时仍会暴露 `tools.python`；PR #342 已将匿名就绪响应限制为状态，身份和能力详情需控制令牌；部署文档与容器运行需显式保证 `/proc` 挂载 `hidepid=2`。
   - dev `53eb9c10` 复核：正式 SDK 在注册 `agent_tools_execute` 前检查组合策略、网关、组合工具授权以及 `bash` 和 `write` 两项授权。已有应用入口用例实际执行获准的组合请求，再移除 `bash`，确认组合工具从工具列表消失。worker 由宿主 fork，模型程序在子进程内运行。该测试使用模拟网关，验证范围是工具注册；子进程实际操作系统权限、宿主隔离与部署配置仍待核查。核查入口为 `tests/fixtures/data-gateway-research.test.mjs` 中的 `registered composition reaches actual application wrapper`。
   - local-dev 运行配置核对（源码 `e0a7aefe`）：Native Pi 容器为非 privileged，根文件系统只读，使用容器默认 PID 命名空间。Compose 先丢弃全部 capabilities，再向宿主服务添加 CHOWN、DAC_OVERRIDE、KILL、NET_ADMIN、SETGID 和 SETUID。容器内诊断进程显示 `NoNewPrivs=1`、`Seccomp=2`。读取挂载选项得到 `/proc rw,nosuid,nodev,noexec,relatime`，未设置 `hidepid=2`。另在同一镜像通过正式启动函数 `GeneralPiProcess.run` 启动只读自身状态的诊断程序，使用一次性任务 UID。实测四个 UID/GID 字段均为指定任务身份，补充组为空，有效 capabilities 为零，NoNewPrivs 与 seccomp 过滤均生效。证据见 `runs/review-remediation-20261130/post471-native-child-status.json`。该探针未运行完整模型任务；云端配置与进程可见性仍待核验。
   - 云研发公开 API 的 `/health/ready` 经进程级代理返回 HTTP 200 和 `ready`。直连在 12 秒内无响应，Railway 控制面返回未授权。本次只确认公开就绪，部署源码、Worker 镜像与 Native Pi 运行权限仍未验证。本机回执为 `runs/review-remediation-20261130/cloud-dev-public-readiness.txt`。
4. **证据链与持久化强契约剩余缺口**
   - **位置**：`packages/pandapower-application/src/pandapower_application/analysis_runner.py:228-269`、`packages/capability-agent-kernel/src/capability_agent/application/turns.py:306-316,512-529`、`packages/capability-agent-kernel/src/capability_agent/application/runner.py:1456-1470`、`packages/pandapower-application/src/pandapower_application/analysis_turns.py:211-270`、`packages/pandapower-application/src/pandapower_application/trajectory/service.py:36-52`、`packages/grid-simulator/src/grid_simulator/evidence.py:14-15`、`packages/pandapower-application/src/pandapower_application/domain_tools.py:15-29`。
   - **问题**：
     - Kernel 复核（dev `18175e45`）：`test_turns.py` 与 `test_failure_isolation.py` 共 59 项通过。缺少必需证据会拒绝提交；答案或上下文写入失败会回滚；必需完成事件写入失败会返回失败。答案已提交后，轨迹观察器失败会保留正式答案并记录诊断；报告发布失败有独立的不可用状态。将这些路径统一改为致命错误会破坏已验证契约。pandapower 专用的 `analysis_turns.py` 审计诊断及其调用方仍需逐项核对。
     - pandapower 专用路径复核：`analysis_turns.py` 在写正式答案之前执行 `validate_submission`，拒绝未获准或无法验证的声明引用。提交后的审计保留诊断；回调也可以报告证据与结果关联不一致。该诊断与写入失败的触发条件不同。`tests/analysis/test_turns.py` 共 14 项通过，覆盖写入失败、引用拒绝和审计诊断保存。PR #428 在 dev `89a10b3f` 合入正文引用校验。已通过实际提交入口复现未声明的结果引用和证据引用被发布。修复后这两类草稿保留供诊断，正式答案不发布。应用与 Domain Pack 共 40 项测试通过，专项 macOS CI 通过。
     - `trajectory/service.py` 的历史回放原先按文件名匹配摘要。PR #339 按 v0.2 写入端校验实际载荷，并刷新投影缓存版本。覆盖轨迹 API 的本地测试共 330 项通过。
     - PR #538 合入 dev `21a34d86`。文件同步或原子替换失败时，原子写入保留旧证据，尽可能清理临时文件并返回原错误。故障注入与产物导入在本机共 39 项通过，macOS 证据专项通过。
     - local-dev 从 `21a34d86` 重建，API 和三类 Worker 同镜像 `206f70e6a05e`，健康检查通过。安装镜像的隔离探针注入同步及替换失败，验证原错误、旧证据和临时文件清理，随后重试成功。重建后全国 Goal 报告和 Mission 的 51 份产物均通过发布摘要校验。回执见 `runs/review-remediation-20261130/dev-21a34d86-installed-evidence.json` 和同目录的 `dev-21a34d86-workflow-readback.json`。
     - 网络事实证据复核（dev `b967bee5`）：`operations._persist_network_fact` 对紧凑 JSON 的 UTF-8 字节计算 SHA-256 并保存；`evidence.get` 读取保存的文本、核验摘要，再解析 JSON。使用相同字段的不同键序实测得到不同摘要。保留当前写入格式，以便同一输入继续生成原有引用。若将来要求按字段语义去重，需另行设计版本与历史读取兼容。该结论限于网络事实证据。运行 `packages/grid-simulator/tests/test_network_evidence.py`，3 项通过，覆盖写后读取、写入失败与未知引用。
     - pandapower 工作目录复核（dev `4cecbd24`）：Application 按已校验的模型绑定或宿主冻结的 Work 标识选择 Authority 目录，保证跨尝试读取既有产物；无管理绑定时使用任务标识。Domain Pack 在每个任务的 SQLite 账本中按工作目录保存已获准的引用。3 项定向测试通过：同模型任务复用目录、同一 Work 跨尝试复用目录、服务重启后原任务可读取结果且其他任务的未授权引用被拒绝。最后一项使用测试执行器，仅覆盖语义工具入口。独立进程的文件访问权限仍待核实。若调整物理隔离，验收须同时覆盖已授权引用的跨尝试读取与历史产物回放。

---

### 2. P1（性能瓶颈、GB 级企业资源、Prompt 注入、前端 Bug 与层边界）

1. **PostgreSQL 与 `capstone-control` 剩余性能与并发问题**
   - PR #338 已将 `finish_attempt` 的 Mission 队列归属读取移至结算锁之前。其他持锁读取仍须按调用点核查。
   - PR #499 已合入 dev（`005e8b24`）。正常 SSE 轮询只读取协议版本和游标，追平后跳过事件页查询，压缩后仍可返回重同步快照。64 项 PostgreSQL Thread 测试通过。同库交替运行新旧方法各 300 次，空闲轮询中位耗时从 0.132 ms 降至 0.070 ms。local-dev 的 4 路并发有限请求和单连接 follow 推送通过。证据见本机 `runs/review-remediation-20261130/pr499-idle-bench.json`、`pr499-live-sse.json` 和 `pr499-live-sse-follow.json`。云端负载仍需实测。
   - PR #501 已合入 dev（`41135249`）。PostgreSQL 测试确认首次记录心跳延迟后，随后三次快照读取保留 Thread 和 Attempt 行版本及事件序号，原执行者仍可结算。标题回填测试确认锁竞争时读取可返回，首次回填后再次读取保留行版本。local-dev 另对标题已确认的真实会话连续读取 40 次，行版本和事件序号均保持。证据见 `runs/review-remediation-20261130/pr499-settled-snapshot-writes.json`。
   - PR #447 使已同步的模型工作区可以在写事务持有 Thread 行锁时读取，迁移和修复仍加锁重读。PR #448 使会话列表直接读取用户标题和最近命名事件已确认的自动标题，其他记录仍可触发逐行回填。两个改动已合入 dev，联合数据库检查 243 项通过。`ControlService.delegation_request()` 的任务、交付要求和依赖产物均从同一次聚合读取构造，此项已核销。
   - PR #471（dev `e0a7aefe`）已将幂等回执从活跃聚合迁至独立表，保留原回执的精确重放。迁移及真实 Mission 重放证据见下文。独立表保存历史完整回执，其长期存储成本仍待测量。
   - 在 local-dev `26810f79` 的只读事务中，独立表含 62 条回执，JSON 文本共 1,390,826 字节，表、索引和 TOAST 共占 737,280 字节。67 个聚合中仍有 63 个保存非空旧回执映射，共 600 条、7,774,790 字节回执文本。现行事务在该聚合下次写入时迁移旧映射。此抽样仅含本地单时点统计，长期增长和托管容量仍待验证。汇总回执在本机 `runs/review-remediation-20261130/control-operation-storage-*.txt`。
   - 同一数据库只读对照包含 12 条活跃聚合。去除旧回执后，JSON 文本从 566,169 字节降至 136,486 字节。两种查询各交替执行 120 次，测量包含查询、取回及客户端解码。中位数从 11.911 ms 降至 9.741 ms，P95 从 12.910 ms 降至 10.437 ms。其余字段逐项一致。样本见本机 `runs/review-remediation-20261130/control-operation-storage-read-latency.json`。
   - PR #559 合入 dev `f7277497`，macOS Control 专项通过。该变更将旧回执从 PostgreSQL 单条和列表读结果中剔除。临时 PostgreSQL 上 123 项 Control 测试通过，其中特别核对读操作保留存储原样，后续写事务仍能迁移并精确重放。local-dev 从该提交重建，API 和三类 Worker 共用镜像 `b82a07dadd15`。同一探针验证单条与列表读取剔除旧回执，数据库聚合保持原样。回执为本机 `runs/review-remediation-20261130/pr559-installed-control-projection.json`。
   - PR #507 合入 dev `14f5c278`。活跃队列使用固定状态谓词和部分索引。152 项定向检查和 macOS 门禁通过，覆盖分页、工作区及 Mission 筛选。在临时 PostgreSQL 14 中，含 20,000 个已结算 Goal 和 128 个活跃 Goal 的样本里，通用预备语句直接从新索引读取 128 个活跃 Goal。原查询过滤了 20,000 条记录。样本计划见本机 `runs/review-remediation-20261130/dev-6b60b230-control-active-prepared.log` 与 `runs/review-remediation-20261130/control-active-list-implementation-plan.log`。
2. **GB 级企业资源剩余三道坎**
   - PR #516 合入 dev `970ccb60`。App 通过延迟完成请求登记持久操作，Native worker 独立执行分块校验，资源只有在发布事务通过后才可使用。并发登记复用操作，租约过期可接管，旧领取者不可发布。旧客户端的同步接口保留原回执。本机 41 项后端资源和 92 项 App 检查通过，macOS 门禁通过。正式报告仍使用 `ObjectStore.put_file` 流式写入。
   - local-dev 从 `970ccb60` 重建，实际上传 1,077,936,128 字节，重连确认前 128 个分块，总计 257 块。完成请求约 6.3 毫秒返回排队回执，约 4.0 秒后发布。用协议版本 2 完整回读约 2.46 秒，SHA-256 一致，草稿已清理。约 2.26 MiB 是客户端回读探针的 Python 峰值分配。验证记录见 `runs/review-remediation-20261130/pr516-deferred-gib.json`。
   - 在从 `6c9e2bfb` 重建的 local-dev 上，以 `a378368b` 工作树发起真实任务。1 GiB 合成文件经公开 HTTP 上传 256 块，重连确认前 128 块，后台校验发布。Native Worker 经 `agent_resource_open` 打开版本化资源，由任务进程完整读取 1,073,741,824 字节。执行副本权限为 0440，任务进程无写权限，完整 SHA-256 与发布记录一致。任务为 completed，核验报告可下载。回执和工具记录见 `runs/review-remediation-20261130/dev-a378368b-gib-worker.json` 及同目录的 `dev-a378368b-gib-worker-records.json`。
   - PR #514 已合入 dev `4e97b5af`。Native 增量发布、终态发布和 worker 退出恢复走临时文件上传，分块复验已保存对象并提取文本前缀。普通下载及既有字节接口仍可按其原契约读取。候选代码经本机 MinIO 发布和复读 64 MiB 合成文件，完整摘要及 128 KiB 前缀摘要一致。本机定向门禁通过 864 项 Python 和 224 项 App 检查，macOS 门禁通过。证据在 `runs/review-remediation-20261130/pr514-minio-candidate.json`。
   - 合入后 local-dev 规范重建，API 与三类 worker 使用同一镜像 `a130960f82e7`。安装后的正式代码再次通过 64 MiB MinIO 发布和复读。真实会话 `thr_284248e469d95d236779` 完成 Native 指令，下载的 52 字节合成 Markdown 与预期逐字节一致，文件和前缀摘要均为 `4768ceba72c38176a16584b0ab8e36983e09383f4fe3adbf6a90507ae7c203b8`。本机回执见 `runs/review-remediation-20261130/pr514-live-publication/verified.json`。
   - PR #454、#456 至 #460 已改为按任务加锁拼装，并按服务端回执的分块尺寸续传。当前三倍磁盘预留对应可恢复的分块、拼装文件和执行副本，峰值实测与清理结果见下文。
   - PR #518 和 #520 已将新接纳的上传材料与非空历史选取迁至版本化资源引用。旧执行快照仍可重放。产物解析接口继续为旧客户端提供 JSON Base64 响应，App 预览请求使用二进制响应。兼容接口与新指令快照使用不同契约。
3. **Prompt 注入边界薄弱**
   - 历史产品上下文已在 PR #476 合入 dev（`34e53280`）。`thread_products.render_product_context` 每次渲染生成 128 位随机标记，包围来源元数据、正文及不可用提示。临时 PostgreSQL 上 27 项产品测试通过。在 local-dev 的 API 镜像中连续渲染两次，起止标记各自配对，两次标记不同。MCP 指引和网关结果另行核查。
   - 网关服务指引及 Provider 声明已由 PR #478 合入 dev（`aa97d23a`）。两类正文各有独立的配对标记。固定版本 Pi SDK 的最终系统提示词测试覆盖已准入声明的边界和未授权声明的过滤。
   - 网关查询结果已由 PR #479 合入 dev（`6f72a762`）。模型请求为直接网关工具的结果正文添加配对标记，原始结果保留在宿主回执和引用读取路径。89 项本地测试通过，覆盖上下文预算、SDK 事件与原文回读。local-dev 从该提交重建，API 与 worker 镜像为 `ba64c320d6f4`。
4. **运行时高频开销与静默逻辑缺陷**
   - PR #355 已把 `acquire_async` 的轮询改为可唤醒等待。现行异步路径在队列锁外调用回执观察者，锁内仅登记等候者、分配或释放租约。
   - PR #358 合入 dev `edd8aaff`。同一中继的活动租约共享一个监视线程，按最早到期时间等待，授权轮换会唤醒监视线程。
   - Native Pi 存储在实例锁内遍历整个收据目录计算占用。dev `8eb91f0b` 上，在临时目录反复覆盖同一份 2 字节观测记录，每组 7 次。预置文件数为 0、1,000、4,000 时，中位写入耗时分别为 0.545、6.128、30.000 毫秒。PR #401（dev `7d892ee7`）复用未变化的不可变目录计数，目录变化时重新统计。4,000 个文件的首笔写入为 12.378 毫秒，7 次中位数为 0.363 毫秒。55 项定向测试通过。修复样本见同目录 `storage-scan-sealed.json`。基线样本见本机 `runs/review-remediation-20261130/storage-scan-baseline.json`。
   - Provider 请求体超时已修复（PR #356，dev `9169ea9f`）。请求体读取使用 Native 服务配置的超时，读取结束后才切换到短超时。定向测试在上传两段内容间停顿 400 毫秒，随后核对完整流式响应。macOS 检查通过。
   - Worker 槽位异常已由 `593bc574` 记录类型，并在同批完成后统一退避。dev `8eb91f0b` 复跑 `test_thread_worker_capacity.py` 共 10 项通过，覆盖并行执行、空闲等待、锁竞争后的重试及异常类型可见性。PR #503 已合入 dev（`a28878cf`）。在临时 PostgreSQL 的空队列中，2、8、16 槽位各测 20 次，均从逐槽位领取降为一次待处理查询和零次领取。16 槽位的扫描中位耗时从 3.703 ms 降至 0.062 ms。local-dev 的两个槽位各领取一条独立真实模型指令，执行重叠约 2.1 秒，均完成。回执见 `runs/review-remediation-20261130/pr503-empty-compare.json` 与 `pr503-live-concurrent.json`。云端并发仍待实测。
   - Thread worker 准备失败路径已复核至 dev `f003cad0`。调用方传入错误码及原异常，`_preparation_failure` 统一构造并提交包含回答、阶段及错误来源的终态记录。原评审所指的未使用局部 payload 已移除。
   - Native worker 的策略文件并发覆盖项已由 PR #345 修复。dev `331ce048` 上复跑 `test_native_session_profile.py` 共 19 项通过。其中 4 个线程交错发布两种策略 16 次，最终得到两个按摘要命名的文件，各次返回路径的内容均与请求一致，目录内无临时文件。
   - PR #400 已合入 dev `331ce048`。复制产物时，临时文件与预留空间原会重复计入配额。回归验证复制 2 MiB 文件期间恰好用满额度的观测写入成功，再增加 1 字节即拒绝。目录扫描的测量见本节 PR #401。
   - Kernel 的 `_safe_failure()` 已在 `e8e94921` 删除重复分支。dev `f003cad0` 保留单一返回路径，公开错误使用异常类型和固定说明。
5. **限流、配额、弱令牌与有副作用 GET**
   - 缺少按 IP/工作区限流、Thread 数量上限与 Provider 费用上限（`general_pi_executor.py:124` 硬编码 `cost_status='unknown'`）。
   - `packages/capstone-agent/src/capstone_agent/hosting.py:94` 允许最短 8 字符 `operator_token`，配合公开 `GET /api/v1/demo-credential` 返回的 `HMAC-SHA256(operator_token, "capstone-public-demo-v1")` 存在离线爆破风险。
   - PR #526 合入 dev `b4cef947`。`GET /api/v1/thread-access` 保留数据库就绪、访问模式和容量信息。工作台准备改用 `POST /api/v1/workbench-preparation`，保留组件就绪流和有界冷启动重试。独立的三个回环 worker 端点确认 GET 不唤醒，POST 各唤醒一次。macOS 本地开发入口门禁通过，耗时 2 分 28 秒。
   - local-dev 从 `b4cef947` 重建。访问配置返回 `open`。准备接口 GET 返回 405，POST 返回十帧，API、数据库、Native、pandapower、PyPSA 与工作台均就绪。回执见 `runs/review-remediation-20261130/pr526-live-workbench.json`。重建后，全国 Goal 缺口报告和 Mission 三份交付文件的摘要均与重建前一致，Mission 保持 `delivered`、修订 21。回执见同目录 `pr526-postmerge-product-readback.json`。
   - PR #528 合入 dev `046c8472`。调试源码状态的 GET 仅读已缓存的网关发布记录，冷缓存不建立连接或改变网关状态。POST 才刷新契约并按已绑定的版本同步缺失归档。冷、热缓存和私有执行器 HTTP 转发通过；本机 460 项后端、32 项 App 测试及两种类型检查通过，32 项按条件跳过。macOS 调试门禁通过。
   - local-dev 从 `046c8472` 重建。两次 GET 返回同一个已绑定且已入库的版本，归档清单保持一致。POST 复核同一版本，没有新增归档。部署探针覆盖已缓存状态，缺失归档同步由回归测试覆盖。回执见 `runs/review-remediation-20261130/pr528-live-debug-source.json`。
   - PR #522 合入 dev `346800ef`。调试证据 POST 创建快照，GET 只读指定或最新已保存快照。独立 PostgreSQL 中，无快照时 GET 返回 404，POST 后仅一条记录，两种 GET 均保留其行版本。671 项本机 Python 测试、60 项 App 测试和 App 类型检查通过，68 项按条件跳过。macOS 定向门禁通过。本机验证见 `runs/review-remediation-20261130/pr522-postgres-http.json`。
   - local-dev 从 `346800ef` 重建。对已完成的合成 Goal 创建调查，通过实际 HTTP 验证 GET 在没有快照时返回 404，POST 保存一个版本，最新与指定版本 GET 均返回相同证据。独立复算摘要一致。回执见 `runs/review-remediation-20261130/pr522-live-export.json`。
6. **前端 `capstone-app` 运行时缺陷**
   - PR #344 合入 dev `36efd49d`。标签页可见性变化保留 Thread 投影存储。组件卸载或更换存储时执行清理。
   - `packages/capstone-app/src/ThreadLiveEntry.tsx:164`：原切换遮罩及其布局读取已由 PR #403（dev `487600fa`）移除。PR #404（dev `43836100`）让子入口首次连接复用父入口取得的访问模式，独立入口、恢复与重试重新查询服务端。10 项会话入口测试通过。PR #412（dev `db6d7dd9`）为 9 个窗口事件的发布与监听补充类型检查，44 项定向测试通过。
   - PR #343 合入 dev `3bcad17b`。Session 和 Thread 共用 `eventFrames` 解析多行及无空格数据字段。诊断重连等待接收取消信号。
   - PR #405（dev `286ec33a`）给 73 个带点击处理器的操作按钮显式设置 `type="button"`。类型检查与 12 个文件中的 222 项测试通过。
7. **架构层边界清理**
   - `capstone-agent` 中硬编码业务与网关前缀：`hosted_validation.py:26-60`、`catalog.py:13-66`、`artifacts.py:183-184`、`worker.py:42-43`、`resource_installation.py:61-217`、`professional_resources.py:23-34`、`gateway_model_artifact.py:156-236`、`data_gateway_mcp.py:214-802`（以及散落 8 个文件的 `data_gateway_` 前缀特判）。
   - PR #406（dev `c121b95c`）补全两个应用直接使用的 Authority 包依赖。PR #408（dev `8886b177`）统一 pandapower 与 PyPSA 的 hosted API 和 worker 配置目录解析，四个入口均通过显式 `CAPSTONE_REPO_ROOT` 检查，17 项定向测试通过。
   - PR #411（dev `17134a66`）由 PyPSA Authority 目录发布源摘要，hosted API 和目录导出均读取同一字段。21 个注册模型的修订引用一致，其中 15 个项目模型的摘要与既有规范序列化算法逐项复算一致。13 项定向测试通过。

---

### 3. P2 / P3（模块拆解、CI/Docker 加固与测试治理）

1. **超大 God 文件拆解与重复消除**
   - 后端：`thread_service.py`（6,471 行，抽离纯状态机消除 `PostgresThreadService` 2,811 行与 `InMemoryThreadService` 1,683 行已产生的 7 个方法漂移）、`general_pi_server.py`（3,370 行）、`runner.py`（2,363 行，12 个 `_Legacy*` 适配器与 28 参构造）、`host_api.py`（1,614 行，单闭包 1,558 行 `create_host_app`）；为 Kernel 增加标准子进程 Authority 基类降低 PyPSA 等 Domain Pack 70%+ 复制粘贴；清理 `IntentRuntimeFactory` 遗留路径。
   - 前端：`packages/capstone-app/src/`（410 文件平铺无子目录，含 1,950 行 `CapstoneAssistantThread.tsx`、1,351 行 `ThreadWorkAdapter.tsx`、1,257 行 `threadProjectionStore.ts`、941 行 `threadHttpTransport.ts`）；PR #413（dev `0e9ed195`）将旧案例页和会话视图拆成两个按需加载入口。生产清单确认两者均在首屏静态依赖之外，48 项路由与会话测试通过，浏览器复核旧案例页和离线会话页均可打开。PR #415（dev `070d10d2`）移除缺少 fflate 的 pnpm 锁文件，npm 离线全新安装及生产构建通过。
   - 冗余资产：PR #416（dev `63fa75d8`）从后端镜像排除 `packages/pi-grid-tools`，源码兼容测试继续使用该包。候选镜像中 npm 安装层从 340 MB 降至 171 MB；断网容器成功加载正式扩展。
   - 源码归属：在 dev `42b272ba` 的 Git 索引中，Agent 的 `model-request-capture.mjs`、`research-tools.mjs` 均为相对符号链接，指向 `pi-capability-tools/src/`。Agent 的打包清单显式纳入这两个资源，此处重复维护源码的问题已核销。
   - 本机 `packages/grid-agent` 占 373 MB，Git 跟踪文件数为零。版本库跟踪的演示模板位于 `tools/presentation-templates/state-grid.pptx`，首页图片位于 `packages/capstone-app/public/capstone-science-hero.png`。原清单中的 `docs/用户手册 (2).pdf` 未列入本次 dev 的 Git 索引。
2. **容器、CI 与静态规范加固**
   - PR #480 已为托管与试用 App 加入 CSP 的 base-uri、object-src 和 frame-ancestors 限制，两个配置均在 Caddy 容器验证健康及静态响应。PR #481 锁定托管 App 两阶段镜像摘要，并随独立源码导出选定版本的容量配置。实际镜像中 Caddy 以 UID 65534 提供首页与健康接口。Native Pi 与后端镜像的权限及瘦身需按各自职责继续核查；Cloud Run 部署示例另行复核。
   - PR #562 合入 dev `f16e3ca0`，macOS 打包门禁通过。候选镜像复用构建缓存挂载，托管资源安装层从 2.05 GB 降至 1.08 GB。断网候选容器验证 6 个固定 PyPSA 资产和 10 个 MCP 工具摘要，样例潮流收敛。
   - local-dev 从 `f16e3ca0` 规范重建。API 和三类 Worker 健康，共用镜像 `16aa96fe7ccd`。镜像由 8,658,790,826 字节降至 7,690,210,666 字节，均为 63 层。安装探针验证托管资源摘要和下载缓存未进入镜像，并回读已交付 Mission。回执位于 `runs/review-remediation-20261130/` 的 `pr562-local-source.txt`、`pr562-installed-resource-cache.txt` 和 `pr562-mission-final-readback.json`。本次部署来源由构建记录确认，镜像内源码标记仍为 `development`。
   - PR #439 合入 dev `098e5177`。`.github/workflows/verify.yml` 中六处 Action 均使用完整提交 SHA，两个检出步骤均关闭 Git 凭据持久化。136 项范围测试与 22 项验证目标测试通过。评审提出的验证路由声明式配置仍待核查。
   - PR #561 合入 dev `312b6c01`，macOS 治理门禁通过。该变更将手动只读 Issue 工作流的两个 Action 固定到已在开发验证中使用的提交。新增回归先在旧配置上失败，再以相同治理门禁在本机通过 295 项，3 项按条件跳过。
   - PR #506 合入 dev `5fcee94c`。独立的 `make check-types-validation` 从 29 项错误降至零。新增定向 macOS 门禁，覆盖 M11 矩阵、真实 pandapower 与 PyPSA Authority 场景和治理检查。本机两项 M5 生命周期回归通过。其他 Python 类型问题和 Ruff、Biome/ESLint 治理仍待核查。
   - PR #509 和 #510 已合入。Harness 执行、规则决策及 pandapower 结果契约的定向类型检查通过。dev `40022925` 的 Python 主配置还报告 30 项错误，较 `5fcee94c` 减少 7 项。独立 PostgreSQL 中 Goal、Mission 和 Harness 交叉回归通过 368 项，3 项按条件跳过。本机记录见 `runs/review-remediation-20261130/dev-40022925-python-types.log` 和 `runs/review-remediation-20261130/dev-40022925-goal-mission-harness.log`。
   - PR #511 合入 dev `6d0483c8`。对象存储读取契约返回字节迭代器，GCS 适配层遇到非字节读取会关闭流并报错。另对发布重试核验返回字节的前缀摘要。140 项本地 Python 测试及 macOS 定向门禁通过。合入后主 Python 配置报告 29 项错误。local-dev 重建通过，API 与三类 worker 的镜像均为 `f0edc1047b93`。
   - PR #524 合入 dev `23042f1b`。macOS 上主 Python 配置和验证工具配置均报告零错误。Debug 受控响应的类型检查、不可用证据处理和 Linux PID 身份核对通过 303 项定向检查，1 项因未配置数据库跳过。随后在独立 PostgreSQL 中复跑 Debug 与 Native 核心模块，129 项通过，无跳过。macOS 定向门禁通过，耗时 3 分 31 秒。
   - local-dev 从 `23042f1b` 重建，API 与三个 worker 的镜像均为 `74640bbf5a42`。Linux 容器中的合成子进程在身份不匹配时保持运行，身份匹配时按预期退出。实际 HTTP 复验调试快照保存、最新及指定版本回读，独立复算摘要一致。本机回执为 `runs/review-remediation-20261130/pr524-live-pidfd.json` 和 `runs/review-remediation-20261130/dev-23042f1b-live-export.json`。
3. **测试质量与既有基线债**
   - Goal 续行保留目录与所选引用的回归项已核销。提交 `f11003e1` 更新用例以经过初始规划和步骤复核。在 dev `0a5a6965` 使用内存和独立 PostgreSQL 16 复跑 `test_goal_continuation_keeps_the_published_catalog_and_selected_refs`，四种组合全部通过。
   - dev `429fa121` 使用独立 PostgreSQL 16 运行完整 `test_thread_postgres.py`，64 项通过，耗时 8.70 秒，覆盖并发认领与结束执行的锁序用例。记录见 `runs/review-remediation-20261130/thread-postgres-429fa121.log`。
   - dev `7ec09c66` 在独立 PostgreSQL 16 上运行另外九个直接引用测试数据库地址的模块，125 项通过，耗时 14.99 秒。资源读取重建用例的内存参数按设计跳过，PostgreSQL 参数通过。记录见 `runs/review-remediation-20261130/postgres-consumers-7ec09c66.log`。另在 macOS 主机打开 `CAPSTONE_GENERAL_NATIVE_TESTS=1` 运行完整 `test_general_pi_native.py`，Docker 使用已部署的 Linux Pi 镜像摘要 `f41b1bc8b1c1`，22 项通过（19.06 秒）。记录见 `runs/review-remediation-20261130/native-pi-7ec09c66.log`。
   - 清理 48 个依赖固定 `sleep`/`setTimeout` 的测试文件（改为 `threading.Event` / `vi.useFakeTimers()`），并为主应用 `capstone-app` 补充 Playwright E2E 与 `@axe-core` 测试。

---

### Goal/Mission 操作回执与历史事件

PR #468–#471 已合入 dev。事件分页从 PostgreSQL 取当前事件序号；重复创建和命令保留原聚合行版本。按来源 Thread 查询使用工作区、来源和 Goal ID 索引。20,000 行样本中，过滤的无关行从 19,999 降至零。

操作回执按工作区、Goal 和操作 ID 单独存储。独立 PostgreSQL 下 Control、宿主及委派检查 151 项通过。local-dev 在 `e0a7aefe` 升级后重放真实 Mission 的原恢复命令，返回 revision 11 的原回执，SHA-256 与升级前一致。8 份回执已迁移；重放前后 Mission 均为 delivered，revision 和事件序号均为 21。证据位于 `runs/review-remediation-20261130/pr449-live/post471-replay.json`。回退及再次升级步骤见[运行手册](../RUNBOOK.md#roll-back-the-postgresql-control-receipt-format)。

### Native 暂存评审复核（dev `306e820b`）

PR #454、#456–#460 已合入。客户端按服务端回执分块，并在读取源文件前校验已接收的编号。服务端持久保存分块大小，重启时可恢复旧版上传。独立任务可在其他任务拼装文件时登记资源；容量预留与删除仍同步执行。重复提交单块无需遍历目录，完成后清理中断可重试。合并后的 dev 运行 `packages/capstone-agent/tests/test_native_resource_staging.py`，29 项通过。

三倍暂存容量预留仍存在。上传完成时的全文件同步校验、对象存储流式写入和执行目录的文件副本分别需要验证。在该提交上，macOS 本地进程将 1 GiB 合成文件按 256 块实际写入暂存区。分块写入 3.09 秒，完成拼装 1.19 秒。拼装期间采样的有效载荷文件长度合计最高 2 GiB，进程峰值 RSS 40.25 MiB。输出文件 SHA-256 回读一致，剩余分块为零。证据文件为 `runs/review-remediation-20261130/dev-306e820b-staging-gib.json`。此测量覆盖本地暂存层；在同一版本上，执行目录另生成 1 GiB 的只读副本，耗时 0.83 秒。local-dev 的 HTTP 上传实测使用独立 Thread，经 PostgreSQL 与对象存储提交 256 块耗时 13.04 秒，同步完成请求耗时 2.46 秒，HTTP 全量回读耗时 2.91 秒。源文件、发布回执和回读的 SHA-256 一致。两次测量分别保存在 `dev-306e820b-materialize-gib.json` 和 `dev-306e820b-http-published-gib.json`（同一证据目录）。并发负载与云环境延迟仍待实测。

**容量预留复核。** 在 dev `9c26205a` 上暂存 1 GiB 文件，发布 ready 后、首次删除分块时注入中断。通过正常资源引用请求取得只读执行副本并复算摘要。此时 256 个分块、拼装文件和执行副本各占 1 GiB，逻辑字节与文件系统报告的已分配字节合计均为 3,221,225,472。重试完成后分块清零，剩余两份文件共 2 GiB。该恢复路径支持保留当前三倍配额。本机回执为 `runs/review-remediation-20261130/pr484-cleanup-copy-overlap.json`。

在 `2ed0f20e` 上，两个任务各拼装 1 GiB，拼装时间重叠 1.58 秒，暂存目录采样到约 3.98 GiB 的有效载荷。local-dev 两个独立 Thread 各上传 256 块，同步完成请求分别耗时 2.55 秒、2.54 秒，全量回读摘要均一致。回执在同目录的 `pr484-parallel-gib.json`、`dev-pr484-http-concurrent-1.json`、`dev-pr484-http-concurrent-2.json`。此组时延只覆盖本地双任务样本。

### 历史成果读取与摘录

PR #487–#492 已合入 dev。引用标签只读取固定版本元数据，文件预览使用二进制响应，后续任务直接使用宿主校验后的字节。超限全文选取在读取前拒绝。已持久保存的指令成果和已发布任务交付物逐块验证全文 SHA-256 与 UTF-8，仅保留请求前缀。旧指令成果缺少持久副本时仍可走原恢复路径。local-dev 从 `a6ce845c` 重建后回读全国 Goal 报告和 Mission 三份交付物，摘要均与原回执一致。回执为 `runs/review-remediation-20261130/pr492-live-readback.json`。

PR #494 已合入 dev（`6579dd80`）。已索引段落和依赖按各自的字节区间读取，并按发布索引中的 SHA-256 校验。在 local-dev 的运行容器中，正式索引服务连接 PostgreSQL 与 S3 兼容存储，从 62,022 字节的全国 Goal 原报告取回并验证了 870 字节的段落。隔离 HTTP 探针验证了索引请求和分页，使用探针授权，覆盖范围为路由处理及持久存储。常驻服务的索引配置及正式鉴权、GCS 实测仍待验收。实测见 `runs/review-remediation-20261130/pr494-index-service-live.log` 和同目录的 `pr494-index-http-live.log`。

PR #496 与 #497 已合入 dev（`975039d8`、`a03a5344`）。新发布的 UTF-8 任务交付物和持久保存的原生指令成果记录有界前缀的字节数与 SHA-256。摘录读取该前缀并校验后再按请求裁切。旧回执继续使用全文流式校验。local-dev 使用 S3 兼容存储验证错误摘要拒绝、多字节字符边界及既有交付回读。真实模型的新会话发布了带摘要的成果，后续指令按固定引用请求 5 字节，工作副本包含完整的 3 字节字符「甲」。本机记录见 `runs/review-remediation-20261130/pr497-live-flow.json`、`pr497-live-prefix.log` 及 `pr496-live-prefix.log`。任务交付物的运行探针使用合成交付事件。GCS 已校验适配器参数和短读拒绝，云端实测仍需可用凭据。

### Thread 材料引用

PR #518 合入 dev `26c16e82`。新接纳的 Thread 上传材料保存不可变版本引用，已保存的旧版内嵌材料仍可读取。209 项本机定向检查通过，1 项按条件跳过。macOS 门禁通过，耗时 5 分 17 秒。

local-dev 从合并提交重建后，真实 Native 会话 `thr_3ab4b16095fd256c662f` 在同一 Work 续行时读取合成材料，交付文件的 59 字节和 SHA-256 与上传回执一致。产物接口返回同一 artifact ID 的运行中快照和完成记录，两条下载均校验通过。本机回执为 `runs/review-remediation-20261130/pr518-live-material/verified.json`。

PR #520 合入 dev `7507e47d`。显式选取的非空历史内容保存到 Thread 私有对象存储，新快照保留资源版本、摘要和选取来源。已接纳的段落和历史文件在原来源不可读后仍可回读。独立 PostgreSQL 本机门禁通过 349 项后端、69 项 App 检查及 App 类型检查，macOS 门禁通过。

local-dev 从该合并提交规范重建，API 与三类 worker 的镜像均为 `b46740a55d85`。新的真实 Goal `thr_c55b7146991ed8c6a0cd` 暂停后，操作员发独立指令，从另一 Work 显式选取合成 CSV。下载的副本和源文件逐字节一致。PostgreSQL 快照中内嵌材料数为 0，来源和资源清单的摘要匹配。回执见 `runs/review-remediation-20261130/pr520-live-goal/ledger.json`。

显式恢复后，原 Goal 在第三次派工后达到 `completed`。下载报告引用确认后的切片，两个合成测点 12 MW 和 30 MW 的均值为 21 MW。报告下载摘要与发布记录一致。终态和验收回执位于同一目录的 `settlement.json` 和 `verified.json`。

同一 #520 Goal 随后经显式恢复达到 `completed`。使用人工确认的合成切片计算平均功率 21 MW。local-dev 从 `f7277497` 重建后回读人工确认的 CSV 和最终报告，两份文件的字节数与 SHA-256 均与原交付一致。回执见本机 `runs/review-remediation-20261130/pr559-historical-product-goal-readback.json`。

### Mission 人工核对后完整交付

PR #483 和 #484 合入 dev 后，61 项资源测试通过。在 32 MiB 联合验证中，文件按八块写入，在发布就绪标记时中断，恢复后复用拼装文件，成功按原名 `.source.tmp` 交付只读副本。完整回读 SHA-256 一致。local-dev 从 `2ed0f20e` 重建后，全国 Goal 保持 completed，报告 62,022 字节逐字节一致。下述 Mission 保持 delivered（修订 21），三份交付物分别按原摘要回读通过。本机回执为 `runs/review-remediation-20261130/pr483-484-combined-readback.json` 和同目录的 `pr484-live-readback.json`。

local-dev 在 `93312d99` 上运行 Mission `goal_49ffb13cefe2d18d90d9aa4e9e3b7eca`。子 Goal 先保存默认统计说明，再暂停交还用户。暂停期间独立 Instruction 保存了人工切片。显式恢复后，子 Goal 沿用原 Thread 和 Work，按新增口径提交统计报告。四个合成测点为 16、缺失、24、32 MW，有效点均值为 24 MW，覆盖率为 75%。

组织者取得三个文件的交付引用，并实际回读文件。最终 revision 20 为 `delivered`，计划结论为 `satisfied`，七项标准均为 `met`。可在本地证据目录 `runs/review-remediation-20261130/pr449-live/` 核对 `organizer-readback-events.json` 和 `settlement.json`。此前部分交付的 Mission 各自保留原裁定。

### 当前 dev 的恢复与产物复核

在 dev `08108ace` 与临时 PostgreSQL 上复跑 Goal 和 Mission 的恢复及决策来源检查。68 项通过，3 项仅适用于 PostgreSQL 的情形在内存参数组合中跳过。全国 Goal 在 local-dev 仍为 completed，版本 52，核验版缺口报告的发布摘要一致。

实际 Mission `goal_30eaabe2e2b564de315e6ad55ad656d4` 保留两次暂停和显式恢复。第一次人工指令将下一次委派限定到张河湾 6 月 1 日全天，第二次确认保留缺失并限定结论。复核了暂停与恢复回执，以及后续子任务保留的两次决定。终态为 delivered，计划结论 satisfied，版本 103。三个子任务的 5、17 和 29 份产物均实际下载，大小和 SHA-256 与发布记录一致。回执见 `runs/review-remediation-20261130/dev-08108ace-two-handoff-mission-readback.json`。

### Goal 归档与恢复

PR #541 合入 dev `8fd70e15`。PostgreSQL 与内存实现均从 Goal 规划、复核和续行候选中排除归档 Thread。归档发生在候选扫描与提交之间时，待处理命令返回暂时拒绝，恢复后仍可接纳同一命令。两次故障注入分别复现了归档候选和拒绝回执占用命令标识。独立 PostgreSQL 和 CI 路由共 198 项通过，macOS Goal 门禁通过。local-dev 的只读统计未发现旧版保存的此类拒绝回执。

local-dev 从 `8fd70e15` 重建，API 与三类 Worker 同镜像 `7686d5a92808`。安装镜像使用独立 PostgreSQL 和离线模型配置验证归档候选排除、竞态拒绝和恢复后同一命令接纳。回执见 `runs/review-remediation-20261130/pr541-installed-archive.json`。

### Goal 续行候选删除竞态

PR #543 合入 dev `880955bc`。候选扫描后，如果 Thread 在快照读取或提交期间被删除，续行会跳过该候选，并继续处理同一批次的下一条。回归注入两种删除时序，确认后续有效候选获准。独立 PostgreSQL 与 Goal 直接调用方共 235 项通过，macOS Goal 门禁通过。

local-dev 从 `880955bc` 重建，API 与三类 Worker 同镜像 `d4ce4662e1b2`，均通过健康检查。安装镜像使用合成候选验证读取前和提交前删除 Thread，下一条候选仍获准。回执见 `runs/review-remediation-20261130/pr543-installed-candidate.json`。

### Goal 初始规划和步骤复核

PR #545 合入 dev `614f5722`。初始规划和步骤复核在读取快照或提交时遇到 Thread 已删除，会继续处理下一条候选。本机临时 PostgreSQL 定向测试 236 项通过，第三轮 macOS 门禁通过。local-dev 从该提交重建，安装镜像 `dc36ceb87467` 的隔离探针通过两个阶段和两个删除位置。回执见 `runs/review-remediation-20261130/pr545-installed-goal-plan-review.json`。

### Native 组合工具网关准入

PR #546 合入 dev `5ca3bd59`。组合工具按已发布网关目录及现有 `bash`、`write` 授权开放。回归测试核对未注册的同前缀工具不会触发准入。本机网关与 Native Server 定向测试 224 项通过、32 项按条件跳过，网关中继与委派测试 242 项通过。RPC 测试改用资源引用核对上传材料原始字节、只读权限、显式摘录及历史记录回读。内存和临时 PostgreSQL 两种后端均通过，更新后的 macOS 门禁通过。

local-dev 从 `5ca3bd59` 重建后，API 与三类 Worker 均就绪，共用镜像 `1d8455d00f01`。安装探针验证已注册工具、未注册同前缀工具和缺少 `bash` 授权三种情形。全国抽蓄 Goal 报告重新下载后摘要一致。Mission 在版本 103 保持 `delivered / satisfied`，三个子任务的 51 份产物重新下载后，大小和摘要均与发布记录一致。回执见 `runs/review-remediation-20261130/` 下的 `pr546-installed-composition.json`、`pr546-goal-report-readback.json` 和 `pr546-mission-readback.json`。

### 网关响应丢失诊断

PR #548 合入 dev `bb051c7b`。错误事件读取中继中与任务、调用标识和工具名匹配的诊断。候选通过 79 项网关定向检查及 233 项 Native Server 和委派运行测试。会话创建测试按 `POST /api/v1/threads` 核对请求次数。本机 App 共 1,797 项测试通过，macOS 会话运行时门禁通过。

local-dev 从 `bb051c7b` 重建就绪。API 和三类 Worker 共用镜像 `fe8c7068eda1`。安装探针确认匹配的调用取得诊断，同名工具的另一调用不带该诊断。结果见 `runs/review-remediation-20261130/pr548-installed-response-loss.json`。

### 网关事件准入与工作台基线

PR #550 合入 dev `8cdf9153`。Native Pi 生产事件时按当前任务的已登记网关目录识别调用，仍校验宿主回执。观测采集额度用完后，已核验调用仍可生成来源视图。macOS 数据源拓扑门禁通过，耗时 12 分 04 秒。委派和 HTTP 回放仍需独立验证来源校验。

local-dev 从 `6a3db10b` 重建并就绪，API 与三类 Worker 共用镜像 `68e5f70ff7f7`。安装镜像的合成探针确认，观测采集额度为零时，已登记的非前缀工具仍能生成来源视图。回执见本机 `runs/review-remediation-20261130/pr550-installed-gateway-event.json`。

较广的工作台门禁报出 17 项失败，在合入前 dev `5706f833` 逐项复现。PR #551 合入 dev `6a3db10b`，修正其中两项。意图持久化验证运行中持有者错过心跳后仍能提交，失去所有权后请求被拒绝。增量成果取消测试通过流式存储接口验证取消后不写入。macOS 执行恢复门禁通过，耗时 3 分 23 秒。其余 15 项来自旧研究桥。PR #558 合入 dev `7622ba86`。显式研究会话用固定 Pi SDK 按需读取原始文件，验证已提交研究修订进入后续模型请求，并核对续问和报告发布。本机临时 PostgreSQL 54 项通过，macOS 专项复验通过。

PR #556 合入 dev `26810f79`，macOS 网关事件专项检查通过。Native 宿主在确认网关回执后标记事件来源。HTTP 解析与委派投影可识别已登记但名称无旧前缀的工具，旧执行器事件仍按原格式读取。

local-dev 从 `26810f79` 重建后，API 与三类 Worker 均就绪，共用镜像 `f28a14553fa7`。安装镜像的合成探针验证，已登记工具生成的电气视图带有宿主来源标记，并通过 Native HTTP 事件解析。委派投影另由专项回归覆盖。回执见本机 `runs/review-remediation-20261130/pr556-installed-gateway-provenance.json`。

### 开放式 Mission 规划与重建恢复

张河湾抽蓄案例只提交业务目标和交付要求。组织者在 68.91 秒保存计划，在 77.38 秒通过派发准入。计划包含取数识别 Goal、单轮独立核验和报告 Goal，记录了三项任务的依赖和五项验收标准。组织者在保存计划前完成九次组合工具调用，子 Goal 也进行了对象、指标和覆盖探查。现有公开回执只支持比较调用类型，未证明参数相同。

重建后子 Goal 的已完成尝试保留，下一尝试在执行前报告 `mission_equipment_changed`。Mission 在修订 24 转为暂停。对照保存的执行绑定确认执行器版本变更，网关投影同时存在连接与会话字段差异。现有恢复入口检查期限和执行次数，再提交原绑定，没有在提交前告知设备摘要变化。恢复验收需验证组织者收到具体原因并可使用现行注册设备重新派发，原任务证据须可回读。

PR #553 合入 dev `55a77d07`，macOS 委派门禁通过，耗时 3 分 57 秒。子 Goal 恢复时刷新一次网关目录，使用同一份目录完成校验和入队。目录或执行器版本变化时，恢复交回组织者复核。独立 PostgreSQL 通过六项恢复场景；安装镜像的合成探针验证设备变化时无新尝试且重放回执一致。

local-dev 从 `55a77d07` 重建就绪，API 和三类 Worker 共用镜像 `ec73771e53bf`。张河湾 Mission 的真实恢复先触发子 Goal 配额限制。组织者复核后保存计划修订 6，实际启动新子 Goal。原九份产物保留并逐份通过摘要校验；新子 Goal 已发布三份通过摘要校验的文件。恢复阶段回执见本机 `runs/review-remediation-20261130/pr553-acceptance-summary.md` 与同目录的 Mission 回执。

后续回读确认张河湾 Mission 在修订 98 到达 `delivered`，采用第 6 版计划。三个替换后的阶段均完成验证，五项交付标准均达成。独立核验复查了网关目录和目标窗口。目录缺少 2026 年分区，目标窗口查询未取得有效样本，业务结论为数据不足，待核实。

最终交付包括 HTML、Markdown、JSON 和四张 CSV 表。七份文件的下载字节数与 SHA-256 均与发布回执一致。本机产物在 `runs/review-remediation-20261130/mission-open-planning-final/`，终态审计在同级的 `mission-open-planning-delivery-audit.json`。

## 四、下一会话接续指南

### 1. 建议的后续修复批次划分
- **第 3 批（P0 剩余收口）**：逐项核实开放 Thread、公开演示和工作区授权边界，复核 Native Pi 的隔离与工具授权。证据线按第三部分 P0 第 4 项记录的入口和测试范围接续，重点核实独立进程对工作目录的访问权限，以及尚未覆盖的证据类型和历史回放。PR #339 已合入轨迹回放载荷摘要校验，PR #428 已合入正式答案正文引用校验。对其余持久化或审计调用，先确认失败发生在正式提交之前还是之后，再按所属契约验证。
- **第 4 批（P1 运行时、数据库与前端）**：复核剩余持锁读取、Control 幂等记录与索引、存储目录扫描、worker 异常处理，以及前端布局读取、重复请求和按钮行为。异步执行队列的 200 Hz 轮询已由 PR #355 核销。
- **第 5 批（GB 级企业资源与 Prompt 注入）**：`ObjectStore` 流式 multipart 上传 + `native_resource_staging.py` 暂存磁盘峰值与容量预留实测 + `content_base64` 退场 + Prompt 定界符随机 nonce 与 MCP/网关结果安全封装。
- **第 6 批（结构重构、层边界还原与 CI/Docker 现代化）**：God 文件拆解、双状态机合并、`capstone-agent` 去领域硬编码、PyPSA Pack 去重、`Dockerfile`/`verify.yml`/Linter 治理。

### 2. 本地测试与运行环境注意事项
- **整理提交当前第 1、2 批修复时**：务必不要 `git add docs/status/RESUME-NEXT-SESSION.md`；建议将当前代码改动与本交接文档按实际需要分批暂存，并在提交后按真实 PostgreSQL / Linux 环境补跑被跳过用例。
- **`uv` 离线缓存**：在 macOS 受限环境中运行 `uv` 时请带 `UV_CACHE_DIR=/tmp/uv-cache uv run --offline --project <pkg> ...`；`grid-simulator` 请使用 `python -m pytest`。
- **macOS 沙箱边界**：`pandapower-domain-pack`、`capability-agent-kernel`、`test_delegated_runtime.py`、`test_general_pi_executor.py`、`test_general_pi_server.py` 与 `test_domain_execution_lifecycle.py` 因涉及从根目录向下的 `O_NOFOLLOW` 文件打开或 `127.0.0.1` 回环监听，在受限 macOS 沙箱内运行会报假阴性失败，需要在非沙箱下执行验证。
